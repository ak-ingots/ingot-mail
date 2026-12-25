# CLAUDE.md

Guidance for Claude Code in this repository. Keep it under 200 lines and do not
repeat what README, `docs/` or the ADRs say: link to them.

## What this is

`ingot-mail`: an addon of [Ingots](https://github.com/ak-ingots/ingots) for
the mail of its applications: its API is that of the mail, assuming nothing
of the addons that use it.
A library (ADR 0003), Python >= 3.14, part of the
[ak-ingots](https://github.com/ak-ingots) ecosystem; the meta repository
`ingots-libs` holds the ecosystem-wide decisions in `docs/adr/`.

## Layout

- `project.py`: `MailProject`, with `MailSettingsUnit` (`settings/`, the
  configs `MAIL_*` in `settings/configs.py`, of every backend) and
  `MailLoggingUnit` (`logging/`, the logger `ingot_mail`).
- `mail/`: `MailUnit`, the mail of the project: `Mail` in `data.py`, the
  errors in `errors.py`, `BaseMailer` in `mailers.py`, the facade of the slot
  `mailer`, abstract, its final `send()` refusing a header unfit before the
  backend, the sender of the mail or `MAIL_FROM` by `_get_sender(mail)`.
- `contrib/<backend>/`: `memory/`; `aiosmtplib/`, a connection a mail, its
  errors wrapped in `MailDeliveryError`, transient by the reply.
- `testing/contracts/`: `MailerContract`, run on every backend (ADR 0005).
- `py_bootstrap/`: the domain `ingot-mail` of ak-py-bootstrap (entry point
  `py_bootstrap`), one directory per bootstrap with its templates, built on
  `ingots.py_bootstrap`: `project`, a project that sends mail, including
  `ingots/project` and owning its files that differ (`project.py`,
  `settings.py`, `logging.py`, `mail.py`). The domain test is
  `tests/py_bootstrap/`.
- `tests/test_readme.py` runs the README for consumers; `python -m
  ingot_mail` runs the addon on its own (prefix `INGOT`), the mailer in
  memory.

## Commands

Everything goes through `make` (run `make` alone for the target list); uv
provides the environments and interpreters.

```bash
make check        # what CI runs: lint, test, coverage, wheel-test, integration, cl-check
make lint         # black --check, isort --check, flake8, mypy --strict
make test         # unittest on the working tree
make integration  # the mailer of SMTP against docker-compose.yml, two Mailpits
make coverage     # the same under coverage; fails below 99%
make wheel-test   # unittest on the built wheel, PYTHONS="3.14 3.15"
make format       # isort, black
```

One test: `uv run python -m unittest tests.test_canary.CanaryTestCase`.

## Rules

The rules of every package, the commits, GitHub, the releases, the code
and the comments, are in the `CLAUDE.md` of the meta repository
(`ingots-libs`, next to this one) and in its `docs/adr/`. Of this package:

- Versions start at 0.1.0: the name holds no older release; a version is
  published only once.
- The supported interpreters are listed in three places with nothing linking
  them: `PYTHONS` in the Makefile, the classifiers and the `wheel` matrix in
  `.github/workflows/ci.yml`. Change them together.
- A unit lives in the `__init__.py` of its package, as in `ingots.defaults`.
  A unit, the configs and the errors take the prefix `Mail`, where the name
  of a class of the mail tells it already: `Mail`, `BaseMailer`,
  `MemoryMailer`.
- A backend is under its own extra, named after its library, when it needs
  more than the core; a contrib gives the class of the slot it fills, the
  application composes.

## Design

The settings it extends are documented in `ingots`:
`docs/defaults/settings.md` and `docs/defaults/addon.md`.
The design of the addon is `docs/design/mail/` of the meta repository.
