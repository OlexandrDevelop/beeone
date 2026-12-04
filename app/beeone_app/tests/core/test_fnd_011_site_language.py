"""FND-011 contracts for site language selection and the dev stack docs."""

import json
import subprocess
import sys
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase


class TestFnd011SiteLanguage(IntegrationTestCase):
    def test_user_language_survives_new_process_after_site_prepare(self):
        """A site-level uk setting must not override a user's en preference."""
        site_config_path = Path(frappe.get_site_path("site_config.json"))
        original_config = site_config_path.read_text(encoding="utf-8")
        config = json.loads(original_config)
        config["beeone_language"] = "uk"
        user = frappe.session.user
        previous_language = frappe.db.get_value("User", user, "language")
        previous_lock = frappe.conf.get("beeone_language")

        try:
            site_config_path.write_text(
                json.dumps(config, ensure_ascii=False), encoding="utf-8"
            )
            frappe.conf.beeone_language = "uk"
            frappe.db.set_value("User", user, "language", "en")
            frappe.db.commit()

            install_hooks = frappe.get_hooks("after_install", app_name="beeone_app")
            if isinstance(install_hooks, str):
                install_hooks = [install_hooks]
            self.assertTrue(install_hooks, "HiveFirm must register its install hook")
            for hook in install_hooks:
                frappe.get_attr(hook)()
            frappe.db.commit()

            script = """
import json
import frappe
from frappe.translate import get_language
frappe.init("%s")
frappe.connect()
try:
    frappe.set_user(%s)
    print(json.dumps({
        "language": get_language(),
        "beeone_language": frappe.conf.get("beeone_language"),
    }))
finally:
    frappe.destroy()
""" % (frappe.local.site, json.dumps(user))
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=Path(frappe.get_site_path()).parent,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            output = json.loads(result.stdout.strip().splitlines()[-1])
            self.assertEqual(output["language"], "en")
            self.assertFalse(output["beeone_language"])
        finally:
            frappe.db.rollback()
            frappe.db.set_value("User", user, "language", previous_language)
            frappe.db.commit()
            site_config_path.write_text(original_config, encoding="utf-8")
            if previous_lock is None:
                frappe.conf.pop("beeone_language", None)
            else:
                frappe.conf.beeone_language = previous_lock

    def test_site_default_language_remains_uk(self):
        self.assertEqual(
            frappe.db.get_single_value("System Settings", "language"), "uk"
        )

    def test_dev_readme_matches_entrypoint(self):
        repo_root = Path(__file__).resolve().parents[3]
        readme = (repo_root / "dev" / "README.md").read_text(encoding="utf-8")
        entrypoint = (repo_root / "dev" / "entrypoint.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn('bench new-site "$SITE_NAME"', entrypoint)
        self.assertIn('bench --site "$SITE_NAME" install-app beeone_app', entrypoint)
        self.assertNotIn("prepare-site --language uk", entrypoint)
        self.assertNotIn("prepare-site --language uk", readme)
        self.assertIn("uk", readme.lower())
