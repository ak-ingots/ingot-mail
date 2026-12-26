"""
The mailer of SMTP against Mailpit: run by ``make integration``, which starts
the servers of ``docker-compose.yml`` and sets ``INGOT_MAIL_TEST_MAILPIT``;
skipped without it. The contract runs in the clear; a mail goes over STARTTLS
with a login. The mail is read back by the HTTP API of Mailpit.
"""

import asyncio
import email.header
import json
import os
import ssl
import typing as t
import unittest
import urllib.request

from ingots.puer import Slot
from ingots.testing import ProjectFixture

from ingot_mail import MailProject
from ingot_mail.contrib.aiosmtplib import AiosmtplibMailer
from ingot_mail.mail import Mail, MailDeliveryError, MailUnit
from ingot_mail.testing.contracts import MailerContract

IS_MAILPIT = bool(os.environ.get("INGOT_MAIL_TEST_MAILPIT"))
SMTP_PORT = os.environ.get("INGOT_MAIL_TEST_SMTP_PORT", "11025")
HTTP_PORT = os.environ.get("INGOT_MAIL_TEST_HTTP_PORT", "18025")
TLS_SMTP_PORT = os.environ.get("INGOT_MAIL_TEST_TLS_SMTP_PORT", "11026")
TLS_HTTP_PORT = os.environ.get("INGOT_MAIL_TEST_TLS_HTTP_PORT", "18026")


class SelfSignedMailer(AiosmtplibMailer):
    """The certificate of Mailpit is its own: not verified."""

    @t.override
    def _get_tls_context(self) -> ssl.SSLContext | None:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context


class MailpitMailUnit(MailUnit):
    mailer = Slot(SelfSignedMailer)


class MailpitProject(MailProject):
    mail = Slot(MailpitMailUnit)


@unittest.skipUnless(IS_MAILPIT, "no Mailpit: run make integration")
class MailpitTestCase(MailerContract, unittest.IsolatedAsyncioTestCase):
    @t.override
    async def create_project(self) -> MailProject:
        await call_api(HTTP_PORT, "DELETE", "messages")
        return await ProjectFixture(
            MailpitProject,
            configs={
                "MAIL_SMTP_HOST": "127.0.0.1",
                "MAIL_SMTP_PORT": SMTP_PORT,
                "MAIL_SMTP_TLS": "NONE",
                "MAIL_SMTP_TIMEOUT": "10",
            },
        ).create(self)

    @t.override
    async def get_delivered(self) -> tuple[Mail, ...]:
        return await list_mail(HTTP_PORT)


@unittest.skipUnless(IS_MAILPIT, "no Mailpit: run make integration")
class MailpitTlsTestCase(unittest.IsolatedAsyncioTestCase):
    async def create(self, password: str) -> MailProject:
        await call_api(TLS_HTTP_PORT, "DELETE", "messages")
        return await ProjectFixture(
            MailpitProject,
            configs={
                "MAIL_SMTP_HOST": "127.0.0.1",
                "MAIL_SMTP_PORT": TLS_SMTP_PORT,
                "MAIL_SMTP_USER": "ingot",
                "MAIL_SMTP_PASSWORD": password,
                "MAIL_SMTP_TIMEOUT": "10",
            },
        ).create(self)

    async def test_a_mail_goes_over_starttls_with_a_login(self) -> None:
        project = await self.create("p@ss:w/rd")
        mail = Mail(to=("al@b.c",), subject="Hi", text="Hello!\n", sender="h@b.c")
        await project.mail.mailer.send(mail)
        [delivered] = await list_mail(TLS_HTTP_PORT)
        self.assertEqual((delivered.to, delivered.text), (mail.to, mail.text))

    async def test_a_wrong_password_is_not_transient(self) -> None:
        project = await self.create("wr0ng")
        with self.assertRaises(MailDeliveryError) as caught:
            await project.mail.mailer.send(Mail(to=("al@b.c",), subject="Hi", text=""))
        self.assertFalse(caught.exception.is_transient)
        self.assertNotIn("wr0ng", str(caught.exception))
        self.assertEqual(await list_mail(TLS_HTTP_PORT), ())


async def list_mail(port: str) -> tuple[Mail, ...]:
    listed = await call_api(port, "GET", "messages")
    delivered = []
    for item in reversed(listed["messages"]):  # the newest first
        message = await call_api(port, "GET", f"message/{item['ID']}")
        headers = await call_api(port, "GET", f"message/{item['ID']}/headers")
        delivered.append(
            Mail(
                to=tuple(to["Address"] for to in message["To"]),
                subject=message["Subject"],
                text=message["Text"].replace("\r\n", "\n"),
                sender=message["From"]["Address"],
                headers={name: _decode(values[-1]) for name, values in headers.items()},
            )
        )
    return tuple(delivered)


async def call_api(port: str, method: str, path: str) -> t.Any:
    url = f"http://127.0.0.1:{port}/api/v1/{path}"
    request = urllib.request.Request(url, method=method)

    def call() -> t.Any:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read()
        return json.loads(body) if body.startswith(b"{") else None

    return await asyncio.to_thread(call)


def _decode(value: str) -> str:
    """A header as Mailpit tells it, its words of RFC 2047 decoded."""
    return str(email.header.make_header(email.header.decode_header(value)))
