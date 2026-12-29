# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Bank Account (Банківські рахунки) catalog with a dynamic owner (KOM-008)."""

import json
import re

import frappe
from frappe import _
from frappe.utils import getdate
from beeone_app.company.utils import cash_balance, has_cash_movements, is_used, last_cash_movement_date, next_code
from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.core.localization import format_date, format_number

OWNER_DOCTYPES = {"organization": "Organization", "counterparty": "Counterparty"}
OWNER_ABLATIVE = {"organization": "організацією", "counterparty": "контрагентом"}
OWNER_TITLE_FIELDS = {"Organization": "title", "Counterparty": "counterparty_name"}
REQUIRED = (
    ("owner_type", "Тип власника"),
    ("owner", "Власник"),
    ("iban", "Номер рахунку (IBAN)"),
    ("bank", "Банк"),
    ("currency", "Валюта"),
    ("title", "Найменування"),
)
ACCOUNTING_ROLES = {"Бухгалтер-обліковець", "Керівник", "Адміністратор"}
COUNTERPARTY_CREATE_ROLES = ACCOUNTING_ROLES | {"Менеджер з продажу", "Закупівельник"}
# the owner naming the account its main one is not a use in documents: the details of a new main account can be corrected
OWNERS = tuple(OWNER_DOCTYPES.values())
SPACES = re.compile(r"[\s\u00a0\u202f]+")
IBAN_FORMAT = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]+$")


