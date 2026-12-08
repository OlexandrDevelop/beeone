# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2754: «Бух» / «Упр» instead of «Відображати в бухобліку / управлінському обліку» in the lists and the forms, and the
two flags as compact chips at the right end of the group tabs of a document form.

The chips are the platform mechanism beeone.form.FLAGS (core form template, country-neutral); BeeOne declares the
fields and their full names (the tooltip) in beeone_form_layout.js. The messages of the posting check stay full.
"""

import re
from pathlib import Path

import frappe
from frappe.translate import get_translations_from_apps

from beeone_app.core.document import LEDGER_FLAG, MANAGEMENT_FLAG, check_reflect_flags
from beeone_app.tests.base import BeeOneTestCase

LAYOUT_JS = Path(__file__).resolve().parents[2] / "public" / "js" / "beeone_form_layout.js"
SHORT = {LEDGER_FLAG: "Бух", MANAGEMENT_FLAG: "Упр"}
FULL = {LEDGER_FLAG: "Відображати в бухгалтерському обліку", MANAGEMENT_FLAG: "Відображати в управлінському обліку"}
CYRILLIC = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")


def core_source(*parts) -> str:
    return Path(frappe.get_app_path("frappe", "public", *parts)).read_text(encoding="utf-8")


def declared_flags() -> list:
    """[[fieldname, hint]] of beeone.form.FLAGS in the BeeOne layout."""
    block = re.search(r"F\.FLAGS\s*=\s*\[(.*?)\];", LAYOUT_JS.read_text(encoding="utf-8"), re.S).group(1)
    return re.findall(r"\['([a-z_]+)',\s*'([^']+)'\]", block)


def doctypes_with(fieldname: str) -> list:
    """Every DocType of the site with the field: the standard ones and those given it by a Custom Field."""
    standard = frappe.get_all("DocField", filters={"fieldname": fieldname, "parenttype": "DocType"}, pluck="parent")
    custom = frappe.get_all("Custom Field", filters={"fieldname": fieldname}, pluck="dt")
    return sorted(set(standard) | set(custom))


class TestT2754FlagChips(BeeOneTestCase):
    def test_every_document_shows_the_short_names(self):
        """AC1: the label of both flags is «Бух» / «Упр» in Ukrainian for every DocType that has them, with the
        DocType context too (a context row of a module csv must not bring the long name back)."""
        translations = get_translations_from_apps("uk", ["beeone_app"])
        checked = 0
        for fieldname, short in SHORT.items():
            names = doctypes_with(fieldname)
            self.assertGreater(len(names), 20, fieldname)
            for doctype in names:
                df = frappe.get_meta(doctype).get_field(fieldname)
                self.assertEqual(df.fieldtype, "Check", doctype)
                with self.subTest(doctype=doctype, field=fieldname):
                    self.assertEqual(translations.get(f"{df.label}:{doctype}", translations.get(df.label)), short)
                checked += 1
        self.assertGreater(checked, 90)

    def test_no_translation_keeps_the_long_label(self):
        """AC1: no uk.csv of BeeOne translates the label keys of the flags to the long names any more."""
        app = Path(frappe.get_app_path("beeone_app"))
        rows = []
        for csv in app.rglob("translations/uk.csv"):
            for line in csv.read_text(encoding="utf-8").splitlines():
                if re.match(r"Reflect [Ii]n (Ledger|Management),", line) and not re.match(r"Reflect [Ii]n \w+,(Бух|Упр)(,|$)", line):
                    rows.append(f"{csv.relative_to(app)}: {line}")
        self.assertEqual(rows, [])

    def test_full_names_are_the_tooltips(self):
        """AC1, AC3: BeeOne declares both flags for the chips with an English hint translated to the full name."""
        flags = dict(declared_flags())
        self.assertEqual(list(flags), [LEDGER_FLAG, MANAGEMENT_FLAG])
        translations = get_translations_from_apps("uk", ["beeone_app"])
        for fieldname, hint in flags.items():
            self.assertFalse(CYRILLIC.search(hint), hint)
            self.assertEqual(translations.get(hint), FULL[fieldname])
        self.assertTrue(translations.get("Document flags"))

    def test_error_messages_stay_full(self):
        """AC1: posting a document with both flags off names them in full."""
        doctype = next(d for d in doctypes_with(MANAGEMENT_FLAG) if frappe.get_meta(d).has_field(LEDGER_FLAG) and frappe.get_meta(d).is_submittable)
        doc = frappe.new_doc(doctype)
        doc.set(LEDGER_FLAG, 0)
        doc.set(MANAGEMENT_FLAG, 0)
        with self.assertRaisesRegex(frappe.ValidationError, "«Відображати в бухобліку» або «Відображати в управлінському обліку»"):
            check_reflect_flags(doc)

    def test_core_mechanism_is_generic(self):
        """AC2, AC3: the form template takes the flag fields out of the groups into the chips of the tab strip, the chips
        follow the field status (hidden / read only / permissions / posted) and the core has no field names nor
        Ukrainian strings of the mechanism; the list puts the hint into the column tooltip."""
        src = core_source("js", "beeone", "form", "index.js")
        for needle in (
            "F.FLAGS = F.FLAGS || [];",
            "F.flag_hint =",
            "F.render_flags =",
            "F.toggle_flag =",
            'class="bf-flags"',
            "frm.bf_flags",
            "f.get_status()",
            ".bf-main > .bf-tabs > .bf-flags",
        ):
            self.assertIn(needle, src)
        # the flags are taken before the head, the dialog and the groups: a flag is never shown twice
        spec = src[src.index("F.spec = function") : src.index("// ---------------------------------------------------------------- layout")]
        self.assertLess(spec.index("const flags ="), spec.index("const header_fields ="))
        self.assertIn("used.add(n)", spec[spec.index("const flags =") :][:200])
        block = src[src.index("F.FLAGS = F.FLAGS"): src.index("F.DETAILS = F.DETAILS")] + src[src.index("F.flag_state ="): src.index("F.render_dirty =")]
        self.assertNotIn("reflect_in", block)
        self.assertFalse(CYRILLIC.search(block))
        self.assertIn("beeone.form.flag_hint", core_source("js", "frappe", "list", "list_view.js"))
        self.assertIn(".bf-flag.is-on", core_source("scss", "beeone", "_form.scss"))
