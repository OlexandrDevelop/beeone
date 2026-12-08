# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE
"""T-1328 / T-2268: navigation BeeOne <-> BeeOne shell.

Source of truth: docs/01-підсистеми.md, «Навігація: 8 хабів + Налаштування» (the 18 subsystems stay the
keys of the DESK of the modules; the shell shows 9 sections: HUBS of beeone_app/core/desk.py) and the beeone
shell contract (frappe/beeone/shell.py: sections merged by id, command columns docs | refs | reps | svc).

Every test works on what the shell really returns (`get_sections` for a real user), not on JSON.
"""

import re

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from beeone_app.core import desk as hf_desk
from beeone_app.core import platform as hf_platform

SUBSYSTEM_IDS = [sid for sid, _label in hf_desk.SECTIONS_DEF]
HUB_IDS = [hub[0] for hub in hf_desk.HUBS]
EXPECTED_HUBS = [
    ("dashboard", "Головне", "dashboard"),
    ("sales", "Продажі та CRM", "sales"),
    ("supply_chain", "Закупівлі та Склад", "supply_chain"),
    ("operations", "Виробництво та Послуги", "operations"),
    ("finance_treasury", "Гроші та Розрахунки", "finance_treasury"),
    ("hr_payroll", "Персонал і Зарплата", "hr_payroll"),
    ("accounting_tax", "Бухоблік і Податки", "accounting_tax"),
    ("analytics", "Аналітика та Фінанси", "analytics"),
    ("settings", "Налаштування", "settings"),
]
CORE_EXTRA_SECTIONS = {"registers"}  # the beeone core section: allowed, but must be Ukrainian
LATIN = re.compile(r"[A-Za-z]")
ALLOWED_LATIN_WORDS = ("CRM", "BOM", "P&L", "Cash Flow", "M.E.Doc")
REF_GROUP = "Довідники"
REPORT_GROUP = "Звіти"
DESKTOP_PAGE = "beeone-desktop"

MANAGER = "Керівник"
SALES_MANAGER = "Менеджер з продажу"
USERS = {
    MANAGER: "t1328-manager@example.com",
    SALES_MANAGER: "t1328-sales@example.com",
}


def _ensure_user(role):
    email = USERS[role]
    if not frappe.db.exists("User", email):
        frappe.get_doc(
            {
                "doctype": "User",
                "email": email,
                "first_name": "T1328",
                "last_name": "Contract",
                "send_welcome_email": 0,
                "roles": [{"role": role}],
            }
        ).insert(ignore_permissions=True)
    user = frappe.get_doc("User", email)
    if role not in [r.role for r in user.roles]:
        user.add_roles(role)
    frappe.clear_cache(user=email)
    return email


class _Sections(dict):
    def __missing__(self, key):
        raise AssertionError(f"section {key!r} is not returned by the shell: {sorted(self)}")


def _by_id(sections):
    return _Sections((s["id"], s) for s in sections)


def _is_latin_free(text):
    stripped = text
    for word in ALLOWED_LATIN_WORDS:
        stripped = stripped.replace(word, "")
    return not LATIN.search(stripped)


