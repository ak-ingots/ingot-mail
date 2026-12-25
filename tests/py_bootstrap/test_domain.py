import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.errors import (
    BootstrapError,
    InvalidParamError,
    UnknownParamError,
)
from py_bootstrap.plan import make_plan
from py_bootstrap.testing import BootstrapContractMixin, built

black = __import__("black") if find_spec("black") else None

PJ_REF = "ingot-mail/project"

PJ_PACKAGE = {"name": "demo-shop", "parent": "shop"}
PJ_FLAT: dict[str, str] = {}
PJ_ONE = {"name": "shop"}
PJ_LONG = {"name": "payment-gateway-adapter", "parent": "ingot_shop.contrib"}


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-mail"
    PARAMS = {PJ_REF: PJ_PACKAGE}


class ProjectFilesTestCase(unittest.TestCase):
    def test_a_package_has_the_files_of_the_project_in_its_parent(self) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            package = out / "shop/demo_shop"
            for name in ("project.py", "settings.py", "logging.py", "mail.py"):
                self.assertTrue((package / name).is_file(), name)
            self.assertTrue((out / "tests/demo_shop/test_project.py").is_file())

    def test_a_flat_application_has_its_units_in_extensions(self) -> None:
        with built(PJ_REF, PJ_FLAT) as out:
            self.assertTrue((out / "project.py").is_file())
            for name in ("settings.py", "logging.py", "mail.py"):
                self.assertTrue((out / "extensions" / name).is_file(), name)
            self.assertFalse((out / "__init__.py").exists())

    def test_the_files_of_ingots_project_are_there_too(self) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            self.assertTrue((out / "shop/demo_shop/__main__.py").is_file())
            self.assertTrue((out / "shop/demo_shop/__init__.py").is_file())

    def test_the_mail_files_are_the_ones_of_this_bootstrap_not_the_include(
        self,
    ) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            package = out / "shop/demo_shop"
            for name in ("project.py", "settings.py", "logging.py"):
                self.assertIn("ingot_mail", (package / name).read_text(), name)
            self.assertNotIn("ingot_mail", (package / "__main__.py").read_text())


