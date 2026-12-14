"""Organization catalog."""

import re

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, nowdate, today, validate_email_address

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.company.utils import first_document_date, is_used, next_code, used_in

LEGAL_ENTITY = "legal_entity"
INDIVIDUAL_ENTREPRENEUR = "individual_entrepreneur"
VAT_NUMBER_LENGTH = 12
MAX_IMAGE_BYTES = 2 * 1024 * 1024
IMAGE_FIELDS = ("logo", "stamp_image", "signature_image")
IMAGE_SIGNATURES = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
}
FOP_RESPONSIBLES = (("head", "Підприємець"), ("chief_accountant", "Головний бухгалтер"))
KVED_CLASS =re.compile(r"^\d{2}\.\d{2}$")


def _is_valid(validator, code) -> bool:
    """Run a throwing localization validator without leaving its message in the log."""
    log = list(getattr(frappe.local, "message_log", None) or [])
    try:
        validator(code)
        return True
    except Exception:
        return False
    finally:
        frappe.local.message_log = log


def _file_name(url) -> str:
    name = frappe.db.get_value("File", {"file_url": url}, "file_name")
    return name or str(url).rsplit("/", 1)[-1]


def _is_valid_image(url) -> bool:
    """PNG or JPG by extension and by signature, not larger than MAX_IMAGE_BYTES.

    The content is inspected when the File record exists; a bare URL is checked by extension only.
    """
    extension = _file_name(url).rsplit(".", 1)[-1].lower()
    signatures = IMAGE_SIGNATURES.get(extension)
    if not signatures:
        return False
    name = frappe.db.get_value("File", {"file_url": url}, "name")
    if not name:
        return True
    try:
        content = frappe.get_doc("File", name).get_content()
    except Exception:
        return False
    if isinstance(content, str):
        content = content.encode("latin-1", "ignore")
    return len(content) <= MAX_IMAGE_BYTES and content.startswith(signatures)


def account_label(name, row=None) -> str:
    """Bank account as shown to users: «IBAN, bank»."""
    row = row or frappe.db.get_value("Bank Account", name, ["iban", "bank", "title"], as_dict=True)
    if not row:
        return name
    bank = frappe.db.get_value("Bank", row.bank, "title") if row.bank else None
    return ", ".join(part for part in (row.iban or row.title or name, bank) if part)


def suggest_main(doctype, name) -> bool:
    """After the first bank account / cash box of an organization offer to make it the main one.

    Returns True when the suggestion is shown.
    """
    if doctype == "Bank Account":
        row = frappe.db.get_value("Bank Account", name, ["owner_type", "owner"], as_dict=True)
        if not row or row.owner_type != "organization" or not row.owner:
            return False
        field, text = "main_bank_account", _("Зробити рахунок „{0}“ основним?").format(account_label(name))
    elif doctype == "Cash Box":
        row = frappe.db.get_value("Cash Box", name, ["organization", "title"], as_dict=True)
        if not row or not row.organization:
            return False
        field, text = "main_cash_box", _("Зробити касу „{0}“ основною?").format(row.title or name)
        row.owner = row.organization
    else:
        return False
    organization = row.owner
    if not frappe.db.exists("Organization", organization) or frappe.db.get_value("Organization", organization, field):
        return False
    frappe.msgprint(
        text,
        title=_("Основний рахунок") if field == "main_bank_account" else _("Основна каса"),
        primary_action={
            "label": _("Так"),
            "server_action": "beeone_app.company.doctype.organization.organization.set_main",
            "args": {"organization": organization, "field": field, "value": name},
        },
    )
    return True


@frappe.whitelist()
def set_main(organization, field, value):
    """Action of the suggestion: write the chosen account / cash box as the main one."""
    if field not in ("main_bank_account", "main_cash_box"):
        frappe.throw(_("Недопустиме поле"))
    doc = frappe.get_doc("Organization", organization)
    doc.check_permission("write")
    doc.set(field, value)
    doc.save()


def get_single_organization():
    """The only organization not marked for deletion, else None (auto-fill of the hidden «Організація»)."""
    names = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
    return names[0] if len(names) == 1 else None


@frappe.whitelist()
def get_command_filters(organization):
    """Filters of the form commands «Банківські рахунки» and «Каси»."""
    return {
        "Bank Account": {"owner_type": "organization", "owner": organization},
        "Cash Box": {"organization": organization},
    }


