# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Accounting Policy: system fill of the first record of an organization (KOM-130)."""

import frappe
from frappe.utils import getdate, nowdate


RESOURCES = (
    "tax_system",
    "single_tax_rate",
    "vat_payer",
    "cost_method",
    "cost_by_warehouse",
    "stop_on_batch_shortage",
    "ledger_cost_on_posting",
    "cash_basis_income_expense",
    "vat_return_periodicity",
    "ssc_self_payer",
    "ssc_base_kind",
    "create_bad_debt_reserve",
    "night_pay_percent",
)


def initial_values(organization):
    """The KOM-130 initial resource values of the first record of an organization."""
    sole_proprietor = (
        bool(organization)
        and frappe.db.get_value("Organization", organization, "legal_entity_kind") == "individual_entrepreneur"
    )
    return {
        "tax_system": "general",
        "vat_payer": 0,
        "cost_method": "average_month",
        "cost_by_warehouse": 0,
        "stop_on_batch_shortage": 0,
        "ledger_cost_on_posting": 0,
        "cash_basis_income_expense": 0,
        "ssc_self_payer": 1 if sole_proprietor else 0,
        "ssc_base_kind": "minimum" if sole_proprietor else "",
        "create_bad_debt_reserve": 0,
        "night_pay_percent": 20,
    }


def last_values(organization, on=None):
    """Resource values of the latest record of the organization on the date (slice last); None if it has none."""
    if not organization:
        return None
    rows = frappe.get_all(
        "Accounting Policy",
        filters={"organization": organization, "valid_from": ["<=", getdate(on or nowdate())]},
        fields=list(RESOURCES),
        order_by="valid_from desc",
        limit=1,
    )
    return rows[0] if rows else None


def values_for_new_record(organization, on=None):
    """Resources for a new record: copy of the last record of the organization, else the initial values."""
    values = last_values(organization, on)
    return dict(values) if values else initial_values(organization)


def ensure_first_policy(organization):
    """Create the first Accounting Policy record of the organization if it has none; return its name or None.

    Runs as the system (no role check). Idempotent.
    """
    if frappe.db.exists("Accounting Policy", {"organization": organization}):
        return None

    policy = frappe.get_doc(
        {
            "doctype": "Accounting Policy",
            "organization": organization,
            # the first record covers the whole history: a record the user (or the transfer from 1С) adds for any
            # date overrides it; from the current month it hid every earlier record (2026-11: «not a VAT payer»)
            "valid_from": MIN_VALID_FROM,
            **initial_values(organization),
        }
    )
    # the system fill: the past date of the first record is not a change of a past period by the user
    policy.flags.system_fill = True
    policy.insert(ignore_permissions=True)
    return policy.name


def fill_missing_policies():
    """Give every organization without any Accounting Policy its first record (after_migrate)."""
    if not frappe.db.table_exists("Accounting Policy") or not frappe.db.table_exists("Organization"):
        return
    for organization in frappe.get_all("Organization", pluck="name"):
        ensure_first_policy(organization)


# --- KOM-132: checks of the organization and "Діє з" -------------------------------------------------

MIN_VALID_FROM = getdate("2000-01-01")
DOCTYPE = "Accounting Policy"
ADMIN_ROLE = "Адміністратор"
DATE_FIELDS = ("posting_date", "transaction_date")


def date_text(value):
    return getdate(value).strftime("%d.%m.%Y")


def first_of_month(value):
    return getdate(value).replace(day=1)


def check_organization(doc):
    from frappe import _

    if not doc.organization:
        frappe.throw(_("Не заповнено поле „Організація“"), frappe.MandatoryError)
    if frappe.session.user != "Administrator" and not doc.flags.ignore_permissions:
        if not frappe.has_permission("Organization", "read", doc.organization):
            frappe.throw(_("Недостатньо прав для організації „{0}“").format(doc.organization), frappe.PermissionError)


