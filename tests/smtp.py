"""
A server of SMTP for the tests, on asyncio: it keeps what it hears and what
it takes, and at a step a test names it replies what the test tells, nothing
at all, or leaves.
"""

import asyncio
import base64
import dataclasses
import email.message
import email.parser
import email.policy
import pathlib
import ssl
import typing as t
import unittest

from ingot_mail.mail import Mail
from ingot_mail.settings.configs import MailSmtpTls

HOST = "127.0.0.1"
CERTIFICATE = pathlib.Path(__file__).parent / "localhost.pem"
SILENT = "silent"
# a server is silent this long, so that a client with no timeout fails its test
# instead of holding it
PATIENCE = 5.0
GONE = "gone"


@dataclasses.dataclass
class Session:
    """What a server heard on one connection, and the mail it took."""

    heard: list[str] = dataclasses.field(default_factory=list)
    login: str = ""
    sender: str = ""
    recipients: list[str] = dataclasses.field(default_factory=list)
    data: bytes = b""
    ended: asyncio.Event = dataclasses.field(default_factory=asyncio.Event)

    def read_message(self) -> email.message.EmailMessage:
        parser = email.parser.BytesParser(policy=email.policy.default)
        return parser.parsebytes(self.data)

    def read_mail(self) -> Mail:
        """The mail, its addresses those of the envelope."""
        message = self.read_message()
        return Mail(
            to=tuple(self.recipients),
            subject=str(message["Subject"]),
            text=t.cast(str, message.get_content()).replace("\r\n", "\n"),
            sender=self.sender,
            headers={name: str(value) for name, value in message.items()},
        )


class SmtpServer:
    """
    ``replies`` by step: ``CONNECT``, a command, ``RCPT <address>``,
    ``HANDSHAKE`` that of STARTTLS, ``BODY`` the end of the message.
    """

    def __init__(
        self,
        tls: MailSmtpTls = MailSmtpTls.NONE,
        replies: dict[str, str] | None = None,
    ) -> None:
        self.tls = tls
        self.replies = replies or {}
        self.sessions: list[Session] = []
        self.port = 0
        self._context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        self._context.load_cert_chain(CERTIFICATE)

    @property
    def taken(self) -> list[Session]:
        return [session for session in self.sessions if session.data]

    async def start(self, case: unittest.IsolatedAsyncioTestCase) -> None:
        """Serves until the end of the test."""
        server = await asyncio.start_server(
            self._serve,
            HOST,
            0,
            ssl=self._context if self.tls is MailSmtpTls.TLS else None,
        )
        self.port = server.sockets[0].getsockname()[1]
        case.addCleanup(server.close)

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        session = Session()
        self.sessions.append(session)
        try:
            await self._talk(session, reader, writer)
        except ConnectionError, TimeoutError, ssl.SSLError:
            pass  # the client left, or refused the certificate
        finally:
            session.ended.set()
            writer.close()

    async def _talk(
        self,
        session: Session,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        async def reply(default: str, *steps: str) -> bool:
            """Whether the session goes on, the reply not a refusal."""
            text = next(
                (self.replies[step] for step in steps if step in self.replies), default
            )
            if text == SILENT:
                async with asyncio.timeout(PATIENCE):
                    await reader.read()  # until the client leaves
            if text in (SILENT, GONE):
                raise ConnectionResetError
            writer.write(text.encode() + b"\r\n")
            await writer.drain()
            return text[0] in "23"

        await reply("220 ready", "CONNECT")
        while line := (await reader.readline()).decode().rstrip("\r\n"):
            verb, _, rest = line.partition(" ")
            session.heard.append(verb)
            address = rest.partition("<")[2].partition(">")[0]
            match verb:
                case "EHLO":
                    starttls = "250-STARTTLS\r\n" * (self.tls is MailSmtpTls.STARTTLS)
                    await reply(
                        f"250-test\r\n{starttls}250-SMTPUTF8\r\n250 AUTH PLAIN", verb
                    )
                case "STARTTLS":
                    await reply("220 go on", verb)
                    if "HANDSHAKE" in self.replies:
                        await reply("", "HANDSHAKE")
                    await writer.start_tls(self._context)
                case "AUTH":
                    session.login = base64.b64decode(rest.split()[1]).decode()
                    await reply("235 ok", verb)
                case "MAIL":
                    session.sender = address
                    await reply("250 ok", verb)
                case "RCPT":
                    if await reply("250 ok", f"RCPT {address}", verb):
                        session.recipients.append(address)
                case "DATA":
                    if await reply("354 go on", verb):
                        data = await reader.readuntil(b"\r\n.\r\n")
                        if await reply("250 ok", "BODY"):
                            session.data = data.removesuffix(b".\r\n")
                case "QUIT":
                    await reply("221 bye", verb)
                    return
                case _:
                    await reply("250 ok", verb)
