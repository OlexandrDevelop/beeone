"""Static contract of the Easypanel deploy kit in the repository root (T-1326). No docker needed."""

import re
import unittest
from pathlib import Path

import yaml

import beeone_app

ROOT = Path(beeone_app.__file__).resolve().parents[1]
REQUIRED_SERVICES = {"redis-cache", "redis-queue", "init", "backend", "websocket", "worker", "scheduler", "frontend"}


def _compose():
	return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))


def _depends_on(service):
	deps = service.get("depends_on") or {}
	return deps if isinstance(deps, dict) else {name: {} for name in deps}


class TestDeployKit(unittest.TestCase):
	def test_dockerfile_takes_beeone_from_public_github(self):
		text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
		self.assertIn("https://github.com/OlexandrDevelop/beeone.git", text)
		self.assertRegex(text, r"ARG BEEONE_REF=beeone-16")

	def test_compose_has_all_services(self):
		services = _compose()["services"]
		self.assertFalse(REQUIRED_SERVICES - set(services), REQUIRED_SERVICES - set(services))

	def test_database_is_postgres_16_only(self):
		services = _compose()["services"]
		images = [str(s.get("image", "")) for s in services.values()]
		self.assertEqual(sum(1 for i in images if i == "postgres:16"), 1)
		self.assertFalse([i for i in images if re.search(r"maria|mysql", i)])

	def test_frontend_exposes_8080_and_nothing_publishes_ports(self):
		services = _compose()["services"]
		self.assertIn("8080", [str(p) for p in services["frontend"].get("expose", [])])
		self.assertEqual([n for n, s in services.items() if "ports" in s], [])

	def test_required_variables_fail_fast(self):
		text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
		for var in ("SITE_NAME", "DB_ROOT_PASSWORD", "ADMIN_PASSWORD"):
			self.assertRegex(text, r"\$\{%s:\?[^}]*\}" % var)

	def test_app_services_wait_for_init(self):
		services = _compose()["services"]
		for name in ("backend", "worker", "scheduler"):
			dep = _depends_on(services[name]).get("init")
			self.assertIsNotNone(dep, name)
			self.assertEqual(dep.get("condition"), "service_completed_successfully", name)

	def test_local_ports_live_only_in_override_file(self):
		override = yaml.safe_load((ROOT / "compose.ports.yaml").read_text(encoding="utf-8"))
		self.assertIn("ports", override["services"]["frontend"])

	def test_deploy_guide_is_ukrainian_and_names_easypanel_deploy(self):
		text = (ROOT / "DEPLOY.md").read_text(encoding="utf-8")
		self.assertRegex(text, r"[а-яіїєґА-ЯІЇЄҐ]")
		self.assertIn("Easypanel", text)
		self.assertIn("Deploy", text)