def check_valid_from(doc):
    """Snap to the first of the month, then bounds, uniqueness, closed period and the past-period right."""
    from frappe import _

    if not doc.valid_from:
        frappe.throw(_("Не заповнено поле „Діє з“"), frappe.MandatoryError)
    snapped = first_of_month(doc.valid_from)
    if snapped != getdate(doc.valid_from):
        frappe.msgprint(_("Облікова політика діє з початку місяця: дату змінено на {0}").format(date_text(snapped)))
    doc.valid_from = snapped
    if doc.valid_from < MIN_VALID_FROM:
        frappe.throw(_("Дата облікової політики не може бути раніше 01.01.2000"))

    duplicate = frappe.db.exists(
        DOCTYPE, {"organization": doc.organization, "valid_from": doc.valid_from, "name": ["!=", doc.name or ""]}
    )
    if duplicate:
        frappe.throw(
            _("Для організації „{0}“ на {1} облікову політику вже задано").format(doc.organization, date_text(doc.valid_from)),
            frappe.UniqueValidationError,
        )

    lock = lock_date(doc.organization, doc.valid_from)
    if lock:
        frappe.throw(_("Не можна змінювати облікову політику у закритому періоді (до {0})").format(date_text(lock)))

    if doc.valid_from < first_of_month(nowdate()) and not _is_administrator() and not doc.flags.system_fill:
        frappe.throw(_("Змінювати облікову політику за минулі періоди може лише адміністратор"))


def _is_administrator():
    return frappe.session.user == "Administrator" or ADMIN_ROLE in frappe.get_roles()


class _LockSubject:
    """Stand-in for the platform period lock: the record is dated by valid_from."""

    doctype = DOCTYPE

    def __init__(self, organization, day):
        self.organization = organization
        self.day = getdate(day)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def get_movement_moment(self):
        return self.day, None


def lock_date(organization, day):
    """The lock date that closes the day for the current user (platform check_period_lock rules); None if open."""
    from frappe.beeone.registers.posting import period_locked

    subject = _LockSubject(organization, day)
    if not period_locked(subject):
        return None
    day = subject.day
    dates = []
    for filters in ({"organization": organization}, [["organization", "is", "not set"]]):
        rows = frappe.get_all("Period Lock", filters=filters, pluck="lock_date")
        dates = [getdate(value) for value in rows if value and day <= getdate(value)]
        if rows:
            break
    for hook_method in frappe.get_hooks("beeone_lock_date") or []:
        value = frappe.call(hook_method, doc=subject)
        if value and day <= getdate(value):
            dates.append(getdate(value))
    return max(dates) if dates else day


def _posted_sources():
    """(doctype, date field) of submittable documents that carry an organization and a posting date."""
    sources = []
    for doctype in frappe.get_all("DocType", filters={"is_submittable": 1, "istable": 0}, pluck="name"):
        meta = frappe.get_meta(doctype)
        if not meta.has_field("organization"):
            continue
        field = next((name for name in DATE_FIELDS if meta.has_field(name)), None)
        if field:
            sources.append((doctype, field))
    return sources


def has_dependent_documents(organization, valid_from):
    """True when a posted document of the organization is dated on or after valid_from."""
    for doctype, field in _posted_sources():
        if frappe.db.exists(
            doctype, {"organization": organization, "docstatus": 1, field: [">=", getdate(valid_from)]}
        ):
            return True
    return False


def check_last_record_free(doc):
    """The last record of an organization cannot be changed or deleted while posted documents depend on it."""
    from frappe import _

    if doc.is_new() or not doc.name:
        return
    stored = frappe.db.get_value(DOCTYPE, doc.name, ["organization", "valid_from"], as_dict=True)
    if not stored:
        return
    later = frappe.db.exists(
        DOCTYPE,
        {"organization": stored.organization, "valid_from": [">", stored.valid_from], "name": ["!=", doc.name]},
    )
    if later:
        return
    if has_dependent_documents(stored.organization, stored.valid_from):
        frappe.throw(
            _("Не можна змінити або видалити останній запис облікової політики: є проведені документи, що від нього залежать")
        )