class ProjectContentTestCase(unittest.TestCase):
    def source(self, params: dict[str, str], path: str) -> str:
        with built(PJ_REF, params) as out:
            return (out / path).read_text()

    def test_the_project_is_the_mail_project_of_the_name(self) -> None:
        cases = (
            (PJ_PACKAGE, "shop/demo_shop/project.py", "DemoShop"),
            (PJ_FLAT, "project.py", "App"),
            (PJ_LONG, "ingot_shop/contrib/payment_gateway_adapter/project.py", None),
        )
        for params, path, prefix in cases:
            with self.subTest(params=params):
                text = self.source(params, path)
                self.assertIn("from ingot_mail import MailProject", text)
                if prefix is not None:
                    self.assertIn(f"class {prefix}Project(MailProject):", text)
                else:
                    self.assertIn("class PaymentGatewayAdapterProject(", text)

    def test_the_project_has_the_slots_of_its_three_units(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertIn("settings = Slot(DemoShopSettingsUnit)", text)
        self.assertIn("logging = Slot(DemoShopLoggingUnit)", text)
        self.assertIn("mail = Slot(DemoShopMailUnit)", text)

    def test_a_package_imports_its_units_relatively(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertIn("from .mail import DemoShopMailUnit", text)
        self.assertIn("from .settings import DemoShopSettingsUnit", text)
        self.assertIn("from .logging import DemoShopLoggingUnit", text)

    def test_the_env_prefix_is_set_in_a_flat_application_only(self) -> None:
        flat = self.source(PJ_FLAT, "project.py")
        self.assertIn('env_configs_prefix = "APP"', flat)
        package = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertNotIn("env_configs_prefix =", package)
        self.assertIn("inherited", package)

    def test_the_configs_extend_the_mail_configs(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/settings.py")
        self.assertIn("class DemoShopConfigs(MailConfigs):", text)
        self.assertIn("from ingot_mail.settings.configs import MailConfigs", text)
        self.assertIn("DEMO_SHOP_LOGGING_LEVEL = LogLevelConfig(", text)
        self.assertIn("configs = Slot(DemoShopConfigs)", text)

    def test_the_settings_unit_extends_the_mail_settings_unit(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/settings.py")
        self.assertIn("class DemoShopSettingsUnit(MailSettingsUnit):", text)
        self.assertIn("from ingot_mail.settings import MailSettingsUnit", text)

    def test_the_logging_unit_extends_the_mail_logging_unit(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/logging.py")
        self.assertIn("class DemoShopLoggingUnit(MailLoggingUnit):", text)
        self.assertIn("from ingot_mail.logging import MailLoggingUnit", text)
        self.assertIn("@t.override", text)
        self.assertIn('project: "DemoShopProject"', text)
        self.assertIn("configs.DEMO_SHOP_LOGGING_LEVEL", text)
        self.assertIn('("shop.demo_shop",)', text)

    def test_the_mail_unit_has_the_mailer_in_memory(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/mail.py")
        self.assertIn("class DemoShopMailUnit(MailUnit):", text)
        self.assertIn("from ingot_mail.mail import MailUnit", text)
        self.assertIn("from ingot_mail.contrib.memory import MemoryMailer", text)
        self.assertIn("mailer = Slot(MemoryMailer)", text)

    def test_the_flat_application_names_its_classes_after_app(self) -> None:
        text = self.source(PJ_FLAT, "extensions/mail.py")
        self.assertIn("class AppMailUnit(MailUnit):", text)
        text = self.source(PJ_FLAT, "extensions/settings.py")
        self.assertIn("class AppConfigs(MailConfigs):", text)

    def test_the_test_is_the_one_of_the_project(self) -> None:
        text = self.source(PJ_PACKAGE, "tests/demo_shop/test_project.py")
        self.assertIn("from shop.demo_shop import DemoShopProject", text)

    def test_the_classes_of_a_long_name_are_all_made(self) -> None:
        text = self.source(
            PJ_LONG, "ingot_shop/contrib/payment_gateway_adapter/mail.py"
        )
        self.assertIn("class PaymentGatewayAdapterMailUnit(MailUnit):", text)


class ProjectNextStepsTestCase(unittest.TestCase):
    def steps(self, params: dict[str, str]) -> str:
        with tempfile.TemporaryDirectory() as name:
            plan = make_plan(load(PJ_REF), Path(name), params)
        self.assertTrue(plan.next_steps)
        return "\n".join(plan.next_steps)

    def test_the_next_steps_are_told_filled_in(self) -> None:
        for params in (PJ_PACKAGE, PJ_FLAT, PJ_ONE, PJ_LONG):
            with self.subTest(params=params):
                self.assertNotRegex(self.steps(params), r"@[A-Z_]+@")

    def test_the_next_steps_name_the_mailer_the_extras_and_the_configs(self) -> None:
        text = self.steps(PJ_PACKAGE)
        self.assertIn("DemoShopMailUnit", text)
        self.assertIn("AiosmtplibMailer", text)
        self.assertIn("ingot-mail[aiosmtplib]", text)
        for config in (
            "MAIL_FROM",
            "MAIL_SMTP_HOST",
            "MAIL_SMTP_PORT",
            "MAIL_SMTP_USER",
            "MAIL_SMTP_PASSWORD",
            "MAIL_SMTP_TLS",
            "MAIL_SMTP_TIMEOUT",
            "MAIL_LOGGING_LEVEL",
        ):
            self.assertIn(config, text)

    def test_the_steps_of_this_bootstrap_come_before_the_ones_of_the_include(
        self,
    ) -> None:
        text = self.steps(PJ_PACKAGE)
        ours = text.index("AiosmtplibMailer")
        theirs = text.index("python -m shop.demo_shop")
        self.assertLess(ours, theirs)

    def test_the_command_to_run_is_the_one_of_the_name(self) -> None:
        cases = (
            (PJ_PACKAGE, "python -m shop.demo_shop"),
            (PJ_FLAT, "python ."),
            (PJ_ONE, "python -m shop"),
        )
        for params, command in cases:
            with self.subTest(params=params):
                self.assertIn(command, self.steps(params))


class ProjectParamsTestCase(unittest.TestCase):
    def test_only_the_name_and_the_parent_are_params(self) -> None:
        for key in ("rpc", "contract", "unit", "project"):
            with self.subTest(key=key):
                with self.assertRaises(UnknownParamError):
                    with built(PJ_REF, {**PJ_PACKAGE, key: "x"}):
                        pass

    def test_no_param_is_required(self) -> None:
        with built(PJ_REF, PJ_FLAT):
            pass

    def test_a_name_that_is_not_kebab_or_snake_case_is_refused(self) -> None:
        for name in ("Demo", "demo shop", "1demo", "demo--shop", "-demo"):
            with self.subTest(name=name):
                with self.assertRaises(InvalidParamError):
                    with built(PJ_REF, {"name": name}):
                        pass

    def test_a_parent_needs_a_name(self) -> None:
        with self.assertRaisesRegex(BootstrapError, "needs a `name`"):
            with built(PJ_REF, {"parent": "shop"}):
                pass


class ProjectFormatTestCase(unittest.TestCase):
    def test_the_generated_files_are_valid(self) -> None:
        for params in (PJ_FLAT, PJ_ONE, PJ_PACKAGE, PJ_LONG):
            with self.subTest(params=params), built(PJ_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    compile(path.read_text(), str(path), "exec")

    def test_the_generated_files_of_usual_names_are_formatted(self) -> None:
        for params in (PJ_FLAT, PJ_ONE, PJ_PACKAGE):
            with self.subTest(params=params), built(PJ_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    for number, line in enumerate(text.splitlines(), 1):
                        self.assertLessEqual(len(line), 88, f"{path.name}:{number}")
                    if black is not None:
                        formatted = black.format_str(text, mode=black.Mode())
                        self.assertEqual(text, formatted, path.name)