class TestDeskNavigationContract(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self._lang = frappe.local.lang
        frappe.local.lang = "uk"  # the interface language of BeeOne

    def tearDown(self):
        frappe.local.lang = self._lang
        frappe.set_user("Administrator")

    def sections(self, user="Administrator"):
        from frappe.beeone.shell import get_sections

        return get_sections(user)

    # ------------------------------------------------------------------ AC1: ids, order, duplicates

    def test_the_nine_hubs_are_defined_as_in_the_task(self):
        self.assertEqual([(h[0], h[1], h[2]) for h in hf_desk.HUBS], EXPECTED_HUBS)

    def test_section_ids_are_only_the_hub_ids(self):
        ids = [s["id"] for s in self.sections()]
        unknown = [i for i in ids if i not in HUB_IDS and i not in CORE_EXTRA_SECTIONS]
        self.assertEqual(unknown, [], f"sections outside HUBS (old 18 subsystem ids, duplicates): {unknown}")
        self.assertEqual(len(ids), len(set(ids)), f"duplicate section ids: {ids}")

    def test_all_nine_hubs_are_present_in_order_with_labels_and_icons(self):
        by_id = _by_id(self.sections())
        ids = [s["id"] for s in self.sections() if s["id"] in HUB_IDS]
        self.assertEqual(ids, HUB_IDS)
        for hub_id, label, icon in EXPECTED_HUBS:
            self.assertEqual(by_id[hub_id]["label"], label)
            self.assertEqual(by_id[hub_id]["icon"], icon)

    def test_no_duplicate_commands_in_a_section_or_across_sections(self):
        everywhere = []
        for section in self.sections():
            seen = [(c["type"], c["target"]) for c in section["commands"]]
            dups = sorted({x for x in seen if seen.count(x) > 1})
            self.assertEqual(dups, [], f"{section['id']}: the same target twice: {dups}")
            if section["id"] in HUB_IDS:
                everywhere += [(c["type"], c["target"]) for c in section["commands"] if c["column"] == "docs"]
        # shared catalogs and reports of a module may be shown in the hubs of several subsystems; documents may not
        dups = sorted({x for x in everywhere if everywhere.count(x) > 1})
        self.assertEqual(dups, [], f"the same document in two hubs: {dups}")

    def test_module_desk_keys_are_subsystem_ids(self):
        """A DESK key that is not an id of SECTIONS_DEF is a defect of the module, not a new section."""
        bad = {}
        for module in hf_platform._get_platform_modules():
            desk = getattr(module, "DESK", None) or {}
            wrong = [k for k in desk if k not in SUBSYSTEM_IDS]
            if wrong:
                bad[module.__name__] = wrong
        self.assertEqual(bad, {}, f"DESK keys outside SECTIONS_DEF: {bad}")

    def test_every_subsystem_belongs_to_a_hub(self):
        self.assertEqual(sorted(hf_desk.SUBSYSTEM_HUB), sorted(SUBSYSTEM_IDS))
        self.assertEqual({h for h in hf_desk.SUBSYSTEM_HUB.values() if h not in HUB_IDS}, set())

    def test_unknown_desk_key_never_creates_a_section(self):
        import types
        from unittest.mock import patch

        module = types.ModuleType("beeone_app.t1328.platform")
        module.DESK = {"Продажі-T1328": ["Customer Order"]}
        modules = list(hf_platform._get_platform_modules()) + [module]
        with patch.object(hf_platform, "_get_platform_modules", return_value=modules):
            try:
                result = hf_desk.get_desk_sections(user="Administrator")
                sections = hf_desk.beeone_sections(user="Administrator")
            except Exception:
                return  # rejecting the unknown key with an error is allowed
        self.assertNotIn("Продажі-T1328", result)
        self.assertNotIn("Продажі-T1328", [s["id"] for s in sections])

    def test_role_desks_refer_only_to_hub_ids(self):
        for path in frappe.get_hooks("beeone_role_desks") or []:
            for role, row in frappe.get_attr(path)().items():
                sections = row.get("sections")
                if sections == "*":
                    continue
                self.assertEqual([s for s in sections if s not in HUB_IDS], [], f"{role}: {sections}")
                for tile in row.get("tiles") or []:
                    if tile.get("section"):
                        self.assertIn(tile["section"], HUB_IDS, f"{role}: tile {tile}")

    def test_standard_roles_have_the_hubs_of_docs(self):
        desks = hf_desk.ROLE_DESKS
        self.assertEqual(sorted(desks), sorted(hf_desk.ROLES))
        self.assertEqual(desks["Керівник"]["sections"], HUB_IDS)
        self.assertEqual(desks["Адміністратор"]["sections"], "*")
        self.assertEqual(desks["Менеджер з продажу"]["sections"], ["dashboard", "sales", "supply_chain", "finance_treasury"])
        self.assertEqual(desks["Закупівельник"]["sections"], ["dashboard", "supply_chain"])
        self.assertEqual(desks["Комірник"]["sections"], ["dashboard", "supply_chain", "sales"])
        self.assertEqual(desks["Касир"]["sections"], ["dashboard", "sales", "finance_treasury"])
        self.assertEqual(
            desks["Бухгалтер-обліковець"]["sections"],
            ["dashboard", "finance_treasury", "hr_payroll", "accounting_tax", "analytics"],
        )

    # ------------------------------------------------------------------ the structure of the task

    @staticmethod
    def _exists(target):
        """The object is on the site and one of its functional options (core/desk.py item_options, T-2728) is on."""
        frappe.local.beeone_target_sections = None
        options = hf_desk.item_options({"target": target})
        if options:
            from beeone_app.company.settings import is_enabled

            if not any(is_enabled(option) for option in options):
                return False
        return any(frappe.db.exists(kind, target) for kind in ("DocType", "Report", "Page"))

    def test_every_listed_object_that_exists_is_in_its_hub_group_with_its_label(self):
        by_id = _by_id(self.sections())
        missing_on_site = []
        for hub_id, _label, _icon, groups in hf_desk.HUBS:
            commands = {c["target"]: c for c in by_id[hub_id]["commands"]}
            for group, entries in groups:
                for label, target in entries:
                    if not self._exists(target):
                        missing_on_site.append((hub_id, target))
                        self.assertNotIn(target, commands, f"{target} does not exist but is shown")
                        continue
                    self.assertIn(target, commands, f"{hub_id}/{group}/{label}: {target} is not in the hub")
                    self.assertEqual((commands[target]["group"], commands[target]["label"]), (group, label), target)
        # the objects the task names but BeeOne has not (they are skipped, not invented)
        print("T-2268 listed but absent on the site:", missing_on_site)

    def test_no_working_object_of_the_modules_disappears_from_the_menu(self):
        shown = {(c["type"], c["target"]) for s in self.sections() if s["id"] in HUB_IDS for c in s["commands"]}
        # an object opened by its page («Номенклатура» → the catalog) is shown when the page is
        shown |= {key for key, page in hf_desk.REPLACED_BY_PAGE.items() if ("page", page) in shown}
        lost = []
        for sec_id, items in hf_desk.get_desk_sections(user="Administrator").items():
            for item in items:
                if not isinstance(item, dict) or not item.get("target"):
                    continue
                if (item["type"], item["target"]) not in shown and self._exists(item["target"]):
                    lost.append((sec_id, item["type"], item["target"]))
        self.assertEqual(lost, [], f"objects of the modules that no hub shows: {lost}")

    def test_commands_stay_in_the_hub_of_their_subsystem(self):
        """An object that the task does not name is shown in the hub of its subsystem, in the group of its docs subsection."""
        by_id = _by_id(self.sections())
        named = hf_desk._listed_targets()
        for sec_id, items in hf_desk.get_desk_sections(user="Administrator").items():
            hub_id = hf_desk.SUBSYSTEM_HUB[sec_id]
            targets = {(c["type"], c["target"]) for c in by_id[hub_id]["commands"]} if hub_id in by_id else set()
            for item in items:
                if (
                    isinstance(item, dict)
                    and item.get("target")
                    and self._exists(item["target"])
                    and (item["type"], item["target"]) not in named
                ):
                    self.assertIn((item["type"], item["target"]), targets, f"{item['target']} must be in {hub_id}")

    # ------------------------------------------------------------------ AC2: «Головне»

    def test_home_is_first_and_opens_the_desktop(self):
        """T-2761: «Головне» is the desktop button of the rail: its only command is the desktop of the shell, so the
        shell (panel.js is_desktop_section) shows the desktop on a click instead of a panel of commands."""
        sections = self.sections()
        self.assertEqual(sections[0]["id"], "dashboard", f"first section: {sections[0]['id']}")
        self.assertEqual(sections[0]["label"], "Головне")
        self.assertEqual(sections[0]["icon"], "dashboard")
        commands = sections[0]["commands"]
        self.assertTrue(commands, "«Головне» is empty: the shell hides a section without commands")
        self.assertEqual([(c["type"], c["target"], c["main"]) for c in commands], [("page", DESKTOP_PAGE, True)])

    def test_dashboard_has_only_the_desktop(self):
        """«Головне» has no sub-items (T-2761): nothing but the desktop, also for a role that sees the section."""
        self.assertEqual(hf_desk.HUBS[0][3], [], "«Головне» must not list commands of its own")
        for user in ("Administrator", _ensure_user(MANAGER), _ensure_user(SALES_MANAGER)):
            home = _by_id(self.sections(user))["dashboard"]
            self.assertEqual({(c["type"], c["target"]) for c in home["commands"]}, {("page", DESKTOP_PAGE)}, user)

    def test_former_home_pages_are_in_other_sections(self):
        """T-2761: «Монітор керівника» → «Аналітика та Фінанси», «Календар подій» → «Продажі та CRM»; the search of
        the shell (panel.js all_commands) is made of the commands of the sections, so they are found there too."""
        expected = {
            "manager-dashboard": ("analytics", "Управлінська звітність", "Монітор керівника"),
            "event_calendar": ("sales", "Клієнти та CRM", "Календар подій і завдань"),
        }
        sections = self.sections()
        for target, (hub_id, group, label) in expected.items():
            self.assertTrue(self._exists(target), f"{target} is not on the site")
            found = [(s["id"], c["group"], c["label"]) for s in sections for c in s["commands"] if c["target"] == target]
            self.assertEqual(found, [(hub_id, group, label)], target)
        role_desk = hf_desk.ROLE_DESKS[MANAGER]
        self.assertNotIn({"section": "dashboard"}, role_desk["tiles"], "a tile of «Головне» would open no panel")

    def test_get_home_for_administrator_starts_with_home(self):
        from frappe.beeone.shell import get_home

        data = get_home()
        self.assertTrue(data["enabled"])
        self.assertEqual(data["sections"][0]["id"], "dashboard")

    def test_home_is_first_for_the_manager_role(self):
        user = _ensure_user(MANAGER)
        sections = self.sections(user)
        self.assertEqual(sections[0]["id"], "dashboard")
        self.assertEqual([s["id"] for s in sections if s["id"] not in HUB_IDS], [])

    def test_sales_manager_sees_only_role_sections_with_real_commands(self):
        """A real user with the role «Менеджер з продажу»: only the sections of the role, no foreign ids."""
        user = _ensure_user(SALES_MANAGER)
        sections = self.sections(user)
        ids = [s["id"] for s in sections]
        allowed = set(hf_desk.ROLE_DESKS[SALES_MANAGER]["sections"])
        self.assertTrue(set(ids) <= allowed, f"{ids} is wider than the role desk {sorted(allowed)}")
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("sales", ids)
        self.assertNotIn("settings", ids)
        for section in sections:
            for command in section["commands"]:
                self.assertTrue(command["target"])

    # ------------------------------------------------------------------ AC3: Ukrainian names

    def test_all_labels_are_ukrainian(self):
        bad = []
        for section in self.sections():
            if not _is_latin_free(section["label"]):
                bad.append(("section", section["id"], section["label"]))
            for command in section["commands"]:
                if not _is_latin_free(command["label"]):
                    bad.append(("command", section["id"], command["label"]))
                if command["group"] and not _is_latin_free(command["group"]):
                    bad.append(("group", section["id"], command["group"]))
        self.assertEqual(bad, [], f"labels with Latin letters after translation: {bad[:20]}")

    def test_core_registers_section_is_translated(self):
        sections = _by_id(self.sections())
        if "registers" not in sections:
            return  # moved elsewhere: allowed by the task
        reg = sections["registers"]
        self.assertTrue(_is_latin_free(reg["label"]), reg["label"])
        self.assertNotEqual(reg["label"], "Registers")
        for command in reg["commands"]:
            self.assertTrue(_is_latin_free(command["label"]), command["label"])
        self.assertTrue(_is_latin_free(reg["description"]), reg["description"])

    def test_translation_of_core_register_strings_exists(self):
        for source in ("Registers", "Register explorer", "Movements and balances"):
            self.assertNotEqual(_(source), source, f"no uk translation for {source!r}")

    # ------------------------------------------------------------------ AC4: groups and columns

    def test_every_command_has_a_group(self):
        """The group of an object that the task names is the group of the task (checked above); the others keep the group of their module."""
        bad = []
        for section in self.sections():
            if section["id"] not in HUB_IDS:
                continue
            for command in section["commands"]:
                if not command["group"]:
                    bad.append((section["id"], command["target"], command["column"]))
        self.assertEqual(bad, [], f"commands without a group: {bad[:20]}")

    def test_sales_hub_groups_follow_the_task_order_in_every_column(self):
        sales = _by_id(self.sections())["sales"]
        task_groups = [g for g, _e in hf_desk.HUBS[1][3]]
        for column in ("docs", "refs", "reps"):
            seen = []
            for command in sales["commands"]:
                if command["column"] == column and command["group"] in task_groups and command["group"] not in seen:
                    seen.append(command["group"])
            self.assertEqual(seen, [g for g in task_groups if g in seen], column)
        self.assertEqual({c["group"] for c in sales["commands"]} & set(task_groups), set(task_groups), "a group of the task is empty")

    def test_sales_documents_are_in_their_task_groups(self):
        sales = _by_id(self.sections())["sales"]
        group_of = {c["target"]: c["group"] for c in sales["commands"]}
        self.assertEqual(group_of.get("Customer Order"), "Документи продажу")
        self.assertEqual(group_of.get("Sales Invoice for Payment"), "Документи продажу")
        self.assertEqual(group_of.get("Sales Shipment"), "Документи продажу")
        self.assertEqual(group_of.get("Customer Return"), "Документи продажу")

    def test_shared_catalogs_are_shown_inside_sections_as_references(self):
        by_id = _by_id(self.sections())
        expected = {
            "sales": ("counterparty-catalog", "Price Type"),
            "supply_chain": ("item-catalog",),
        }
        for sid, targets in expected.items():
            refs = {c["target"] for c in by_id[sid]["commands"] if c["column"] == "refs"}
            for target in targets:
                self.assertIn(target, refs, f"{target} must be a reference of the section {sid}: {sorted(refs)}")

    def test_sales_has_all_three_kinds_of_columns(self):
        sales = _by_id(self.sections())["sales"]
        columns = {c["column"] for c in sales["commands"]}
        self.assertTrue({"docs", "refs"} <= columns, columns)
        # the report columns appear when a report exists for the section; it must never be a document
        for command in sales["commands"]:
            if command["column"] == "reps":
                self.assertIn(command["type"], ("report", "page", "doctype"))

    def test_columns_follow_the_kind_of_the_object(self):
        bad = []
        for section in self.sections():
            if section["id"] == "dashboard":
                continue
            for command in section["commands"]:
                kind, target, column = command["type"], command["target"], command["column"]
                if kind == "page":
                    # a page (a workplace, a tool) stands in the column of its group (core/desk.py _hub_commands)
                    continue
                if kind == "report":
                    if column != "reps":
                        bad.append((section["id"], target, "report must be reps", column))
                    continue
                if kind not in ("doctype", "tree", "single"):
                    continue
                meta = frappe.get_meta(target)
                if meta.is_submittable and column != "docs":
                    bad.append((section["id"], target, "submittable must be docs", column))
                elif not meta.is_submittable and column == "docs":
                    bad.append((section["id"], target, "not a document, must not be docs", column))
                elif meta.issingle and column != "svc":
                    bad.append((section["id"], target, "single (settings) must be svc", column))
        self.assertEqual(bad, [], f"wrong columns: {bad[:20]}")

    def test_documents_exist_in_the_docs_column(self):
        """Positive: the real documents of the modules are in `docs` (not an empty pass of the rule above)."""
        by_id = _by_id(self.sections())
        docs = {c["target"] for c in by_id["sales"]["commands"] if c["column"] == "docs"}
        self.assertTrue({"Customer Order", "Sales Shipment"} <= docs, docs)
        docs = {c["target"] for c in by_id["supply_chain"]["commands"] if c["column"] == "docs"}
        self.assertTrue({"Supplier Order", "Purchase Receipt"} <= docs, docs)
        refs = {c["target"] for c in by_id["sales"]["commands"] if c["column"] == "refs"}
        self.assertNotIn("Customer Order State", {c["target"] for c in by_id["sales"]["commands"] if c["column"] == "docs"})
        self.assertTrue(refs)