# --- KOM-133: tax system behaviour -------------------------------------------------------------------

DEFAULT_EP3_RATES = {"ep3_rate_no_vat": 5, "ep3_rate_vat": 3}
DEFAULT_VAT_REGISTRATION_LIMIT = 1000000
VAT_LOCKED_SYSTEMS = ("simplified_1", "simplified_2")
RATE_SYSTEM = "simplified_3"
GENERAL_SYSTEM = "general"


def default_single_tax_rate(organization, vat_payer, on=None):
    """Group 3 rate from the Tax Parameter register (5 or 3 percent if the register is empty)."""
    from beeone_app.company.tax_parameters import tax_parameter

    parameter = "ep3_rate_vat" if vat_payer else "ep3_rate_no_vat"
    value = tax_parameter(parameter, organization, on or nowdate())
    return DEFAULT_EP3_RATES[parameter] if value is None else value


def annual_income(organization, on=None):
    """The volume of the taxable operations (PKU art. 181.1) of the last 12 calendar months before the month of `on`
    (today by default), in UAH without VAT (T-3040): the posted sales documents' rows with a taxable VAT rate (the
    standard and the zero rates); the exempt (art. 197) and the outside-scope (art. 196) rows are not taxable operations."""
    from frappe.utils import add_days, add_months, get_first_day

    from beeone_app.vat.pro_rata import supplies

    if not organization:
        return 0
    end = get_first_day(getdate(on or nowdate()))
    return supplies(organization, add_months(end, -12), add_days(end, -1), kinds=("taxable",))["taxable"]


def vat_registration_limit(organization, on=None):
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter("vat_registration_limit", organization, on or nowdate())
    return DEFAULT_VAT_REGISTRATION_LIMIT if value is None else value


def vat_registration_warning(organization, vat_payer, on=None, tax_system=None):
    """Warning text for a non-payer of VAT on the general system whose taxable operations of the last 12 months exceed the
    limit (PKU art. 181.1: registration is mandatory; the single tax payers of groups 1-3 are exempt from it); None otherwise."""
    if vat_payer or not organization or tax_system != GENERAL_SYSTEM:
        return None
    limit = vat_registration_limit(organization, on)
    if (annual_income(organization, on) or 0) <= limit:
        return None
    return frappe._("Дохід перевищує {0} грн: потрібна реєстрація платником ПДВ").format(
        f"{int(limit):,}".replace(",", " ")
    )


# --- KOM-134: server checks of the tax system, the single tax rate and the VAT payer -------------------

LEGAL_ENTITY = "legal_entity"
SOLE_PROPRIETOR = "individual_entrepreneur"
TAX_SYSTEMS = ("general", "simplified_1", "simplified_2", "simplified_3", "simplified_4")
LEGAL_ENTITY_BLOCKED_SYSTEMS = ("simplified_1", "simplified_2")


def is_valid_combination(entity_kind, tax_system, vat_payer):
    """Whether the (kind of person x tax system x VAT payer) combination is allowed (PKU art. 291, T-918)."""
    if tax_system not in TAX_SYSTEMS:
        return False
    if tax_system in VAT_LOCKED_SYSTEMS and vat_payer:
        return False
    if entity_kind == LEGAL_ENTITY and tax_system in LEGAL_ENTITY_BLOCKED_SYSTEMS:
        return False
    return True


def allowed_tax_systems(entity_kind):
    """Tax systems offered for the kind of person of the organization."""
    return [system for system in TAX_SYSTEMS if is_valid_combination(entity_kind, system, False)]


