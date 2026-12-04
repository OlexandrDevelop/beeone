"""VAT rate contract from docs/номенклатура/ставки-пдв.md."""
from decimal import Decimal, InvalidOperation
import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.model.delete_doc import get_linked_docs, get_dynamic_linked_docs
from beeone_app.core.catalog import HiveFirmCatalog

# «Предвизначені елементи»: identifier, name, kind, rate
SUPPLIED_RATES = (
    ("vat_20", "20 %", "taxable", 20),
    ("vat_7", "7 %", "taxable", 7),
    ("vat_14", "14 %", "taxable", 14),
    ("vat_0", "0 %", "taxable", 0),
    ("vat_exempt", "Без ПДВ", "exempt", 0),
    ("vat_not_object", "Не об'єкт", "not_object", 0),
)
SUPPLIED = {row[0] for row in SUPPLIED_RATES}


class VATRate(HiveFirmCatalog):
    def before_insert(self):
        self.vat_code = getseries("HF-VAT-", 3)
        if len(self.vat_code) > 3:
            frappe.throw(_("Вичерпано діапазон кодів ставок ПДВ"))

    def validate(self):
        super().validate()
        self.vat_name = (self.vat_name or "").strip()
        if not self.vat_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if self.vat_kind not in {"taxable", "exempt", "not_object"}:
            frappe.throw(_("Не заповнено поле „Вид ставки“"))
        try:
            number = Decimal(str(self.rate))
        except (InvalidOperation, TypeError, ValueError):
            frappe.throw(_("Ставка має бути від 0 до 100"))
        if not number.is_finite() or number < 0 or number > 100 or number != number.quantize(Decimal("0.01")):
            frappe.throw(_("Ставка має бути від 0 до 100"))
        if self.vat_kind != "taxable" and number != 0:
            frappe.throw(_("Для виду „{0}“ ставка має бути 0").format(self.vat_kind))
        if self.vat_kind == "taxable" and frappe.db.exists("VAT Rate", {"name": ["!=", self.name or ""], "vat_kind": "taxable", "rate": self.rate}):
            frappe.throw(_("Ставка {0} % уже є").format(self.rate))
        previous = self.get_doc_before_save()
        if previous:
            if previous.vat_code != self.vat_code:
                frappe.throw(_("Код ставки ПДВ змінювати не можна"))
            changed = (previous.rate != self.rate or previous.vat_kind != self.vat_kind)
            if changed and (self.name in SUPPLIED or get_linked_docs(self) or get_dynamic_linked_docs(self)):
                frappe.throw(_("Ставку не можна змінити: вона використовується; створіть нову"))
        if self.name in SUPPLIED and self.disabled:
            frappe.throw(_("Предвизначену ставку не можна позначити на видалення"))

    def on_trash(self):
        if self.name in SUPPLIED or get_linked_docs(self) or get_dynamic_linked_docs(self):
            frappe.throw(_("Предвизначену або використану ставку не можна видалити"))


def ensure_supplied_rates():
    """Create the missing predefined rates (a new site: after_install; an existing one: patch t2609_supplied_vat_rates).

    Idempotent and data-preserving: an existing element is never changed or renamed. A predefined rate is skipped,
    with a log line, when the site already has a taxable rate of the same value (a taxable rate is unique) or an
    element with its name (`vat_name` is unique): the user's element keeps its identity and references.
    """
    if not frappe.db.table_exists("VAT Rate"):
        return []
    created = []
    for name, title, kind, rate in SUPPLIED_RATES:
        if frappe.db.exists("VAT Rate", name):
            continue
        same = frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": rate}, "name") if kind == "taxable" else None
        same = same or frappe.db.get_value("VAT Rate", {"vat_name": title}, "name")
        if same:
            frappe.logger("beeone_app").info(f"VAT Rate {name} is not created: the site has {same}")
            continue
        doc = frappe.get_doc({"doctype": "VAT Rate", "vat_name": title, "vat_kind": kind, "rate": rate, "disabled": 0})
        doc.insert(ignore_permissions=True, set_name=name)
        created.append(name)
    return created
