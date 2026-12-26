"""The mailer of SMTP on aiosmtplib, against the server of SMTP of the tests."""

import asyncio
import datetime
import email.utils
import ssl
import typing as t
import unittest

from ingots.puer import Slot
from ingots.testing import ProjectFixture

from ingot_mail import MailProject
from ingot_mail.contrib.aiosmtplib import AiosmtplibMailer
from ingot_mail.mail import Mail, MailDeliveryError, MailUnit
from ingot_mail.settings.configs import MailSmtpTls
from ingot_mail.testing.contracts import MailerContract

from .smtp import CERTIFICATE, GONE, HOST, SILENT, SmtpServer

MAIL: t.Final = Mail(to=("al@b.c", "bo@b.c"), subject="Hi", text="Hello!\n")
SECRET = "p@ss:w/rd"


class AiosmtplibMailUnit(MailUnit):
    mailer = Slot(AiosmtplibMailer)


class AiosmtplibProject(MailProject):
    mail = Slot(AiosmtplibMailUnit)


class TrustingMailer(AiosmtplibMailer):
    """It trusts the certificate of the server of the tests."""

    @t.override
    def _get_tls_context(self) -> ssl.SSLContext | None:
        return ssl.create_default_context(cafile=CERTIFICATE)


class TrustingMailUnit(MailUnit):
    mailer = Slot(TrustingMailer)


class TrustingProject(MailProject):
    mail = Slot(TrustingMailUnit)


async def create_project(
    case: unittest.IsolatedAsyncioTestCase,
    server: SmtpServer,
    cls: type[MailProject] = AiosmtplibProject,
    **configs: str,
) -> MailProject:
    """A project sending by the server, started."""
    await server.start(case)
    configs = {
        "HOST": HOST,
        "PORT": str(server.port),
        "TLS": server.tls.name,
        "TIMEOUT": "5",
        **configs,
    }
    return await ProjectFixture(
        cls, configs={f"MAIL_SMTP_{name}": configs[name] for name in configs}
    ).create(case)


class AiosmtplibMailerTestCase(MailerContract, unittest.IsolatedAsyncioTestCase):
    @t.override
    async def create_project(self) -> MailProject:
        self.server = SmtpServer()
        return await create_project(self, self.server)

    @t.override
    async def get_delivered(self) -> tuple[Mail, ...]:
        return tuple(session.read_mail() for session in self.server.taken)


class SessionTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_mail_is_sent_secured_and_logged_in_as_told(self) -> None:
        for tls, heard in (
            (MailSmtpTls.NONE, "EHLO AUTH MAIL RCPT RCPT DATA QUIT"),
            (MailSmtpTls.STARTTLS, "EHLO STARTTLS EHLO AUTH MAIL RCPT RCPT DATA QUIT"),
            (MailSmtpTls.TLS, "EHLO AUTH MAIL RCPT RCPT DATA QUIT"),
        ):
            with self.subTest(tls):
                server = SmtpServer(tls)
                project = await create_project(
                    self, server, TrustingProject, USER="ingot", PASSWORD=SECRET
                )
                await project.mail.mailer.send(MAIL)
                [session] = server.taken
                self.assertEqual(" ".join(session.heard), heard)
                self.assertEqual(session.login, f"\0ingot\0{SECRET}")

    async def test_a_password_with_no_user_is_no_login(self) -> None:
        server = SmtpServer()
        project = await create_project(self, server, PASSWORD=SECRET)
        await project.mail.mailer.send(MAIL)
        self.assertNotIn("AUTH", server.taken[0].heard)

    async def test_a_certificate_not_trusted_gets_no_login_nor_mail(self) -> None:
        for tls in (MailSmtpTls.STARTTLS, MailSmtpTls.TLS):
            with self.subTest(tls):
                server = SmtpServer(tls)
                project = await create_project(
                    self, server, USER="ingot", PASSWORD=SECRET
                )
                with self.assertRaisesRegex(
                    MailDeliveryError, "CERTIFICATE_VERIFY"
                ) as caught:
                    await project.mail.mailer.send(MAIL)
                self.assertFalse(caught.exception.is_transient)
                for session in server.sessions:
                    self.assertEqual((session.login, session.data), ("", b""))

    async def test_a_server_with_no_starttls_gets_no_login_nor_mail(self) -> None:
        server = SmtpServer()
        project = await create_project(
            self, server, TLS="STARTTLS", USER="ingot", PASSWORD=SECRET
        )
        with self.assertRaises(MailDeliveryError) as caught:
            await project.mail.mailer.send(MAIL)
        self.assertFalse(caught.exception.is_transient)
        [session] = server.sessions
        self.assertEqual((session.login, session.data), ("", b""))

    async def test_the_message_tells_its_addresses_its_date_and_its_id(self) -> None:
        server = SmtpServer()
        project = await create_project(self, server)
        await project.mail.mailer.send(
            Mail(to=MAIL.to, subject="Hi", text="", sender="help@shop.example")
        )
        message = server.taken[0].read_message()
        self.assertEqual(message["From"], "help@shop.example")
        self.assertEqual(message["To"], "al@b.c, bo@b.c")
        sent_at = email.utils.parsedate_to_datetime(message["Date"])
        age = datetime.datetime.now(datetime.UTC) - sent_at
        self.assertLess(abs(age), datetime.timedelta(minutes=1))
        self.assertRegex(message["Message-ID"], r"^<\S+@shop\.example>$")