def check_tax_system(doc):
    from frappe import _

    system = doc.tax_system
    if not system:
        frappe.throw(_("Не заповнено поле „Система оподаткування“"), frappe.MandatoryError)
    if system in VAT_LOCKED_SYSTEMS and doc.vat_payer:
        frappe.throw(_("Платники єдиного податку 1 і 2 груп не можуть бути платниками ПДВ"))
    kind = frappe.db.get_value("Organization", doc.organization, "legal_entity_kind") if doc.organization else None
    if not is_valid_combination(kind, system, doc.vat_payer):
        frappe.throw(_("Система оподаткування „{0}“ недоступна для юридичної особи").format(_(system)))


def check_single_tax_rate(doc):
    from frappe import _

    if doc.tax_system != RATE_SYSTEM:
        doc.single_tax_rate = None
        return
    rate = doc.single_tax_rate
    if rate is None or rate == "":
        frappe.throw(_("Не заповнено поле „Ставка єдиного податку, %“"), frappe.MandatoryError)
    if not 0 < float(rate) <= 100:
        frappe.throw(_("Ставка має бути в межах від 0 до 100"))


def check_vat_payer(doc):
    from frappe import _

    if not doc.vat_payer:
        check_payer_status_not_removed(doc)
        return
    if not frappe.db.get_value("Organization", doc.organization, "vat_number"):
        frappe.throw(_("Для платника ПДВ в організації „{0}“ має бути заповнено ІПН").format(doc.organization))


def _previous_vat_payer(doc):
    """vat_payer of the record before this one: the stored value of the saved record, else the latest earlier record."""
    if not doc.is_new() and doc.name:
        stored = frappe.db.get_value(DOCTYPE, doc.name, "vat_payer")
        if stored is not None:
            return stored
    rows = frappe.get_all(
        DOCTYPE,
        filters={"organization": doc.organization, "valid_from": ["<", doc.valid_from], "name": ["!=", doc.name or ""]},
        fields=["vat_payer"],
        order_by="valid_from desc",
        limit=1,
    )
    return rows[0].vat_payer if rows else 0


def check_payer_status_not_removed(doc):
    """The VAT payer status is not removed while draft tax invoices exist on or after valid_from (PKU art. 183)."""
    from frappe import _

    if not _previous_vat_payer(doc):
        return
    if frappe.db.exists(
        "Tax Invoice", {"organization": doc.organization, "docstatus": 0, "posting_date": [">=", getdate(doc.valid_from)]}
    ):
        frappe.throw(_("Скасувати статус платника ПДВ не можна: є непроведені податкові накладні"))


def check_tax_resources(doc):
    check_tax_system(doc)
    check_single_tax_rate(doc)
    check_vat_payer(doc)


# --- KOM-136: cost method ----------------------------------------------------------------------------

SUPPORTED_COST_METHODS = ("average_month", "fifo")
DEFAULT_COST_METHOD = "average_month"


def first_closed_month(organization, valid_from):
    """The earliest posted Month Closing month of the organization on or after the month of valid_from; None if none."""
    if not organization or not valid_from:
        return None
    rows = frappe.get_all(
        "Month Closing",
        filters={
            "organization": organization,
            "docstatus": 1,
            "deletion_mark": 0,
            "period_month": [">=", first_of_month(valid_from)],
        },
        pluck="period_month",
        order_by="period_month asc",
        limit=1,
    )
    return getdate(rows[0]) if rows else None


def cost_method_on_date(organization, date):
    """Cost method of the organization on the date (slice last, KOM-138); average_month without a policy."""
    values = last_values(organization, date)
    return (values.get("cost_method") if values else None) or DEFAULT_COST_METHOD


def _previous_cost_method(doc):
    if not doc.is_new() and doc.name:
        stored = frappe.db.get_value(DOCTYPE, doc.name, "cost_method")
        if stored:
            return stored
    rows = frappe.get_all(
        DOCTYPE,
        filters={"organization": doc.organization, "valid_from": ["<", doc.valid_from], "name": ["!=", doc.name or ""]},
        fields=["cost_method"],
        order_by="valid_from desc",
        limit=1,
    )
    return rows[0].cost_method if rows else DEFAULT_COST_METHOD


