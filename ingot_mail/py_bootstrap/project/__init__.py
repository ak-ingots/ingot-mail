"""A project that sends mail: the settings, the logging, the mail unit and
the project of an application or a package, over `ingots/project`."""

__all__ = ("DESCRIPTION", "INCLUDES", "NEXT_STEPS", "Params")

from py_bootstrap import params

DESCRIPTION = (
    "A project that sends mail: its settings, logging and mail units, the "
    "project, an entry point and a test; with no name, a flat application"
)

INCLUDES = ["ingots/project"]

NEXT_STEPS = """
The mailer of `@CLASS_NAME@MailUnit` is in memory, so no mail goes out: put
a backend of `ingot_mail.contrib` in its place, for SMTP `AiosmtplibMailer`
(install `ingot-mail[aiosmtplib]`). The server is set by the configs
`MAIL_FROM`, `MAIL_SMTP_HOST`, `MAIL_SMTP_PORT`, `MAIL_SMTP_USER`,
`MAIL_SMTP_PASSWORD`, `MAIL_SMTP_TLS` and `MAIL_SMTP_TIMEOUT`, read from the
environment with the prefix of the project, and `MAIL_LOGGING_LEVEL` is the
level of the logger of the addon; `settings list` shows them all.
"""


class Params(params.Params):
    """Everything comes from `ingots/project`."""
