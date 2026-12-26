"""
The mailer: the interface a backend in ``ingot_mail.contrib`` implements,
which delivers a mail.
"""

__all__ = ("BaseMailer",)

import abc
import email.utils
import re
import typing as t

from ingots.puer import Entity

from .data import Mail
from .errors import MailHeaderError

if t.TYPE_CHECKING:
    from ingot_mail.project import MailProject

# The headers a mailer sets, or that tell where a mail goes: a mail may not
# set them by its own headers, in any case of the letters. Nor those of the
# content, ``Content-*``: a message drops them when its text is set.
RESERVED_HEADERS: t.Final = frozenset(
    {
        "bcc",
        "cc",
        "date",
        "from",
        "message-id",
        "mime-version",
        "sender",
        "subject",
        "to",
    }
)
# What would end an address in a command of SMTP, but for the quoted part of
# it before the @: "al b"@c.
UNFIT_IN_ADDRESS: t.Final = re.compile(r'[\s<>"]')
QUOTED_LOCAL_PART: t.Final = re.compile(r'^"(?:[^"\\]|\\.)*"(?=@)')
HEADER_NAME_LETTERS: t.Final = frozenset(map(chr, range(33, 127))) - {":"}


class BaseMailer(Entity):
    """
    The mailer, the slot ``mailer`` of the mail, abstract: what a backend
    implements. A mail unfit to send is refused before the backend sees it.
    """

    project: "MailProject"

    @t.final
    async def send(self, mail: Mail) -> None:
        """
        Delivers a mail from its sender, or from that of the mailer.

        :raises MailHeaderError: no sender or no address, or one that is
            not a single address, a name before it or not; a character
            not printable, a line break for one, in the sender, an address,
            the subject or a header of the mail; a header of the mailer or
            of the content, or a name of a header not of printable ASCII.
        :raises MailDeliveryError: the server did not take it.
        """
        sender = self._get_sender(mail)
        if not _is_address(sender):
            raise MailHeaderError.for_header("sender")
        if not mail.to or not all(map(_is_address, mail.to)):
            raise MailHeaderError.for_header("to")
        if not mail.subject.isprintable():
            raise MailHeaderError.for_header("subject")
        for name, value in mail.headers.items():
            if (
                not name
                or not HEADER_NAME_LETTERS.issuperset(name)
                or name.lower() in RESERVED_HEADERS
                or name.lower().startswith("content-")
                or not value.isprintable()
            ):
                raise MailHeaderError.for_header(name)
        await self._send(mail, sender)

    def _get_sender(self, mail: Mail) -> str:
        """The address the mail is from: its own, else ``MAIL_FROM``."""
        if mail.sender is not None:
            return mail.sender
        return self.project.settings.configs.MAIL_FROM

    @abc.abstractmethod
    async def _send(self, mail: Mail, sender: str) -> None:
        """Delivers the mail, checked, from the sender."""
        raise NotImplementedError(f"{type(self).__qualname__}._send")


def _is_address(text: str) -> bool:
    """Whether it is one address, ``al@b.c`` or ``Al <al@b.c>``."""
    if not text.isprintable():
        return False
    # strict: empty for several addresses, or for what is not one
    _, address = email.utils.parseaddr(text)
    return bool(address) and not UNFIT_IN_ADDRESS.search(
        QUOTED_LOCAL_PART.sub("", address)
    )
