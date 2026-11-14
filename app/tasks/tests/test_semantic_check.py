import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tasks"))
import semantic_check as check


class SemanticAuditTests(unittest.TestCase):
    def test_work_section_only(self):
        body = "## Що зробити\n1. " + chr(96) + "lead_name" + chr(96) + ".\n## Тести\n- [ ] fake\n"
        self.assertEqual(check.work_identifiers(body), {"lead_name"})

    def test_missing_alias_does_not_satisfy_contract(self):
        body = "## Що зробити\n1. " + chr(96) + "title" + chr(96) + ".\n## Тести\n"
        missing = set(check.CONTRACTS["crm/ліди.md"]["fields"]) - check.work_identifiers(body)
        self.assertIn("lead_name", missing)

    def test_checks_are_not_evidence(self):
        self.assertEqual(check.checklist_count("## Тести\n- [x] ready\n- [ ] pending\n## End\n"), 2)

    def test_repository_contracts(self):
        errors, report = check.inspect(ROOT)
        self.assertEqual(errors, [], "\n".join(errors))
        self.assertEqual(report["audited_contracts"], 4)


if __name__ == "__main__":
    unittest.main()