class BankAccount(BeeOneCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    @property
    def bank_mfo(self):
        return (frappe.db.get_value("Bank", self.bank, "mfo") if self.bank else None) or ""

    @bank_mfo.setter
    def bank_mfo(self, value):
        pass

    def onload(self):
        from beeone_app.company.settings import is_enabled
        self.set_onload("is_used", bool(self.name) and is_used(self.doctype, self.name, ignore=OWNERS))
        self.set_onload("is_main", self._is_main())
        self.set_onload("use_multiple_organizations", 1 if is_enabled("use_multiple_organizations") else 0)
        self.set_onload("use_multi_currency", 1 if is_enabled("use_multi_currency") else 0)

    def _is_main(self):
        """True when the account is the main one of its owner (KOM-095)."""
        doctype = OWNER_DOCTYPES.get(self.owner_type)
        if not (self.name and doctype and self.owner):
            return False
        return frappe.db.get_value(doctype, self.owner, "main_bank_account") == self.name

    def before_validate(self):
        from beeone_app.company.doctype.bank_account.bank_account_form import accounting_currency
        from beeone_app.company.settings import is_enabled

        self.set_owner_doctype()
        if self.owner_type == "organization" and not self.owner and not is_enabled("use_multiple_organizations"):
            from beeone_app.company.settings import single_value

            self.owner = single_value("organization")
        if not is_enabled("use_multi_currency"):
            # without an accounting currency in the settings the given currency is kept; the check on save reports an empty one
            self.currency = accounting_currency() or self.currency

    def validate(self):
        """Checks on save (KOM-091), in the order of docs/компанія/банківські-рахунки.md."""
        self._normalize_iban()
        self._check_rights()
        self._check_code()
        self._check_required()
        self._check_owner_type()
        self._check_iban()
        self._check_mfo()
        self._check_unique_iban()
        self._check_bank_active()
        self._check_owner_choice()
        self._check_closing()
        self._check_deletion_mark()
        self._check_locks()
        self._check_currency()
        self._check_limit_and_purpose()
        super().validate()

    def _rights_apply(self):
        return not (
            self.flags.ignore_permissions or frappe.flags.in_install or frappe.flags.in_migrate
            or frappe.flags.in_patch or frappe.session.user == "Administrator"
        )

    def _check_rights(self):
        """Rights by owner type, IBAN and payment limit (KOM-097); the rest follows the DocType permissions."""
        if not self._rights_apply():
            return
        roles = set(frappe.get_roles())
        accountant = bool(roles & ACCOUNTING_ROLES)
        stored = self._stored("iban", "payment_limit")
        if not stored:
            if not creation_allowed(self.owner_type, roles):
                frappe.throw(_("Недостатньо прав для створення рахунку"), frappe.PermissionError)
            return
        if not accountant:
            if stored.iban != self.iban:
                frappe.throw(_("Недостатньо прав для зміни номера рахунку (IBAN)"), frappe.PermissionError)
            if (stored.payment_limit or 0) != (self.payment_limit or 0) and self.owner_type != "counterparty":
                frappe.throw(_("Недостатньо прав для зміни ліміту платежу"), frappe.PermissionError)

    def iban_history(self):
        """IBAN changes from the change log, newest first: [{date, user, old, new}]."""
        rows = frappe.get_all(
            "Version",
            filters={"ref_doctype": self.doctype, "docname": self.name},
            fields=["owner", "creation", "data"],
            order_by="creation desc, name desc",
        )
        history = []
        for row in rows:
            for change in (frappe.parse_json(row.data) or {}).get("changed") or []:
                if change and change[0] == "iban":
                    history.append({"date": getdate(row.creation), "user": row.owner, "old": change[1], "new": change[2]})
        return history

    def _check_locks(self):
        """Owner type, owner, currency, IBAN and bank of a used account (documents or register movements) are fixed (KOM-093)."""
        stored = self._stored("owner_type", "owner", "currency", "iban", "bank")
        if not stored or not (is_used(self.doctype, self.name, ignore=OWNERS) or has_cash_movements("bank", self.name)):
            return
        if stored.owner_type != self.owner_type or stored.owner != self.owner:
            frappe.throw(_("Власника рахунку не можна змінити: рахунок використано в документах"))
        if stored.currency != self.currency:
            frappe.throw(_("Валюту рахунку не можна змінити: рахунок використано в документах"))
        if stored.iban != self.iban or stored.bank != self.bank:
            frappe.throw(_("Реквізити рахунку не можна змінити: рахунок використано в документах"))

    def _check_currency(self):
        from beeone_app.company.settings import get_setting, is_enabled

        if is_enabled("use_multi_currency"):
            return
        accounting = get_setting("accounting_currency")
        if accounting and self.currency != accounting:
            frappe.throw(_("Облік у валютах вимкнено: валюта рахунку має бути {0}").format(accounting))

    def _check_limit_and_purpose(self):
        if self.owner_type == "counterparty":
            self.payment_purpose_default = None
            self.payment_limit = 0
            return
        if (self.payment_limit or 0) < 0:
            frappe.throw(_("Ліміт платежу не може бути від'ємним"))
        if len(self.payment_purpose_default or "") > 250:
            frappe.throw(_("Призначення за замовчуванням не може бути довшим за 250 символів"))

    def _check_closing(self):
        """Closing (KOM-092): the date is filled, no balance, the date is not before the last movement."""
        if not int(self.is_closed or 0):
            return
        if not self.closing_date:
            frappe.throw(_("Не заповнено поле „{0}“").format(_("Дата закриття")), frappe.MandatoryError)
        balance = cash_balance("bank", self.name)
        if balance["amount_currency"] or balance["amount"]:
            frappe.throw(
                _("На рахунку „{0}“ є залишок {1} {2}").format(
                    self.title, format_number(balance["amount_currency"]), self.currency
                )
            )
        last = last_cash_movement_date("bank", self.name)
        if last and getdate(self.closing_date) < getdate(last):
            frappe.throw(_("Є рухи по рахунку після {0}").format(format_date(last)))

    def _check_deletion_mark(self):
        """Marking for deletion (KOM-094): no balance first, then not the main account of its owner. Unmarking is free."""
        if not int(self.deletion_mark or 0):
            return
        stored = self._stored("deletion_mark")
        if stored and int(stored.deletion_mark or 0):
            return
        if not self.is_new():
            balance = cash_balance("bank", self.name)
            if balance["amount_currency"] or balance["amount"]:
                frappe.throw(
                    _("На рахунку „{0}“ є залишок {1} {2}").format(
                        self.title, format_number(balance["amount_currency"]), self.currency
                    )
                )
        from beeone_app.company.doctype.bank_account.bank_account_form import main_owner_doctypes

        if main_owner_doctypes(self):
            frappe.throw(_("Рахунок „{0}“ вказано основним у „{1}“").format(self.title, self._owner_title()))

    def on_trash(self):
        if is_used(self.doctype, self.name) or has_cash_movements("bank", self.name):
            frappe.throw(_("Рахунок „{0}“ не можна видалити: на нього є посилання").format(self.title or self.name))

    def on_update(self):
        """A closed account stops being the main account of its owner, also without the form."""
        if not int(self.is_closed or 0):
            return
        from beeone_app.company.doctype.bank_account.bank_account_form import main_owner_doctypes

        found = main_owner_doctypes(self)
        if found:
            frappe.db.set_value(found[0], found[1], "main_bank_account", None, update_modified=False)

    def _normalize_iban(self):
        if self.iban:
            self.iban = SPACES.sub("", self.iban).upper()
        if not (self.title or "").strip() and self.iban and self.bank:
            from beeone_app.company.doctype.bank_account.bank_account_form import auto_title

            self.title = auto_title(self.iban, self.bank)

    def _check_code(self):
        code = (self.code or "").strip()
        if not code:
            return
        taken = frappe.db.exists(self.doctype, {"code": code, "name": ["!=", self.name]})
        if not taken and self.is_new():
            taken = frappe.db.exists(self.doctype, self.name)
        if taken:
            frappe.throw(_("Код „{0}“ уже використовується").format(code), frappe.DuplicateEntryError)

    def _check_required(self):
        for fieldname, label in REQUIRED:
            value = self.get(fieldname)
            if value is None or (isinstance(value, str) and not value.strip()):
                frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)

    def _check_owner_type(self):
        if not frappe.db.exists(self.owner_doctype, self.owner):
            frappe.throw(_("Власник рахунку має бути {0}").format(_(OWNER_ABLATIVE[self.owner_type])))

    def _check_iban(self):
        iban = self.iban
        if iban.startswith("UA") and len(iban) != 29:
            frappe.throw(_("IBAN України має містити 29 символів"))
        if not IBAN_FORMAT.match(iban) or int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 != 1:
            frappe.throw(_("IBAN „{0}“ не пройшов перевірку контрольних цифр").format(iban))

    def _check_mfo(self):
        if not self.iban.startswith("UA"):
            return
        bank = frappe.db.get_value("Bank", self.bank, ["title", "mfo"], as_dict=True)
        if bank and bank.mfo != self.iban[4:10]:
            frappe.throw(
                _("Код банку в IBAN (МФО {0}) не збігається з МФО банку „{1}“ ({2})").format(
                    self.iban[4:10], bank.title, bank.mfo
                )
            )

    def _owner_title(self):
        field = OWNER_TITLE_FIELDS.get(self.owner_doctype)
        return (field and frappe.db.get_value(self.owner_doctype, self.owner, field)) or self.owner

    def _check_unique_iban(self):
        filters = {"iban": self.iban, "owner_doctype": self.owner_doctype, "owner": self.owner}
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists(self.doctype, filters):
            frappe.throw(_("Рахунок „{0}“ уже існує у власника „{1}“").format(self.iban, self._owner_title()))

    def _stored(self, *fields):
        if self.is_new() or not frappe.db.exists(self.doctype, self.name):
            return None
        return frappe.db.get_value(self.doctype, self.name, list(fields), as_dict=True)

    def _check_bank_active(self):
        stored = self._stored("bank")
        if stored and stored.bank == self.bank:
            return
        bank = frappe.db.get_value("Bank", self.bank, ["title", "is_active"], as_dict=True)
        if bank and not int(bank.is_active or 0):
            frappe.throw(_("Банк „{0}“ не діє").format(bank.title))

    def _check_owner_choice(self):
        """The owner field is a Dynamic Link, so the universal Link checks do not see it."""
        stored = self._stored("owner_doctype", "owner")
        if stored and (stored.owner_doctype, stored.owner) == (self.owner_doctype, self.owner):
            return
        meta = frappe.get_meta(self.owner_doctype)
        fields = ["deletion_mark"] + (["is_group"] if meta.has_field("is_group") else [])
        values = frappe.db.get_value(self.owner_doctype, self.owner, fields, as_dict=True)
        if values.get("deletion_mark"):
            frappe.throw(_("Елемент „{0}“ позначено на видалення").format(self._owner_title()))
        if self.owner_type == "counterparty" and values.get("is_group"):
            frappe.throw(_("Не можна вибрати групу „{0}“").format(self._owner_title()))

    def _validate_links(self):
        # on insert Frappe checks links before before_validate, and the Dynamic Link needs owner_doctype
        self.set_owner_doctype()
        super()._validate_links()

    def set_user_and_timestamp(self):
        # the business field `owner` shares its name with Frappe's creator column, which core overwrites on insert
        owner = self.owner
        super().set_user_and_timestamp()
        self.owner = owner

    def set(self, key, value, *args, **kwargs):
        # frappe.copy_doc clears Frappe's creator column `owner`; here it is the business owner, which docs
        # require to be copied from the original, so the clearing of a filled owner on a new copy is ignored
        if key == "owner" and value is None and self.get("__islocal") and self.get("owner") and self.get("owner_type"):
            return
        super().set(key, value, *args, **kwargs)

    def set_owner_doctype(self):
        self.owner_doctype = OWNER_DOCTYPES.get(self.owner_type)

    def validate_higher_perm_levels(self):
        """A change of deletion_mark by a user without permlevel 1 write access is a permission error."""
        if (
            not self.flags.ignore_permissions
            and not frappe.flags.in_install
            and frappe.session.user != "Administrator"
            and 1 not in self.get_permlevel_access("write")
        ):
            current = int(self.get("deletion_mark") or 0)
            stored = 0 if self.is_new() else int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0)
            if current != stored:
                frappe.throw(_("Not permitted to change Deletion Mark"), frappe.PermissionError)
        super().validate_higher_perm_levels()