def code_column(row) -> str:
    """Value of the «Код ЄДРПОУ / РНОКПП» column: edrpou of a legal entity, rnokpp of a sole proprietor."""
    return (row.get("rnokpp") if row.get("legal_entity_kind") == "individual_entrepreneur" else row.get("edrpou")) or ""


@frappe.whitelist()
def search_link(doctype, txt, searchfield, start, page_len, filters, **kwargs):
    """Picker query: title and code, by title, full_name, edrpou, rnokpp; marked ones are hidden;
    the result is limited by User Permission (get_list applies them)."""
    txt = (txt or "").strip()
    or_filters = [["Organization", f, "like", f"%{txt}%"] for f in ("title", "full_name", "edrpou", "rnokpp", "name")]
    rows = frappe.get_list(
        "Organization",
        filters={"deletion_mark": 0},
        or_filters=or_filters if txt else None,
        fields=["name", "title", "legal_entity_kind", "edrpou", "rnokpp"],
        order_by="title asc",
        limit_start=int(start or 0),
        limit_page_length=int(page_len or 20),
    )
    return [(r.name, r.title, code_column(r)) for r in rows]


# the records of the organization itself: made on its insert (after_insert, ensure_fop_responsibles), they are not
# documents of the organization and do not lock its kind
OWN_RECORDS = ("Accounting Policy", "Cash Box", "Responsible Person")

def count_plan_organizations(exclude=None) -> int:
    """The organizations the plan of BeeOne Cloud counts (hook beeone_organizations_count): not marked for deletion,
    not the demo one."""
    from beeone_app.company.first_run import DEMO_TAG

    filters = {"deletion_mark": 0}
    if exclude:
        filters["name"] = ("!=", exclude)
    demo = frappe.db.count("Organization", {**filters, "_user_tags": ["like", f"%{DEMO_TAG}%"]})
    return frappe.db.count("Organization", filters) - demo


