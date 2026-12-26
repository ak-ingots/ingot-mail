"""The mail, its errors, and the mailer in memory."""

import pickle
import typing as t
import unittest

from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_mail.__main__ import MailMemoryProject
from ingot_mail.mail import Mail, MailDeliveryError, MailError, MailHeaderError
from ingot_mail.testing.contracts import MailerContract


class MemoryMailerContractTestCase(MailerContract, unittest.IsolatedAsyncioTestCase):
    project: MailMemoryProject

    @t.override
    async def create_project(self) -> MailMemoryProject:
        return MailMemoryProject()

    @t.override
    async def get_delivered(self) -> tuple[Mail, ...]:
        return self.project.mail.mailer.get_sent()


class SendTestCase(ProjectTestCase):
    project = ProjectFixture(
        MailMemoryProject, configs={"MAIL_FROM": "hello@shop.example"}
    )

    async def test_a_mail_telling_no_sender_is_from_the_one_of_the_configs(
        self,
    ) -> None:
        mailer = self.project.mail.mailer
        await mailer.send(Mail(to=("al@b.c",), subject="Hi", text=""))
        [sent] = mailer.get_sent()
        self.assertEqual(sent.sender, "hello@shop.example")

    async def test_an_address_may_have_a_name_or_a_quoted_part(self) -> None:
        mailer = self.project.mail.mailer
        to = ("Al <al@b.c>", '"Shop, Inc" <h@b.c>', '"al b"@b.c', "ал@б.рф", "root")
        await mailer.send(Mail(to=to, subject="Hi", text=""))
        self.assertEqual(mailer.get_sent()[0].to, to)
        for unfit in ('"@<', "Shop, Inc <h@b.c>", "al b@b.c", "al@b.c eve@b.c"):
            with self.subTest(unfit), self.assertRaises(MailHeaderError):
                await mailer.send(Mail(to=(unfit,), subject="Hi", text=""))

    async def test_an_empty_subject_is_sent(self) -> None:
        mailer = self.project.mail.mailer
        await mailer.send(Mail(to=("al@b.c",), subject="", text="Hello!\n"))
        self.assertEqual(len(mailer.get_sent()), 1)


class MailTestCase(unittest.TestCase):
    def test_the_repr_tells_the_subject_alone(self) -> None:
        mail = Mail(
            to=("al@b.c",),
            subject="Your code",
            text="123456",
            sender="h@b.c",
            headers={"X-A": "1"},
        )
        self.assertEqual(repr(mail), "Mail(subject='Your code')")

    def test_a_mail_with_headers_is_hashed(self) -> None:
        mail = Mail(to=("al@b.c",), subject="Hi", text="", headers={"X-A": "1"})
        self.assertIn(mail, {mail})


class ErrorsTestCase(unittest.TestCase):
    def test_a_header_error_names_its_header(self) -> None:
        error = MailHeaderError.for_header("subject")
        self.assertIsInstance(error, MailError)
        self.assertIsInstance(error, ValueError)
        self.assertEqual(error.header, "subject")
        self.assertEqual(str(error), "a header unfit to send: subject")

    def test_a_delivery_error_tells_its_reason_and_if_transient(self) -> None:
        for is_transient in (True, False):
            with self.subTest(is_transient):
                error = MailDeliveryError.for_reason(
                    "timeout", is_transient=is_transient
                )
                self.assertIsInstance(error, MailError)
                self.assertEqual(error.reason, "timeout")
                self.assertIs(error.is_transient, is_transient)
                self.assertEqual(str(error), "a mail not delivered: timeout")

    def test_the_errors_survive_pickling(self) -> None:
        for error in (
            MailHeaderError.for_header("to"),
            MailDeliveryError.for_reason("550 no such user", is_transient=False),
        ):
            with self.subTest(error=error):
                copy = pickle.loads(pickle.dumps(error))
                self.assertIs(type(copy), type(error))
                self.assertEqual(copy.args, error.args)