def check_cost_method(doc):
    from frappe import _

    method = doc.cost_method
    if not method:
        frappe.throw(_("Не заповнено поле „Метод собівартості“"), frappe.MandatoryError)
    if method not in SUPPORTED_COST_METHODS:
        frappe.throw(_("Метод собівартості „{0}“ не підтримується").format(_(method)))
    if method == _previous_cost_method(doc):
        return
    closed = first_closed_month(doc.organization, doc.valid_from)
    if closed:
        frappe.throw(_("Метод собівартості не можна змінити: місяць {0} закрито").format(closed.strftime("%m.%Y")))


# --- KOM-138: policy on a date (slice last), history and controls ------------------------------------

SLICE_FIELDS = ("name", "organization", "valid_from", *RESOURCES)
CACHE_ATTR = "accounting_policy_slice_cache"


def clear_cache():
    """Drop the per-session slice cache (called on write and delete of Accounting Policy)."""
    if hasattr(frappe.local, CACHE_ATTR):
        delattr(frappe.local, CACHE_ATTR)


def policy_on_date(organization, date):
    """Resources of the organization's record with the greatest valid_from <= date (slice last); None if none.

    System read: ignores the RLS of the user. An organization with no records at all gets its first one (KOM-130).
    The result is cached for the session until Accounting Policy is written or deleted.
    """
    if not organization:
        return None
    day = getdate(date or nowdate())
    cache = getattr(frappe.local, CACHE_ATTR, None)
    if cache is None:
        cache = {}
        setattr(frappe.local, CACHE_ATTR, cache)
    key = (organization, day)
    if key in cache:
        return cache[key]

    if not frappe.db.exists(DOCTYPE, {"organization": organization}):
        ensure_first_policy(organization)
        clear_cache()
        cache = {}
        setattr(frappe.local, CACHE_ATTR, cache)

    rows = frappe.get_all(
        DOCTYPE,
        filters={"organization": organization, "valid_from": ["<=", day]},
        fields=list(SLICE_FIELDS),
        order_by="valid_from desc",
        limit=1,
        ignore_permissions=True,
    )
    cache[key] = rows[0] if rows else None
    return cache[key]


def history(organization):
    """All records of the organization, latest valid_from first (list on the organization card; RLS applies)."""
    return frappe.get_list(
        DOCTYPE,
        filters={"organization": organization},
        fields=list(SLICE_FIELDS),
        order_by="valid_from desc",
    )


def default_policy(organization, date):
    return frappe._dict(
        organization=organization,
        valid_from=None,
        vat_payer=0,
        cost_method=DEFAULT_COST_METHOD,
        tax_system="general",
    )


def policy_or_default(organization, date):
    """Policy on the date for creating or changing a document; without one, the default and a warning."""
    found = policy_on_date(organization, date)
    if found:
        return found
    frappe.msgprint(
        frappe._("Для організації „{0}“ не задано облікову політику на {1}").format(organization, date_text(date)),
        indicator="orange",
    )
    return default_policy(organization, date)


def check_policy_for_posting(organization, date):
    """Reject posting of a document when the organization has no policy on the document date."""
    if not policy_on_date(organization, date):
        frappe.throw(
            frappe._("Не задано облікову політику організації „{0}“ на {1}").format(organization, date_text(date))
        )


# --- KOM-135: effects of the VAT payer flag ------------------------------------------------------------

VAT_TAXED = "Оподатковується ПДВ"
VAT_NOT_TAXED = "Не оподатковується ПДВ"


def is_vat_payer(organization, date):
    """Whether the organization's policy on the date has vat_payer set."""
    found = policy_on_date(organization, date)
    return bool(found and found.get("vat_payer"))