def creation_allowed(owner_type, roles):
    """Organization accounts are created by accounting roles only; counterparty accounts also by sales and purchasing."""
    if owner_type == "organization":
        return bool(set(roles) & ACCOUNTING_ROLES)
    if owner_type == "counterparty":
        return bool(set(roles) & COUNTERPARTY_CREATE_ROLES)
    return bool(set(roles) & COUNTERPARTY_CREATE_ROLES)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Creation of an account depends on the owner type (KOM-097); everything else follows the role permissions."""
    if ptype == "create" and doc.get("owner_type"):
        user = user or frappe.session.user
        if user != "Administrator" and not creation_allowed(doc.owner_type, frappe.get_roles(user)):
            return False
    return True


def check_account_open(bank_account, date):
    """For money documents: a closed account takes no documents dated after its closing date."""
    if not bank_account or not date:
        return
    values = frappe.db.get_value("Bank Account", bank_account, ["is_closed", "closing_date", "title"], as_dict=True)
    if values and int(values.is_closed or 0) and values.closing_date and getdate(date) > getdate(values.closing_date):
        frappe.throw(_("Рахунок „{0}“ закрито {1}").format(values.title, format_date(values.closing_date)))


def is_open_account_filter():
    """Filter of the choice forms of new documents: closed accounts are not offered."""
    return {"is_closed": 0}


@frappe.whitelist()
def make_main(name):
    """Command «Зробити основним»: write the account as the main one of its owner (KOM-095)."""
    values = frappe.db.get_value(
        "Bank Account", name, ["owner_type", "owner", "title", "is_closed", "closing_date", "deletion_mark"], as_dict=True
    )
    if not values:
        raise frappe.DoesNotExistError(_("Рахунок „{0}“ не знайдено").format(name))
    if int(values.deletion_mark or 0):
        frappe.throw(_("Елемент „{0}“ позначено на видалення").format(values.title))
    if int(values.is_closed or 0):
        frappe.throw(_("Рахунок „{0}“ закрито {1}").format(
            values.title, format_date(values.closing_date) if values.closing_date else ""
        ).rstrip())
    owner_doctype = OWNER_DOCTYPES.get(values.owner_type)
    if not owner_doctype or not values.owner:
        frappe.throw(_("Власник рахунку не вказано"))
    if not frappe.has_permission(owner_doctype, "write", values.owner):
        frappe.throw(_("Недостатньо прав для запису „{0}“").format(values.owner), frappe.PermissionError)
    owner = frappe.get_doc(owner_doctype, values.owner)
    previous = owner.get("main_bank_account") or None
    if previous != name:
        owner.main_bank_account = name
        owner.save()
    return {"owner": values.owner, "owner_doctype": owner_doctype, "previous": previous}


LINK_LIMIT = 20


@frappe.whitelist()
def get_quick_filters() -> list[dict]:
    """Quick filters of the list: «Організації» / «Контрагенти» by owner type."""
    return [
        {"label": _("Організації"), "filters": {"owner_type": "organization"}},
        {"label": _("Контрагенти"), "filters": {"owner_type": "counterparty"}},
    ]


@frappe.whitelist()
def get_owner_titles(names) -> dict:
    """List column «Власник»: title of the organization or counterparty_name of the counterparty."""
    if isinstance(names, str):
        names = json.loads(names or "[]")
    rows = frappe.get_list(
        "Bank Account", filters={"name": ["in", names or []]}, fields=["name", "owner_doctype", "owner"], limit_page_length=0
    )
    titles = {}
    for r in rows:
        field = OWNER_TITLE_FIELDS.get(r.owner_doctype)
        title = frappe.db.get_value(r.owner_doctype, r.owner, field) if field and r.owner else None
        titles[r.name] = title or r.owner
    return titles


@frappe.whitelist()
def get_report_filters(name) -> dict:
    """Filters of the command «Залишки і обороти»; empty for a counterparty account."""
    values = frappe.db.get_value("Bank Account", name, ["owner_type", "owner"], as_dict=True)
    if not values or values.owner_type != "organization":
        return {}
    return {"cash_kind": "bank", "cash_account": name, "organization": values.owner}


@frappe.whitelist()
def search_link(doctype, txt, searchfield, start, page_len, filters, **kwargs):
    """Picker query: owner (owner_doctype + owner) and currency of the document; closed and marked ones hidden
    unless include_closed; search by iban, title and bank name. Description: «{банк}, {валюта}»."""
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = filters or {}
    conditions = {"deletion_mark": 0}
    if not filters.get("include_closed"):
        conditions["is_closed"] = 0
    if filters.get("owner_doctype"):
        conditions["owner_doctype"] = filters["owner_doctype"]
    if filters.get("owner"):
        conditions["owner"] = filters["owner"]
    if filters.get("currency"):
        conditions["currency"] = filters["currency"]
    txt = (txt or "").strip()
    or_filters = None
    if txt:
        banks = frappe.get_all("Bank", filters={"title": ["like", f"%{txt}%"]}, pluck="name")
        or_filters = [
            ["Bank Account", "iban", "like", f"%{txt}%"],
            ["Bank Account", "title", "like", f"%{txt}%"],
            ["Bank Account", "name", "like", f"%{txt}%"],  # the validation of a picked link asks with the name of the record
        ]
        if banks:
            or_filters.append(["Bank Account", "bank", "in", banks])
    rows = frappe.get_list(
        "Bank Account",
        filters=conditions,
        or_filters=or_filters,
        fields=["name", "iban", "bank", "currency"],
        order_by="owner asc, iban asc",
        limit_start=int(start or 0),
        limit_page_length=int(page_len or LINK_LIMIT),
    )
    bank_titles = {}
    result = []
    for r in rows:
        if r.bank not in bank_titles:
            bank_titles[r.bank] = frappe.db.get_value("Bank", r.bank, "title") or r.bank
        result.append((r.name, r.iban, f"{bank_titles[r.bank]}, {r.currency}"))
    return result