class FailuresTestCase(unittest.IsolatedAsyncioTestCase):
    async def send(
        self,
        replies: dict[str, str],
        tls: MailSmtpTls = MailSmtpTls.NONE,
        timeout: str = "5",
    ) -> MailDeliveryError:
        server = SmtpServer(tls, replies)
        project = await create_project(
            self,
            server,
            TrustingProject,
            USER="ingot",
            PASSWORD=SECRET,
            TIMEOUT=timeout,
        )
        with self.assertRaises(MailDeliveryError) as caught:
            async with asyncio.timeout(3):
                await project.mail.mailer.send(MAIL)
        self.assertEqual(server.taken, [])
        for hidden in (SECRET, *MAIL.to):
            self.assertNotIn(hidden, str(caught.exception))
        return caught.exception

    async def test_a_refusal_is_transient_by_its_code(self) -> None:
        for step, reply, is_transient in (
            ("CONNECT", "421 too busy", True),
            ("CONNECT", "554 no service", False),
            ("AUTH", "454 try later", True),
            ("AUTH", "535 wrong password", False),
            ("MAIL", "451 try later", True),
            ("MAIL", "550 no such sender", False),
            ("DATA", "451 try later", True),
            ("BODY", "452 no space", True),
            ("BODY", "554 a spam", False),
        ):
            with self.subTest(f"{step}: {reply}"):
                error = await self.send({step: reply})
                self.assertIs(error.is_transient, is_transient)
                self.assertIn(reply, error.reason)

    async def test_every_address_refused_is_transient_if_each_is(self) -> None:
        for al, bo, is_transient in (
            ("450 busy", "451 busy", True),
            ("450 busy", "550 no such user", False),
            ("550 no such user", "550 no such user", False),
        ):
            with self.subTest(al=al, bo=bo):
                error = await self.send({"RCPT al@b.c": al, "RCPT bo@b.c": bo})
                self.assertIs(error.is_transient, is_transient)
                self.assertEqual(error.reason, "every address refused")

    async def test_a_server_silent_or_gone_at_any_step_is_transient(self) -> None:
        steps = ("CONNECT", "EHLO", "AUTH", "MAIL", "RCPT", "DATA", "BODY")
        for reply in (SILENT, GONE):
            for step in steps:
                with self.subTest(step, reply=reply):
                    error = await self.send({step: reply}, timeout="0.05")
                    self.assertTrue(error.is_transient)
            for step in ("STARTTLS", "HANDSHAKE"):
                with self.subTest(step, reply=reply):
                    error = await self.send({step: reply}, MailSmtpTls.STARTTLS, "0.05")
                    self.assertTrue(error.is_transient)

    async def test_a_mail_taken_is_sent_whatever_the_end_of_the_session(self) -> None:
        # an error here would have the mail sent twice
        for reply in (SILENT, GONE, "421 too busy"):
            with self.subTest(reply):
                server = SmtpServer(replies={"QUIT": reply})
                project = await create_project(self, server, TIMEOUT="0.5")
                async with asyncio.timeout(3):
                    await project.mail.mailer.send(MAIL)
                self.assertEqual(len(server.taken), 1)

    async def test_no_server_is_transient(self) -> None:
        # nothing at the port, nothing of the tests at the host
        for configs in ({"PORT": "1"}, {"HOST": "::1"}):
            with self.subTest(configs):
                project = await create_project(
                    self, SmtpServer(), AiosmtplibProject, **configs
                )
                with self.assertRaises(MailDeliveryError) as caught:
                    await project.mail.mailer.send(MAIL)
                self.assertTrue(caught.exception.is_transient)

    async def test_a_cancellation_leaves_as_it_is_and_the_server_is_left(self) -> None:
        server = SmtpServer(replies={"BODY": SILENT})
        project = await create_project(self, server, TIMEOUT="3")
        loop = asyncio.get_running_loop()
        started_at = loop.time()
        with self.assertRaises(TimeoutError):
            async with asyncio.timeout(0.3):
                await project.mail.mailer.send(MAIL)
        self.assertLess(loop.time() - started_at, 1.5)  # no wait for the server
        [session] = server.sessions
        await asyncio.wait_for(session.ended.wait(), 5)


class LogTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_mail_sent_is_logged_by_its_id_alone(self) -> None:
        server = SmtpServer()
        project = await create_project(self, server)
        with self.assertLogs("ingot_mail", "DEBUG") as logs:
            await project.mail.mailer.send(MAIL)
        message_id = server.taken[0].read_message()["Message-ID"]
        self.assertEqual(
            [(record.levelname, record.getMessage()) for record in logs.records],
            [("INFO", f"sent the mail {message_id}")],
        )

    async def test_some_addresses_refused_are_a_warning_telling_none(self) -> None:
        server = SmtpServer(replies={"RCPT bo@b.c": "550 no such user"})
        project = await create_project(self, server)
        with self.assertLogs("ingot_mail", "DEBUG") as logs:
            await project.mail.mailer.send(MAIL)
        [session] = server.taken
        self.assertEqual(session.recipients, ["al@b.c"])
        message_id = session.read_message()["Message-ID"]
        self.assertEqual(
            [(record.levelname, record.getMessage()) for record in logs.records],
            [("WARNING", f"sent the mail {message_id}, 1 of its addresses refused")],
        )