class Organization(BeeOneCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    @property
    def current_tax_system(self):
        return self.get_current_tax_system()

    @current_tax_system.setter
    def current_tax_system(self, value):
        """Virtual field: a written value is ignored, it is always calculated."""

    def get_current_tax_system(self, on_date=None):
        """Tax system of the latest accounting policy record valid on the date (None if no record)."""
        if not self.name or not frappe.db.exists(self.doctype, self.name):
            return None
        return frappe.db.get_value(
            "Accounting Policy",
            {"organization": self.name, "valid_from": ("<=", getdate(on_date or nowdate()))},
            "tax_system",
            order_by="valid_from desc, creation desc",
        )

    def onload(self):
        self.set_onload("current_tax_system", self.get_current_tax_system())
        from beeone_app.company.settings import is_enabled

        self.set_onload("use_multiple_organizations", is_enabled("use_multiple_organizations"))
        self.set_onload("has_documents", bool(self.name) and self._has_documents())

    def validate(self):
        super().validate()
        self._check_code_unique()
        self._check_names()
        self._check_email()
        self._check_main_kved()
        self._check_activity_start()
        self._check_images()
        self._check_kind_unchanged()
        self._check_deletion_mark()
        self._check_plan_limit()
        if self.legal_entity_kind == LEGAL_ENTITY:
            self._check_edrpou()
        elif self.legal_entity_kind == INDIVIDUAL_ENTREPRENEUR:
            self._check_proprietor()
        self._check_vat_number()
        self._check_document_prefix()
        self._check_main_bank_account()
        self._check_main_cash_box()
        self._check_own_counterparty()
        self._check_consolidation_parent()
        self._check_consolidation_share()

    def _check_consolidation_share(self):
        """The ownership share of the parent: not more than 100 %; empty (0) means 100 %."""
        share = float(self.get("consolidation_share") or 0)
        if not self.get("consolidation_parent"):
            self.consolidation_share = None
        elif not 0 <= share <= 100:
            frappe.throw(_("Частка володіння материнської організації має бути від 0 до 100 %"))

    def _check_consolidation_parent(self):
        """The group of the consolidated statements is one level: the parent is not the organization itself and has
        no parent of its own, and an organization with subsidiaries is not a subsidiary (forms/fin_consolidated)."""
        parent = self.get("consolidation_parent")
        if not parent:
            return
        if parent == self.name:
            frappe.throw(_("Організація не може бути материнською для себе"))
        if frappe.db.get_value("Organization", parent, "consolidation_parent"):
            frappe.throw(_("Організація „{0}“ сама є дочірньою: вкажіть материнську організацію групи").format(parent))
        if self.name and frappe.db.exists("Organization", {"consolidation_parent": self.name}):
            frappe.throw(_("Організація має дочірні організації і не може бути дочірньою"))

    def before_save(self):
        if not self.get("own_counterparty"):
            self.own_counterparty = self._find_own_counterparty()

    def own_code(self):
        """Code the own counterparty is matched by: ЄДРПОУ (legal entity) or РНОКПП (sole proprietor)."""
        if self.legal_entity_kind == INDIVIDUAL_ENTREPRENEUR:
            return None if self.refused_rnokpp else (self.rnokpp or "").strip() or None
        return (self.edrpou or "").strip() or None

    def _find_own_counterparty(self):
        code = self.own_code()
        if not code:
            return None
        found = frappe.get_all(
            "Counterparty", filters={"edrpou": code, "is_group": 0, "deletion_mark": 0}, pluck="name", limit=2
        )
        return found[0] if len(found) == 1 else None

    def _check_own_counterparty(self):
        counterparty = self.get("own_counterparty")
        if not counterparty:
            return
        row = frappe.db.get_value("Counterparty", counterparty, ["edrpou", "counterparty_name"], as_dict=True)
        if not row:
            return
        if (row.edrpou or "").strip() != (self.own_code() or ""):
            frappe.throw(_("Код контрагента „{0}“ не збігається з кодом організації").format(row.edrpou or ""))
        filters = {"own_counterparty": counterparty}
        if self.name:
            filters["name"] = ("!=", self.name)
        other = frappe.db.get_value(self.doctype, filters, "name")
        if other:
            frappe.throw(_("Контрагент „{0}“ уже пов'язаний з організацією „{1}“").format(
                row.counterparty_name or counterparty, self._title_of(other)))
        before = self.get_doc_before_save()
        if before and before.get("own_counterparty") != counterparty and self._has_inter_org_offset():
            frappe.throw(_("Контрагент організації використано у взаємозаліку"))

    def _has_inter_org_offset(self):
        if not self.name:
            return False
        offsets = frappe.qb.DocType("Debt Offset")
        query = (
            frappe.qb.from_(offsets)
            .select(offsets.name)
            .where(offsets.docstatus == 1)
            .where(offsets.operation_kind == "inter_organization")
            .where((offsets.organization == self.name) | (offsets.second_organization == self.name))
            .limit(1)
        )
        return bool(query.run())

    def after_insert(self):
        from beeone_app.company.data import ensure_main_cash_box

        ensure_main_cash_box(self.name)
        # docs/компанія/облікова-політика.md «Хто пише»: system fill of the first record
        from beeone_app.company.policy import ensure_first_policy

        ensure_first_policy(self.name)

    def on_update(self):
        if self.legal_entity_kind == INDIVIDUAL_ENTREPRENEUR and (self.proprietor_name or "").strip():
            self.ensure_fop_responsibles()

    def ensure_fop_responsibles(self):
        """Create «Керівник» and «Головний бухгалтер» from the proprietor's name when the organization has none."""
        valid_from = self.activity_start_date or nowdate()
        for kind, position in FOP_RESPONSIBLES:
            if frappe.db.exists(
                "Responsible Person", {"organization": self.name, "responsible_kind": kind, "deletion_mark": 0}
            ):
                continue
            frappe.get_doc(
                {
                    "doctype": "Responsible Person",
                    "organization": self.name,
                    "responsible_kind": kind,
                    "valid_from": valid_from,
                    "person_name": self.proprietor_name.strip(),
                    "position_name": position,
                }
            ).insert(ignore_permissions=True)

    def on_trash(self):
        referenced = used_in(self.doctype, self.name)
        if referenced:
            frappe.throw(
                _("Організацію „{0}“ не можна видалити: на неї є посилання ({1})").format(
                    self.title or self.name, ", ".join(referenced)
                )
            )

    def _other_with(self, field, value):
        """Name of another organization (not this one) with the same value of the field."""
        filters = {field: value}
        if self.name:
            filters["name"] = ("!=", self.name)
        return frappe.db.get_value(self.doctype, filters, "name")

    def _title_of(self, name):
        return frappe.db.get_value(self.doctype, name, "title") or name

    def _check_code_unique(self):
        code = (self.code or "").strip()
        if code and self._other_with("code", code):
            frappe.throw(_("Код „{0}“ уже використовується").format(code))

    def _check_unique(self, field, value, message):
        other = self._other_with(field, value)
        if other:
            frappe.throw(_(message).format(value, self._title_of(other)))

    def _check_document_prefix(self):
        prefix = self.document_prefix
        if not prefix:
            return
        if not all(ch == "-" or ch.isalnum() for ch in prefix):
            frappe.throw(_("Префікс містить недопустимі символи: допустимі літери, цифри, дефіс"))
        filters = {"document_prefix": ("is", "set")}
        if self.name:
            filters["name"] = ("!=", self.name)
        for row in frappe.get_all(self.doctype, filters=filters, fields=["name", "document_prefix"]):
            if row.document_prefix.casefold() == prefix.casefold():
                frappe.throw(_("Префікс „{0}“ уже використовується організацією „{1}“").format(
                    prefix, self._title_of(row.name)))

    def _check_main_bank_account(self):
        account = self.get("main_bank_account")
        if not account:
            return
        row = frappe.db.get_value(
            "Bank Account", account, ["owner_type", "owner", "iban", "bank", "title", "is_closed", "closing_date"],
            as_dict=True)
        label = account_label(account, row)
        if not row or row.owner_type != "organization" or row.owner != self.name:
            frappe.throw(_("Банківський рахунок „{0}“ не належить організації „{1}“").format(
                label, self.title or self.name))
        if row.is_closed:
            closed = formatdate(row.closing_date, "dd.mm.yyyy") if row.closing_date else ""
            frappe.throw(_("Рахунок „{0}“ закрито {1}").format(label, closed).strip())

    def _check_main_cash_box(self):
        box = self.get("main_cash_box")
        if not box:
            return
        row = frappe.db.get_value("Cash Box", box, ["organization", "title"], as_dict=True)
        if not row or row.organization != self.name:
            frappe.throw(_("Каса „{0}“ не належить організації „{1}“").format(
                (row and row.title) or box, self.title or self.name))

    def _check_edrpou(self):
        from beeone_app.core.localization import validate_edrpou

        code = (self.edrpou or "").strip()
        if not code:
            frappe.throw(_("Не заповнено поле „Код ЄДРПОУ“"))
        if not _is_valid(validate_edrpou, code):
            frappe.throw(_("Код ЄДРПОУ „{0}“ не пройшов перевірку контрольної цифри").format(code))
        self._check_unique("edrpou", code, "Організація з кодом ЄДРПОУ „{0}“ уже існує: „{1}“")

    def _check_proprietor(self):
        from beeone_app.core.localization import validate_rnokpp

        if not (self.proprietor_name or "").strip():
            frappe.throw(_("Не заповнено поле „ПІБ підприємця“"))
        if self.refused_rnokpp:
            if not (self.passport_series_number or "").strip():
                frappe.throw(_("Не заповнено поле „Серія і номер паспорта“"))
            self.rnokpp = None
            return
        code = (self.rnokpp or "").strip()
        if not code:
            frappe.throw(_("Не заповнено поле „РНОКПП (ІПН фізичної особи)“"))
        if not _is_valid(validate_rnokpp, code):
            frappe.throw(_("РНОКПП „{0}“ не пройшов перевірку").format(code))
        self._check_unique("rnokpp", code, "Організація з РНОКПП „{0}“ уже існує: „{1}“")

    def _check_vat_number(self):
        vat = (self.vat_number or "").strip()
        if not vat:
            return
        if not (vat.isdigit() and len(vat) == VAT_NUMBER_LENGTH):
            frappe.throw(_("ІПН має містити 12 цифр"))
        self._check_unique("vat_number", vat, "Організація з ІПН „{0}“ уже існує: „{1}“")

    def _check_names(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if not (self.full_name or "").strip():
            frappe.throw(_("Не заповнено поле „Повне найменування“"))
        if not (self.legal_address or "").strip():
            frappe.throw(_("Не заповнено поле „Юридична адреса“"))
        filters = {"title": title, "deletion_mark": 0}
        if self.name:
            filters["name"] = ("!=", self.name)
        if not self.get("deletion_mark") and frappe.db.exists(self.doctype, filters):
            frappe.throw(_("Організація з найменуванням „{0}“ уже існує").format(title))

    def _check_email(self):
        email = (self.email or "").strip()
        if email and not validate_email_address(email, throw=False):
            frappe.throw(_("Некоректна адреса електронної пошти „{0}“").format(email))

    def _check_main_kved(self):
        kved = self.main_kved
        if not kved:
            return
        row = frappe.db.get_value("Economic Activity", kved, ["is_group", "code"], as_dict=True)
        if not row:
            frappe.throw(_("Код КВЕД „{0}“ відсутній у класифікаторі").format(kved))
        if row.is_group or not KVED_CLASS.match(row.code or kved):
            frappe.throw(_("Оберіть клас КВЕД формату NN.NN"))

    def _check_activity_start(self):
        start = self.activity_start_date
        if not start:
            if self.legal_entity_kind == INDIVIDUAL_ENTREPRENEUR:
                frappe.throw(_("Вкажіть дату початку діяльності ФОП"))
            return
        start = getdate(start)
        if start > getdate(today()):
            frappe.throw(_("Дата початку діяльності не може бути в майбутньому"))
        if self.is_new():
            return
        first = first_document_date(self.name)
        if first and start > getdate(first):
            frappe.throw(_("Є документи раніше дати початку діяльності"))

    def _changed(self, fieldname):
        before = self.get_doc_before_save()
        return self.is_new() or not before or before.get(fieldname) != self.get(fieldname)

    def _check_images(self):
        for fieldname in IMAGE_FIELDS:
            url = self.get(fieldname)
            if url and self._changed(fieldname) and not _is_valid_image(url):
                file_name = _file_name(url)
                frappe.throw(_("Файл „{0}“ не є зображенням допустимого формату або завеликий").format(file_name))

    def _has_documents(self):
        """Whether other records refer to the organization, besides its own ones made with it (OWN_RECORDS)."""
        return is_used(self.doctype, self.name, ignore=OWN_RECORDS)

    def _check_kind_unchanged(self):
        before = self.get_doc_before_save()
        if self.is_new() or not before:
            return
        if before.legal_entity_kind != self.legal_entity_kind and self._has_documents():
            frappe.throw(_("Вид особи не можна змінити: за організацією є документи"))

    def _check_deletion_mark(self):
        if not self.get("deletion_mark") or not self._changed("deletion_mark"):
            return
        filters = {"deletion_mark": 0}
        if self.name:
            filters["name"] = ("!=", self.name)
        if not frappe.db.exists(self.doctype, filters):
            frappe.throw(_("Не можна позначити на видалення єдину організацію"))

    def _check_plan_limit(self):
        """BeeOne Cloud: a new organization, or one unmarked for deletion, fits into the plan (frappe.beeone.plan_limits)."""
        from frappe.beeone.plan_limits import ORGANIZATIONS, check, limits

        if self.get("deletion_mark") or not limits().get(ORGANIZATIONS):
            return
        if not self.is_new() and not self._changed("deletion_mark"):
            return
        check(ORGANIZATIONS, count_plan_organizations(exclude=self.name))

    @frappe.whitelist()
    def create_own_counterparty(self):
        """Create the counterparty of the organization from its data and link it; returns its name."""
        self.check_permission("write")
        if self.get("own_counterparty"):
            return self.own_counterparty
        sole = self.legal_entity_kind == INDIVIDUAL_ENTREPRENEUR
        code = self.own_code()
        if not code:
            frappe.throw(_("Не заповнено поле „РНОКПП (ІПН фізичної особи)“") if sole
                         else _("Не заповнено поле „Код ЄДРПОУ“"))
        counterparty = frappe.get_doc(
            {
                "doctype": "Counterparty",
                "counterparty_name": self.title,
                "full_name": self.full_name,
                "counterparty_kind": "sole_proprietor" if sole else "legal_entity",
                "edrpou": code,
                "itn": self.vat_number,
            }
        ).insert()
        self.own_counterparty = counterparty.name
        self.save()
        return counterparty.name

    def actual_address_for_print(self):
        return self.actual_address or self.legal_address
