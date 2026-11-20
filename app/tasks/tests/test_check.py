import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tasks"))
import check


def run_check(root):
    """Run check.main on a given tree without writing waves; return (errors, summary line)."""
    saved = (check.ROOT, check.TASKS, check.DOCS)
    check.ROOT, check.TASKS, check.DOCS = root, root / "tasks", root / "docs"
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            check.main(["--no-waves"])
    finally:
        check.ROOT, check.TASKS, check.DOCS = saved
    lines = out.getvalue().splitlines()
    return [l for l in lines if l.startswith("ERROR:")], lines


def make_tree(tmp, doc_rel):
    root = Path(tmp)
    (root / "tasks").mkdir()
    doc = root / "docs" / doc_rel
    doc.parent.mkdir(parents=True)
    doc.write_text("# doc\n", encoding="utf-8")
    return root


class CoverageTests(unittest.TestCase):
    def test_audits_dir_is_not_checked_for_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, "audits/2026-11-14-quality.md")
            errors, lines = run_check(root)
            self.assertEqual(errors, [], "\n".join(lines))

    def test_testing_scenarios_dir_is_not_checked_for_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, "тестування/сценарії-e2e.md")
            errors, lines = run_check(root)
            self.assertEqual(errors, [], "\n".join(lines))

    def test_uncovered_doc_in_subsystem_dir_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, "гроші/новий.md")
            errors, _ = run_check(root)
            self.assertIn("ERROR: docs/гроші/новий.md: not covered by any task", errors)

    def test_audits_and_subsystem_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_tree(tmp, "audits/a.md")
            (root / "docs" / "гроші").mkdir()
            (root / "docs" / "гроші" / "б.md").write_text("# d\n", encoding="utf-8")
            errors, _ = run_check(root)
            self.assertEqual(errors, ["ERROR: docs/гроші/б.md: not covered by any task"])

    def test_repository_has_no_errors_with_audits_present(self):
        self.assertTrue((ROOT / "docs" / "audits").is_dir())
        errors, lines = run_check(ROOT)
        self.assertEqual(errors, [], "\n".join(lines[-20:]))


if __name__ == "__main__":
    unittest.main()
