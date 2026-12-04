# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""FND-010: the HiveFirm desk hooks follow the beeone contract (T-1327).

beeone (frappe/beeone/shell.py) expects `beeone_sections` to return a list of section dicts
and `beeone_role_desks` to return {role: {"sections": [...] | "*"}}.
"""

import frappe
from frappe.tests import IntegrationTestCase

COLUMNS = {"docs", "refs", "reps", "svc"}
MANAGER = "Керівник"
MANAGER_USER = "fnd010-contract-manager@example.com"


def _hook_results(hook, *args):
    out = []
    for path in frappe.get_hooks(hook) or []:
        out.append(frappe.get_attr(path)(*args))
    return out


def _assert_sections(case, sections):
    case.assertIsInstance(sections, list)
    case.assertTrue(sections, "the list of sections must not be empty")
    for section in sections:
        case.assertIsInstance(section, dict, f"section must be a dict, got {section!r}")
        case.assertTrue(section.get("id"))
        case.assertTrue(section.get("label"))
        case.assertTrue(section.get("commands"), f"section {section.get('id')} has no commands")
        for command in section["commands"]:
            case.assertIn(command.get("column"), COLUMNS, f"{section['id']}: {command}")
            case.assertTrue(command.get("target"), f"{section['id']}: {command}")
            case.assertTrue(command.get("type"), f"{section['id']}: {command}")


class TestFnd010BeeoneDeskContract(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_hook_returns_list_of_section_dicts(self):
        """The registered beeone_sections hooks return a list of dicts, not a dict of lists."""
        results = _hook_results("beeone_sections", "Administrator")
        self.assertTrue(results, "beeone_app must register beeone_sections")
        for result in results:
            self.assertIsInstance(result, list)
            for section in result:
                self.assertIsInstance(section, dict, f"got {section!r}")
                self.assertTrue(section.get("id"))
                self.assertIn("commands", section)

    def test_get_sections_administrator(self):
        from frappe.beeone.shell import get_sections

        _assert_sections(self, get_sections("Administrator"))

    def test_get_home_administrator(self):
        from frappe.beeone.shell import get_home

        home = get_home()
        self.assertTrue(home["enabled"])
        _assert_sections(self, home["sections"])

    def test_get_bootinfo_administrator(self):
        from frappe.boot import get_bootinfo

        bootinfo = get_bootinfo()
        self.assertTrue(bootinfo)

    def test_role_desks_shape(self):
        """beeone_role_desks gives {role: {"sections": [...] | "*"}} for every role."""
        results = _hook_results("beeone_role_desks")
        self.assertTrue(results, "beeone_app must register beeone_role_desks")
        seen = set()
        for matrix in results:
            self.assertIsInstance(matrix, dict)
            for role, row in matrix.items():
                seen.add(role)
                self.assertIsInstance(row, dict, f"{role}: {row!r}")
                sections = row.get("sections")
                self.assertTrue(
                    sections == "*" or isinstance(sections, list),
                    f"{role}: sections must be a list or '*', got {sections!r}",
                )
        self.assertIn(MANAGER, seen)

    def test_sections_for_manager_role(self):
        """A real user with the role «Керівник» gets a non-empty list of sections."""
        from frappe.beeone.shell import get_sections

        if not frappe.db.exists("User", MANAGER_USER):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": MANAGER_USER,
                    "first_name": "Fnd010",
                    "last_name": "Manager",
                    "send_welcome_email": 0,
                    "roles": [{"role": MANAGER}],
                }
            ).insert(ignore_permissions=True)
        user = frappe.get_doc("User", MANAGER_USER)
        if MANAGER not in [r.role for r in user.roles]:
            user.add_roles(MANAGER)
        frappe.clear_cache(user=MANAGER_USER)
        _assert_sections(self, get_sections(MANAGER_USER))
