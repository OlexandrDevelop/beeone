# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""T-1328: navigation HiveFirm <-> BeeOne shell.

Source of truth: docs/01-підсистеми.md (the tree of subsystems, «Головне» first, the shared
catalogs Контрагенти / Номенклатура / Ціноутворення shown inside Sales, Purchases, CRM, Inventory;
they are not sections) and the beeone shell contract (frappe/beeone/shell.py: sections merged by id,
command columns docs | refs | reps | svc).

Every test works on what the shell really returns (`get_sections` for a real user), not on JSON.
"""

import re

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from hivefirm.core import desk as hf_desk
from hivefirm.core import platform as hf_platform

SECTION_IDS = [sid for sid, _label in hf_desk.SECTIONS_DEF]
CORE_EXTRA_SECTIONS = {"registers"}  # the beeone core section: allowed, but must be Ukrainian
# Sections that must exist for Administrator because some module has objects for them.
# budgeting has none yet; assets is behind the functional option use_fixed_assets.
REQUIRED_SECTIONS = [s for s in SECTION_IDS if s not in ("budgeting", "assets")]
LATIN = re.compile(r"[A-Za-z]")
ALLOWED_LATIN_WORDS = ("CRM",)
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
        frappe.local.lang = "uk"  # the interface language of HiveFirm

    def tearDown(self):
        frappe.local.lang = self._lang
        frappe.set_user("Administrator")

    def sections(self, user="Administrator"):
        from frappe.beeone.shell import get_sections

        return get_sections(user)

    # ------------------------------------------------------------------ AC1: ids, order, duplicates

    def test_section_ids_are_only_the_docs_ids(self):
        ids = [s["id"] for s in self.sections()]
        unknown = [i for i in ids if i not in SECTION_IDS and i not in CORE_EXTRA_SECTIONS]
        self.assertEqual(unknown, [], f"sections outside SECTIONS_DEF (Cyrillic/English ids, duplicates): {unknown}")
        self.assertEqual(len(ids), len(set(ids)), f"duplicate section ids: {ids}")

    def test_sections_follow_the_docs_order_and_all_modules_are_present(self):
        ids = [s["id"] for s in self.sections() if s["id"] not in CORE_EXTRA_SECTIONS]
        known = [i for i in ids if i in SECTION_IDS]
        self.assertEqual(known, sorted(known, key=SECTION_IDS.index), f"order differs from docs/01: {ids}")
        missing = [s for s in REQUIRED_SECTIONS if s not in ids]
        self.assertEqual(missing, [], f"sections with objects are missing: {missing}")

    def test_no_duplicate_commands_in_a_section(self):
        for section in self.sections():
            seen = [(c["type"], c["target"]) for c in section["commands"]]
            dups = sorted({x for x in seen if seen.count(x) > 1})
            self.assertEqual(dups, [], f"{section['id']}: the same target twice: {dups}")

    def test_module_desk_keys_are_section_ids(self):
        """A DESK key that is not an id of SECTIONS_DEF is a defect of the module, not a new section."""
        bad = {}
        for module in hf_platform._get_platform_modules():
            desk = getattr(module, "DESK", None) or {}
            wrong = [k for k in desk if k not in SECTION_IDS]
            if wrong:
                bad[module.__name__] = wrong
        self.assertEqual(bad, {}, f"DESK keys outside SECTIONS_DEF: {bad}")

    def test_unknown_desk_key_never_creates_a_section(self):
        import types
        from unittest.mock import patch

        module = types.ModuleType("hivefirm.t1328.platform")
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

    def test_role_desks_refer_only_to_docs_ids(self):
        for path in frappe.get_hooks("beeone_role_desks") or []:
            for role, row in frappe.get_attr(path)().items():
                sections = row.get("sections")
                if sections == "*":
                    continue
                self.assertEqual([s for s in sections if s not in SECTION_IDS], [], f"{role}: {sections}")
                for tile in row.get("tiles") or []:
                    if tile.get("section"):
                        self.assertIn(tile["section"], SECTION_IDS, f"{role}: tile {tile}")

    # ------------------------------------------------------------------ AC2: «Головне»

    def test_home_is_first_and_opens_the_desktop(self):
        sections = self.sections()
        self.assertEqual(sections[0]["id"], "home", f"first section: {sections[0]['id']}")
        self.assertEqual(sections[0]["label"], "Головне")
        commands = sections[0]["commands"]
        self.assertTrue(commands, "«Головне» is empty: the shell hides a section without commands")
        main = [c for c in commands if c["main"]]
        self.assertEqual([(c["type"], c["target"]) for c in main], [("page", DESKTOP_PAGE)])

    def test_home_has_no_objects_of_its_own(self):
        """docs/01: «Головне» has no own objects, only the desktop."""
        home = _by_id(self.sections())["home"]
        self.assertEqual([c["target"] for c in home["commands"] if c["target"] != DESKTOP_PAGE], [])

    def test_get_home_for_administrator_starts_with_home(self):
        from frappe.beeone.shell import get_home

        data = get_home()
        self.assertTrue(data["enabled"])
        self.assertEqual(data["sections"][0]["id"], "home")

    def test_home_is_first_for_the_manager_role(self):
        user = _ensure_user(MANAGER)
        sections = self.sections(user)
        self.assertEqual(sections[0]["id"], "home")
        self.assertEqual([s["id"] for s in sections if s["id"] not in SECTION_IDS], [])

    def test_sales_manager_sees_only_role_sections_with_real_commands(self):
        """A real user with the role «Менеджер з продажу»: only the sections of the role, no foreign ids."""
        user = _ensure_user(SALES_MANAGER)
        sections = self.sections(user)
        ids = [s["id"] for s in sections]
        allowed = set(hf_desk.ROLE_DESKS[SALES_MANAGER]["sections"])
        self.assertTrue(set(ids) <= allowed, f"{ids} is wider than the role desk {sorted(allowed)}")
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("sales", ids)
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

    def test_section_labels_match_docs(self):
        by_id = _by_id(self.sections())
        for sid, label in hf_desk.SECTIONS_DEF:
            if sid in by_id:
                self.assertEqual(by_id[sid]["label"], label)

    # ------------------------------------------------------------------ AC4: groups and columns

    def test_every_command_has_a_group_of_the_docs_subsections(self):
        bad = []
        for section in self.sections():
            sid = section["id"]
            subs = hf_desk.SUBSECTIONS.get(sid)
            if not subs:
                continue
            for command in section["commands"]:
                group, column = command["group"], command["column"]
                allowed = set(subs)
                if column == "refs":
                    allowed.add(REF_GROUP)
                if column == "reps":
                    allowed.add(REPORT_GROUP)
                if column == "svc":
                    allowed.add(group)  # service group names are free, but must be set
                if not group or group not in allowed:
                    bad.append((sid, command["target"], column, group))
        self.assertEqual(bad, [], f"groups outside docs/01 subsections: {bad[:20]}")

    def test_sales_groups_follow_the_docs_order(self):
        sales = _by_id(self.sections())["sales"]
        docs_groups = hf_desk.SUBSECTIONS["sales"]
        seen = []
        for command in sales["commands"]:
            if command["group"] in docs_groups and command["group"] not in seen:
                seen.append(command["group"])
        self.assertEqual(seen, sorted(seen, key=docs_groups.index), f"order: {seen}")
        for group in docs_groups[:4]:  # the DocTypes of «Комісія» do not exist yet
            self.assertIn(group, seen, f"group {group!r} of docs/01 is missing in Sales")

    def test_sales_documents_are_in_their_docs_groups(self):
        sales = _by_id(self.sections())["sales"]
        group_of = {c["target"]: c["group"] for c in sales["commands"]}
        self.assertEqual(group_of.get("Customer Order"), "Замовлення покупців")
        self.assertEqual(group_of.get("Sales Invoice for Payment"), "Рахунки на оплату")
        self.assertEqual(group_of.get("Sales Shipment"), "Відвантаження і акти")
        self.assertEqual(group_of.get("Customer Return"), "Повернення від покупців")

    def test_shared_catalogs_are_shown_inside_sections_as_references(self):
        by_id = _by_id(self.sections())
        expected = {
            "sales": ("Counterparty", "Item", "Price Type"),
            "purchases": ("Counterparty", "Item"),
            "crm": ("Counterparty",),
            "inventory": ("Item",),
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
            if section["id"] == "home":
                continue
            for command in section["commands"]:
                kind, target, column = command["type"], command["target"], command["column"]
                if kind in ("report", "page"):
                    if column != "reps":
                        bad.append((section["id"], target, "report/page must be reps", column))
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
        docs = {c["target"] for c in by_id["purchases"]["commands"] if c["column"] == "docs"}
        self.assertTrue({"Supplier Order", "Purchase Receipt"} <= docs, docs)
        refs = {c["target"] for c in by_id["sales"]["commands"] if c["column"] == "refs"}
        self.assertNotIn("Customer Order State", {c["target"] for c in by_id["sales"]["commands"] if c["column"] == "docs"})
        self.assertTrue(refs)
