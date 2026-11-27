# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The presentation of a subconto value in the ledger reports, as in 1C (user 2026-11-26: «кругом представлення
об'єкту, а не його номер»).

- a document (a submittable DocType): «Видаткова накладна УО000001577-26 від 12.11.2026» (`frappe.beeone.presentation`);
- a catalog: its title (the title field: «БУЛАВА ТРАНС ТОВ», «БТ 09-07.2025»);
- a dynamic subconto (the documents of settlements, …) keeps no DocType in the kind: the DocType is read from the
  entries that carry the value.

One `Presenter` serves one run of a report: it caches the titles and reads them in batches (`prefetch`).
"""

import frappe
from frappe.beeone.presentation import document_titles

REGISTER = "Ledger Entry"
SIDES = ("dr", "cr")
SLOTS = (1, 2, 3)
BATCH = 1000


def _is_document(doctype):
    return bool(frappe.get_meta(doctype).is_submittable)


def titles(pairs):
    """{(doctype, name): presentation} of (doctype, name) pairs; an unknown DocType or record gives the name."""
    documents, catalogs = [], {}
    for doctype, name in pairs:
        if not (doctype and name) or not frappe.db.exists("DocType", doctype):
            continue
        if _is_document(doctype):
            documents.append((doctype, name))
        else:
            catalogs.setdefault(doctype, set()).add(name)
    out = document_titles(documents) if documents else {}
    for doctype, names in catalogs.items():
        field = frappe.get_meta(doctype).title_field
        found = {}
        if field and field != "name":
            names = list(names)
            for start in range(0, len(names), BATCH):
                found.update(dict(frappe.get_all(
                    doctype, filters={"name": ["in", names[start:start + BATCH]]}, fields=["name", field], as_list=True,
                )))
        out.update({(doctype, n): found.get(n) or n for n in names})
    return out


def organization_titles(organizations):
    """«ВІМАКС ПРО», not the code 000000001, in the header lines of a report."""
    organizations = list(organizations or [])
    found = dict(frappe.get_all("Organization", filters={"name": ["in", organizations]}, fields=["name", "title"], as_list=True))
    return [found.get(name) or name for name in organizations]


def title(doctype, name):
    if not name:
        return ""
    return titles([(doctype, name)]).get((doctype, name)) or name


class Presenter:
    """present(kind, value, doctype=None) → the text of a subconto value."""

    def __init__(self):
        self.text = {}  # (kind, value) -> text
        self.kinds = {}  # kind -> (reference DocType, dynamic)

    def _kind(self, kind):
        if kind not in self.kinds:
            row = frappe.db.get_value("Subconto Kind", kind, ["reference_doctype", "is_dynamic"], as_dict=True) if kind else None
            self.kinds[kind] = ((row.reference_doctype if row else None), bool(row and row.is_dynamic))
        return self.kinds[kind]

    def _doctypes(self, kind, values):
        """{value: DocType} of a dynamic subconto, from the entries that carry the values."""
        out = {}
        values = list(values)
        for start in range(0, len(values), BATCH):
            part = values[start:start + BATCH]
            for side in SIDES:
                for i in SLOTS:
                    rows = frappe.db.sql(
                        f"""select distinct subconto_{side}_{i}, subconto_{side}_doctype_{i} from `tab{REGISTER}`
                        where subconto_{side}_kind_{i} = %s and subconto_{side}_{i} in %s
                            and coalesce(subconto_{side}_doctype_{i}, '') != ''""",
                        (kind, tuple(part)),
                    )
                    for value, doctype in rows:
                        out.setdefault(value, doctype)
        return out

    def prefetch(self, kind, values, doctypes=None):
        """Read the texts of many values of one kind at once; `doctypes` {value: DocType} when the caller knows them."""
        from frappe.beeone.accounting_query import split_typed

        values = [v for v in set(values) if v and (kind, v) not in self.text]
        if not values:
            return
        reference, dynamic = self._kind(kind)
        known = dict(doctypes or {})
        # a typed value («DocType<sep>name», a report grouped by the DocType of a dynamic subconto) knows its DocType
        names = {}
        for v in values:
            typed_doctype, name = split_typed(v)
            names[v] = name
            if typed_doctype:
                known[v] = typed_doctype
        if dynamic or not reference:
            missing = [v for v in values if v not in known]
            if missing and kind:
                found_types = self._doctypes(kind, [names[v] for v in missing])
                known.update({v: found_types.get(names[v]) for v in missing if found_types.get(names[v])})
        pairs = [(v, known.get(v) or reference, names[v]) for v in values]
        found = titles([(doctype, name) for _v, doctype, name in pairs])
        for value, doctype, name in pairs:
            self.text[(kind, value)] = found.get((doctype, name)) or name

    def __call__(self, kind, value, doctype=None):
        if not value:
            return ""
        if (kind, value) not in self.text:
            self.prefetch(kind, [value], {value: doctype} if doctype else None)
        return self.text[(kind, value)]


def selection_texts(selected):
    """[«Контрагент: ДЬЮТІ ФРІ», ...] of the subconto filters {kind: [values]} or [(kind, [values])]: the kind and the
    values by their titles, not the codes, in the header lines of a report."""
    items = list(selected.items() if isinstance(selected, dict) else selected or [])
    if not items:
        return []
    present = Presenter()
    names = dict(frappe.get_all("Subconto Kind", filters={"name": ["in", [k for k, _v in items]]}, fields=["name", "kind_name"], as_list=True))
    out = []
    for kind, values in items:
        values = [values] if isinstance(values, str) else list(values or [])
        out.append(f"{frappe._(names.get(kind) or kind)}: {', '.join(present(kind, v) for v in values)}")
    return out


def entry_texts(rows):
    """text(row, side) → «value; value» of the subconto of a Ledger Entry row; the titles of all rows read at once."""
    pairs = set()
    for row in rows:
        for side in SIDES:
            for i in SLOTS:
                value, doctype = row.get(f"subconto_{side}_{i}"), row.get(f"subconto_{side}_doctype_{i}")
                if value and doctype:
                    pairs.add((doctype, value))
    found = titles(pairs)

    def text(row, side):
        parts = []
        for i in SLOTS:
            value = row.get(f"subconto_{side}_{i}")
            if value:
                parts.append(found.get((row.get(f"subconto_{side}_doctype_{i}"), value)) or value)
        return "; ".join(parts)

    return text