def default_vat_taxation(organization, date):
    """Default vat_taxation of a document by the policy on its date; written documents are not changed."""
    found = policy_or_default(organization, date)
    return VAT_TAXED if found.get("vat_payer") else VAT_NOT_TAXED


def vat_payers_on_date(date):
    """Organizations whose policy on the date (slice last) has vat_payer = 1, ordered by name."""
    day = getdate(date or nowdate())
    rows = frappe.get_all(
        DOCTYPE,
        filters={"valid_from": ["<=", day]},
        fields=["organization", "valid_from", "vat_payer"],
        order_by="organization asc, valid_from desc",
        ignore_permissions=True,
    )
    latest = {}
    for row in rows:
        latest.setdefault(row.organization, row)
    return [name for name, row in latest.items() if row.vat_payer]


# --- KOM-137: cash method, VAT return periodicity, SSC for oneself, bad debt reserve, comment ------------


def _entity_kind(doc):
    return frappe.db.get_value("Organization", doc.organization, "legal_entity_kind") if doc.organization else None


def check_cash_basis(doc):
    """The cash method needs the use_cash_basis_reporting option and is not available to a legal entity."""
    from frappe import _

    from beeone_app.company.settings import is_enabled

    if not doc.cash_basis_income_expense:
        return
    if _entity_kind(doc) == LEGAL_ENTITY:
        frappe.throw(_("Касовий метод доступний лише для ФОП"))
    if not is_enabled("use_cash_basis_reporting"):
        frappe.throw(_("Касовий метод потребує увімкненої опції «Доходи і витрати касовим методом»"))


def check_vat_return_periodicity(doc):
    from frappe import _

    if not doc.vat_payer:
        doc.vat_return_periodicity = None
        return
    if not doc.vat_return_periodicity:
        frappe.throw(_("Вкажіть періодичність декларації з ПДВ"), frappe.MandatoryError)
    if doc.vat_return_periodicity == "quarter" and doc.tax_system != RATE_SYSTEM:
        frappe.throw(_("Квартальна декларація з ПДВ доступна лише платникам єдиного податку"))


def check_ssc(doc):
    from frappe import _

    if not doc.ssc_self_payer:
        doc.ssc_base_kind = None
        if _entity_kind(doc) == SOLE_PROPRIETOR and not (doc.comment or "").strip():
            frappe.throw(_("Вимкнення ЄСВ за себе потребує коментаря з підставою пільги"))
        return
    if _entity_kind(doc) == LEGAL_ENTITY:
        frappe.throw(_("ЄСВ за себе нараховується лише для ФОП"))
    if not doc.ssc_base_kind:
        frappe.throw(_("Вкажіть базу ЄСВ за себе"), frappe.MandatoryError)


def check_bad_debt_reserve(doc):
    from frappe import _

    from beeone_app.ledger.policy import ledger_enabled_on

    if not doc.create_bad_debt_reserve:
        return
    if _entity_kind(doc) == SOLE_PROPRIETOR or not ledger_enabled_on(doc.organization, doc.valid_from):
        frappe.throw(_("Резерв сумнівних боргів потребує регламентованого бухобліку"))


def check_other_resources(doc):
    check_cash_basis(doc)
    check_vat_return_periodicity(doc)
    check_ssc(doc)
    check_bad_debt_reserve(doc)


def default_ssc_base_kind(organization, date):
    """ssc_base_kind of the policy on the date (slice last) for new SSC documents; None without a value."""
    found = policy_on_date(organization, date)
    return (found.get("ssc_base_kind") or None) if found else None


def bad_debt_reserve_on_date(organization, date):
    """Whether the bad debt reserve is created by the policy on the date (reserve_created of a debt correction)."""
    found = policy_on_date(organization, date)
    return bool(found and found.get("create_bad_debt_reserve"))
