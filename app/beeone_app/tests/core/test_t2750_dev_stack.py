"""T-2750: the pool stack runs the code of the leased worktree.

beeone_app.pth points at the stable link beeone-current (not at the worktree that "pip install -e" resolved), the bench
core is core/ of the worktree HEAD, the compose file mounts the app and the core at distinct paths, and the entrypoint
comes from a copy that outlives the worktree which created the stack (F-362, F-367, F-369).
"""

import os
import re
import subprocess
import sysconfig
from pathlib import Path

import yaml
from frappe.tests import IntegrationTestCase

APP_ROOT = Path(__file__).resolve().parents[3]
DEV = APP_ROOT / "dev"
LINK = "/home/frappe/data/beeone-current"


def _frappe_volumes():
	compose = yaml.safe_load((DEV / "docker-compose.yml").read_text(encoding="utf-8"))
	return compose["services"]["frappe"]["volumes"]


def _target(volume):
	"""Container path of a short volume spec; None when it is a variable."""
	plain = volume
	while True:
		reduced = re.sub(r"\$\{[^{}]*\}", "VAR", plain)
		if reduced == plain:
			break
		plain = reduced
	parts = plain.split(":")
	return parts[1] if len(parts) > 1 and parts[1].startswith("/") else None


class TestT2750DevStack(IntegrationTestCase):
	def test_compose_mounts_distinct_container_paths(self):
		targets = [t for t in map(_target, _frappe_volumes()) if t]
		self.assertEqual(len(targets), len(set(targets)), targets)
		self.assertIn("/home/frappe/beeone_src", targets)
		self.assertIn("/home/frappe/app_src", targets)
		self.assertIn("/dev-scripts", targets)

	def test_compose_mounts_beeone_git_dir_and_staged_scripts(self):
		volumes = "\n".join(_frappe_volumes())
		self.assertIn("${BEEONE_GIT_DIR", volumes)
		self.assertIn("${HF_DEV_SCRIPTS:-.}:/dev-scripts:ro", volumes)
		self.assertNotIn("./entrypoint.sh", volumes)

	def test_entrypoint_and_stack_use_the_link_not_pip_resolution(self):
		entrypoint = (DEV / "entrypoint.sh").read_text(encoding="utf-8")
		stack = (DEV / "stack.sh").read_text(encoding="utf-8")
		self.assertIn("APP_SRC=/home/frappe/app_src", entrypoint)
		self.assertIn('bash /dev-scripts/bench-app.sh "$APP_SRC"', entrypoint)
		self.assertIn('bench-app.sh"', stack)
		self.assertNotIn("pip install -q -e", stack)
		self.assertIn("unset BEEONE_SRC BEEONE_REPO", stack)

	def test_editable_install_points_at_the_link(self):
		if not os.path.islink(LINK):
			self.skipTest("not a persistent stack")
		pth = Path(sysconfig.get_path("purelib")) / "beeone_app.pth"
		self.assertEqual(pth.read_text(encoding="utf-8").strip(), LINK)
		import beeone_app

		self.assertEqual(os.path.dirname(beeone_app.__file__), f"{LINK}/beeone_app")
		self.assertFalse((Path(sysconfig.get_path("purelib")) / "hivefirm.pth").exists())

	def test_bench_core_is_core_of_worktree_head(self):
		if not os.path.islink(LINK):
			self.skipTest("not a persistent stack")
		repo = Path(os.path.realpath(LINK)).parent
		if not (repo / "core" / "frappe" / "__init__.py").exists():
			self.skipTest("the app is not in a BeeOne repository with core/")
		head_core = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD:core"], text=True).strip()
		bench_frappe = Path(os.environ.get("FRAPPE_BENCH_ROOT", "/home/frappe/data/frappe-bench")) / "apps" / "frappe"
		bench_tree = subprocess.check_output(["git", "-C", str(bench_frappe), "write-tree"], text=True).strip()
		self.assertEqual(bench_tree, head_core)
