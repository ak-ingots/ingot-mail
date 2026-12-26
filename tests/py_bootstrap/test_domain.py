"""The bootstraps of the domain: what they build is formatted and runs."""

import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.plan import make_plan
from py_bootstrap.testing import BootstrapContractMixin, built

black = __import__("black") if find_spec("black") else None

REF = "ingot-mail/project"
FLAT: dict[str, str] = {}
PACKAGE = {"name": "demo-shop", "parent": "shop"}


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-mail"
    PARAMS = {REF: PACKAGE}


class ProjectTestCase(unittest.TestCase):
    def run_python(self, root: Path, *argv: str) -> str:
        done = subprocess.run(
            [sys.executable, "-m", *argv],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout + done.stderr

    def test_the_project_built_runs_with_the_mailer_and_the_loggers(self) -> None:
        for params, module, name, prefix, logger in (
            (FLAT, "project", "App", "APP", "extensions"),
            (PACKAGE, "shop.demo_shop.project", "DemoShop", "INGOT", "shop.demo_shop"),
        ):
            with self.subTest(module), built(REF, params) as out:
                for folder in (out / "tests", out / "tests/demo_shop"):
                    if folder.is_dir():  # a package is built into a repository
                        (folder / "__init__.py").touch()
                tests = self.run_python(out, "unittest", "discover", "-t", ".", "tests")
                self.assertRegex(tests, r"Ran [1-9]")
                (out / "show.py").write_text(
                    f"from {module} import {name}Project as Project\n"
                    "project = Project()\n"
                    "print(project.env_configs_prefix)\n"
                    "print(type(project.mail.mailer).__name__)\n"
                    "print(*project.logging.build_loggers())\n"
                )
                shown_prefix, mailer, loggers = self.run_python(
                    out, "show"
                ).splitlines()
                self.assertEqual(shown_prefix, prefix)
                self.assertEqual(mailer, "MemoryMailer")
                self.assertLessEqual({"ingot_mail", logger}, set(loggers.split()))

    def test_the_files_built_are_formatted(self) -> None:
        for params in (FLAT, PACKAGE):
            with self.subTest(params=params), built(REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    for number, line in enumerate(text.splitlines(), 1):
                        self.assertLessEqual(len(line), 88, f"{path.name}:{number}")
                    if black is not None:
                        formatted = black.format_str(text, mode=black.Mode())
                        self.assertEqual(text, formatted, path.name)

    def test_the_next_steps_name_the_extra_and_the_configs(self) -> None:
        for params, name in ((FLAT, "App"), (PACKAGE, "DemoShop")):
            with self.subTest(name):
                steps = make_plan(load(REF), Path("nowhere"), params).next_steps
                text = "\n".join(steps)
                self.assertNotRegex(text, r"@[A-Z_]+@")
                for told in (
                    f"{name}MailUnit",
                    "ingot-mail[aiosmtplib]",
                    "AiosmtplibMailer",
                    "MAIL_SMTP_HOST",
                ):
                    self.assertIn(told, text)
