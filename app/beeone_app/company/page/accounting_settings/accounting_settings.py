# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Керівник"}

CLOSE_BUTTON = "Закрити"
BUTTONS = ["Зберегти", "Скасувати зміни", CLOSE_BUTTON]
NO_EDIT_RIGHTS = "Недостатньо прав для зміни налаштувань обліку"

# Sections and elements in the order of the "Перелік" table of docs/компанія/константи.md.
PAGE_LAYOUT = [
    {
        "id": "general",
        "label": 'Загальні',
        "elements": [
            {"fieldname": 'use_multiple_organizations', "label": 'Облік за кількома організаціями', "kind": 'check'},
            {"fieldname": 'use_multi_currency', "label": 'Облік у валютах', "kind": 'check'},
            {"fieldname": 'use_contracts', "label": 'Облік за договорами', "kind": 'check'},
            {"fieldname": 'use_additional_attributes', "label": 'Додаткові реквізити і відомості', "kind": 'check'},
            {"fieldname": 'restrict_counterparty_access', "label": 'Обмежувати доступ до контрагентів', "kind": 'check'},
            {"fieldname": 'allow_posted_edit', "label": 'Дозволити редагування проведених документів', "kind": 'check'},
            {"fieldname": 'accounting_currency', "label": 'Валюта обліку', "kind": 'link'},
            {"fieldname": 'accounting_start_date', "label": 'Дата початку ведення обліку', "kind": 'date'},
            {"fieldname": 'default_organization', "label": 'Основна організація', "kind": 'link'},
            {"fieldname": 'default_department', "label": 'Основний підрозділ', "kind": 'link'},
            {"fieldname": 'default_warehouse', "label": 'Основний склад', "kind": 'link'},
        ],
    },
    {
        "id": "inventory",
        "label": 'Номенклатура і склад',
        "elements": [
            {"fieldname": 'use_item_variants', "label": 'Характеристики номенклатури', "kind": 'check'},
            {"fieldname": 'use_batches', "label": 'Партії номенклатури', "kind": 'check'},
            {"fieldname": 'use_multiple_uom', "label": 'Кілька одиниць виміру', "kind": 'check'},
            {"fieldname": 'use_bundles', "label": 'Набори (комплекти)', "kind": 'check'},
            {"fieldname": 'use_storage_bins', "label": 'Комірки складів', "kind": 'check'},
            {"fieldname": 'use_serial_numbers', "label": 'Серійні номери', "kind": 'check'},
            {"fieldname": 'use_order_scheme', "label": 'Ордерна схема складів', "kind": 'check'},
            {"fieldname": 'use_reservation', "label": 'Резервування запасів', "kind": 'check'},
            {"fieldname": 'auto_reserve', "label": 'Резервувати автоматично', "kind": 'check'},
            {"fieldname": 'allow_negative_stock', "label": "Дозволяти проведення з від'ємними залишками запасів", "kind": 'check'},
            {"fieldname": 'use_commission_out', "label": 'Передача запасів на комісію', "kind": 'check'},
            {"fieldname": 'use_commission_in', "label": 'Прийом запасів на комісію', "kind": 'check'},
        ],
    },
    {
        "id": "pricing",
        "label": 'Ціни, знижки і ПДВ',
        "elements": [
            {"fieldname": 'use_discounts', "label": 'Знижки і націнки', "kind": 'check'},
            {"fieldname": 'use_automatic_discounts', "label": 'Автоматичні знижки', "kind": 'check'},
            {"fieldname": 'use_discount_cards', "label": 'Дисконтні картки', "kind": 'check'},
            {"fieldname": 'default_sales_price_type', "label": 'Основний вид цін продажу', "kind": 'link'},
            {"fieldname": 'default_purchase_price_type', "label": 'Основний вид цін закупівлі', "kind": 'link'},
            {"fieldname": 'default_vat_rate', "label": 'Основна ставка ПДВ', "kind": 'link'},
        ],
    },
    {
        "id": "sales",
        "label": 'Продажі, закупівлі, виробництво, сервіс, CRM',
        "elements": [
            {"fieldname": 'plan_payment_in_orders', "label": 'Планувати оплату в замовленнях', "kind": 'check'},
            {"fieldname": 'use_work_orders', "label": 'Замовлення-наряди (роботи і сервіс)', "kind": 'check'},
            {"fieldname": 'use_time_tracking', "label": 'Облік робочого часу', "kind": 'check'},
            {"fieldname": 'use_piecework', "label": 'Відрядні наряди', "kind": 'check'},
            {"fieldname": 'use_production', "label": 'Виробництво', "kind": 'check'},
            {"fieldname": 'use_delivery', "label": 'Доставка (служби доставки)', "kind": 'check'},
            {"fieldname": 'use_crm', "label": 'CRM і маркетинг', "kind": 'check'},
            {"fieldname": 'use_mailings', "label": 'Розсилки', "kind": 'check'},
            {"fieldname": 'use_segments', "label": 'Сегменти контрагентів', "kind": 'check'},
            {"fieldname": 'new_customer_order_state', "label": 'Стан нового замовлення покупця', "kind": 'link'},
            {"fieldname": 'new_supplier_order_state', "label": 'Стан нового замовлення постачальнику', "kind": 'link'},
        ],
    },
    {
        "id": "money",
        "label": 'Гроші і роздріб',
        "elements": [
            {"fieldname": 'use_payment_requests', "label": 'Заявки на витрачання коштів', "kind": 'check'},
            {"fieldname": 'use_acquiring', "label": 'Оплата платіжними картками (еквайринг)', "kind": 'check'},
            {"fieldname": 'use_advance_holders', "label": 'Підзвітні особи', "kind": 'check'},
            {"fieldname": 'use_bank_exchange', "label": 'Обмін з банком', "kind": 'check'},
            {"fieldname": 'use_retail', "label": 'Роздрібна торгівля (РРО/ПРРО)', "kind": 'check'},
            {"fieldname": 'cash_flow_item_customer_receipts', "label": 'Стаття надходжень від покупців', "kind": 'link'},
            {"fieldname": 'cash_flow_item_supplier_payments', "label": 'Стаття виплат постачальникам', "kind": 'link'},
        ],
    },
    {
        "id": "finance",
        "label": 'Зарплата, майно, фінанси, ПДВ, бюджетування',
        "elements": [
            {"fieldname": 'use_payroll', "label": 'Зарплата і персонал', "kind": 'check'},
            {"fieldname": 'use_fixed_assets', "label": 'Необоротні активи (майно)', "kind": 'check'},
            {"fieldname": 'use_cash_basis_reporting', "label": 'Доходи і витрати касовим методом', "kind": 'check'},
            {"fieldname": 'use_budgeting', "label": 'Бюджетування', "kind": 'check'},
            {"fieldname": 'use_vat_accounting', "label": 'Регламентований облік ПДВ', "kind": 'check'},
            {"fieldname": 'use_fop_mode', "label": 'Простий режим ФОП', "kind": 'check'},
            {"fieldname": 'default_business_line', "label": 'Основний напрям діяльності', "kind": 'link'},
        ],
    },
    {
        "id": "limits",
        "label": 'Контролі та межі значень',
        "elements": [
            {"fieldname": 'rate_min_date', "label": 'Найраніша дата курсу', "kind": 'date'},
            {"fieldname": 'rate_max_days_ahead', "label": 'Курс наперед, днів', "kind": 'int'},
            {"fieldname": 'rate_deviation_percent', "label": 'Допустиме відхилення курсу, %', "kind": 'float'},
            {"fieldname": 'cash_settlement_limit', "label": 'Ліміт готівкових розрахунків', "kind": 'currency'},
            {"fieldname": 'dashboard_cache_minutes', "label": 'Кеш показників монітора, хв', "kind": 'int'},
            {"fieldname": 'credit_limit_control', "label": 'Контроль ліміту заборгованості', "kind": 'select'},
            {"fieldname": 'block_expired_batch_sale', "label": 'Забороняти продаж прострочених партій', "kind": 'check'},
            {"fieldname": 'default_slot_minutes', "label": 'Тривалість нового запису в планувальнику, хв', "kind": 'int'},
            {"fieldname": 'production_default_days', "label": 'Типовий строк виконання замовлення на виробництво, днів', "kind": 'int'},
        ],
    },
]


# "Налаштувати" links next to the flags that switch on whole sections (as in 1С:УНФ): flag -> workspace of the section.
CONFIGURE_LABEL = "Налаштувати"
CONFIGURE_LINKS = {
    "use_production": "/app/manufacturing",
    "use_retail": "/app/retail",
    "use_payroll": "/app/payroll",
    "use_vat_accounting": "/app/vat",
    "use_budgeting": "/app/budgeting",
    "use_crm": "/app/crm",
    "use_work_orders": "/app/services",
    "use_fixed_assets": "/app/assets",
}


def _check_access() -> None:
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)


def _elements() -> list[dict]:
    return [e for s in PAGE_LAYOUT for e in s["elements"]]


def _normalize(kind: str, value):
    """Comparable form of a value: flags as 0/1, dates as ISO strings, empty as None."""
    if kind == "check":
        return 1 if value else 0
    if value in (None, ""):
        return None
    if kind in ("int", "float", "currency"):
        return float(value)
    return str(value)


@frappe.whitelist()
def get_layout() -> dict:
    """Return the structure of the page; writes nothing (reads the saved flags for the "Налаштувати" links)."""
    _check_access()
    sections = [
        {"id": s["id"], "label": s["label"], "elements": [dict(e) for e in s["elements"]]} for s in PAGE_LAYOUT
    ]
    # the link is active only while the option is on in the saved settings
    saved = _saved_values()
    for element in (e for s in sections for e in s["elements"]):
        route = CONFIGURE_LINKS.get(element["fieldname"])
        if route:
            element["configure"] = {
                "label": CONFIGURE_LABEL,
                "route": route,
                "enabled": bool(saved.get(element["fieldname"])),
            }
    return {
        "sections": sections,
        "buttons": list(BUTTONS) if _can_edit() else [CLOSE_BUTTON],
        "search": {"label": "Пошук за назвою опції", "fieldname": "search"},
    }


def _saved_values() -> dict:
    """Constants straight from the database (not from the settings cache); the record is not written."""
    from beeone_app.company.settings import DOCTYPE

    doc = frappe.get_doc(DOCTYPE)
    return {e["fieldname"]: doc.get(e["fieldname"]) for e in _elements()}


def _can_edit() -> bool:
    from beeone_app.company.settings import ADMIN_ROLE

    return frappe.session.user == "Administrator" or ADMIN_ROLE in frappe.get_roles()


def element_states(values: dict | None = None) -> dict:
    """KOM-125: {fieldname: {hidden, read_only, hint}} for all elements of the page.

    Saved constants give the blockers and counts (`field_state`, `disable_blocker_reason`); `values` are the current,
    maybe unsaved values of the form and drive the visibility of the limits, of the main organization and the
    availability of the dependent flags. The settings cache is dropped first to match the database.
    """
    from beeone_app.company.doctype.beeone_settings.beeone_settings_form import field_state
    from beeone_app.company.settings import (
        DEPENDENCIES,
        DISABLE_BLOCKERS,
        LIMIT_FIELD_OPTIONS,
        clear_settings_cache,
        disable_blocker_reason,
    )

    clear_settings_cache()
    values = dict(values or {})
    saved = _saved_values()
    current = {**saved, **{name: value for name, value in values.items() if name in saved}}
    editable = _can_edit()

    states = {}
    for e in _elements():
        name = e["fieldname"]
        state = field_state(name)
        read_only, hidden, hint = bool(state.get("read_only")), bool(state.get("hidden")), state.get("hint")
        if name == "accounting_currency" and read_only:
            hint = frappe._("Валюту обліку не можна змінити: у базі є проведені документи")
        elif name == "default_organization":
            hidden = not current.get("use_multiple_organizations")
        elif name in LIMIT_FIELD_OPTIONS:
            hidden = not current.get(LIMIT_FIELD_OPTIONS[name])
        elif name in DISABLE_BLOCKERS:
            # the ban acts only on switching off an enabled flag
            reason = disable_blocker_reason(name)
            read_only, hint = bool(reason), reason
        elif name in DEPENDENCIES:
            read_only = not current.get(DEPENDENCIES[name])
        states[name] = {"hidden": hidden, "read_only": read_only or not editable, "hint": hint}
    return states


def _states(values: dict | None = None) -> dict:
    return element_states(values)


def _fold(text: str) -> str:
    """Case-insensitive form with the apostrophe variants unified."""
    for mark in ("’", "ʼ", "‘", "`", "´"):
        text = text.replace(mark, "'")
    return text.casefold()


@frappe.whitelist()
def search(query=None) -> dict:
    """Elements whose Ukrainian label contains `query` and the sections that have such elements; empty query = all."""
    _check_access()
    needle = _fold((query or "").strip())
    matches, sections = [], []
    for section in PAGE_LAYOUT:
        found = [e["fieldname"] for e in section["elements"] if needle in _fold(e["label"])]
        if found:
            matches.extend(found)
            sections.append(section["id"])
    return {"matches": matches, "sections": sections}


@frappe.whitelist()
def get_state() -> dict:
    """Current values of all elements, their availability and the (empty) list of changed sections."""
    _check_access()
    values = _saved_values()
    return {"values": values, "states": _states(), "dirty_sections": []}


def _changed(values: dict) -> list[str]:
    saved = _saved_values()
    changed = []
    for section in PAGE_LAYOUT:
        for e in section["elements"]:
            name = e["fieldname"]
            if name in values and _normalize(e["kind"], values[name]) != _normalize(e["kind"], saved[name]):
                changed.append(section["id"])
                break
    return changed


@frappe.whitelist()
def changed_sections(values=None) -> list[str]:
    """Ids of the sections where `values` differ from the saved constants; nothing is written."""
    _check_access()
    values = frappe.parse_json(values) if isinstance(values, str) else (values or {})
    return _changed(values)


@frappe.whitelist()
def on_change(values=None, fieldname=None, value=None, confirmed=None) -> dict:
    """A change of one element on the page: new values, availability, changed sections and a question to ask.

    Nothing is written. Unchecking a main flag with enabled dependents returns `confirm` and leaves the values
    as they were; with `confirmed` the dependents are unchecked too. A dependent flag cannot be checked while
    its main flag is off.
    """
    from beeone_app.company.settings import DEPENDENCIES, OPTION_LABELS, dependents, parent

    _check_access()
    if not _can_edit():
        frappe.throw(frappe._(NO_EDIT_RIGHTS), frappe.PermissionError)
    values = frappe.parse_json(values) if isinstance(values, str) else (values or {})
    values = dict(values)
    confirmed = confirmed in (True, 1, "1", "true", "True")
    kinds = {e["fieldname"]: e["kind"] for e in _elements()}
    if fieldname not in kinds:
        frappe.throw(f"Невідомий елемент сторінки: {fieldname}")

    states = _states(values)
    confirm = None
    if kinds[fieldname] == "check":
        value = 1 if value in (True, 1, "1", "true", "True") else 0
        main = parent(fieldname)
        if main and value and not values.get(main):
            # a dependent flag is not available while the main one is off
            states[fieldname]["read_only"] = True
            value = None
        elif not value:
            active = [name for name in dependents(fieldname) if values.get(name)]
            if active and not confirmed:
                confirm = "Буде також вимкнено: " + ", ".join(OPTION_LABELS[name] for name in active)
                value = None
            else:
                for name in active:
                    values[name] = 0
    if value is not None or kinds[fieldname] != "check":
        values[fieldname] = value

    # availability of the dependent elements follows the main flags of the new values
    for name, main in DEPENDENCIES.items():
        if name in states and main in values:
            states[name]["read_only"] = not values[main] or not _can_edit()
    return {"values": values, "states": states, "dirty_sections": _changed(values), "confirm": confirm}


@frappe.whitelist()
def cancel_changes() -> dict:
    """The "Скасувати зміни" button: the saved values again, nothing is written."""
    return get_state()


def _flag(value) -> bool:
    return value in (True, 1, "1", "true", "True")


@frappe.whitelist()
def save(values=None, confirmed=None) -> dict:
    """The "Зберегти" button: validates `values` and writes BeeOne Settings in one transaction.

    Order: role -> dependencies -> disable blockers (all in one list) -> references and limits (the settings
    validation) -> confirmation for options that affect the forms -> write. The write clears the settings cache,
    logs the change (Version) and publishes `beeone_settings_changed` (BeeOne Settings on_update).
    Returns {saved, confirm, errors, summary, changed, log_error}; errors is [{fieldname, message}].
    """
    from beeone_app.company.settings import (
        ADMIN_ROLE,
        CONFIRM_OPTIONS,
        DEPENDENCIES,
        DOCTYPE,
        OPTION_LABELS,
        confirmation_text,
        DISABLE_BLOCKERS,
        dependents,
    )

    result = {"saved": False, "confirm": None, "errors": [], "summary": "", "changed": [], "log_error": False}
    if frappe.session.user != "Administrator" and ADMIN_ROLE not in frappe.get_roles():
        return _rejected(result, [{"fieldname": None, "message": frappe._(NO_EDIT_RIGHTS)}])

    values = frappe.parse_json(values) if isinstance(values, str) else (values or {})
    kinds = {e["fieldname"]: e["kind"] for e in _elements()}
    saved = _saved_values()
    new = dict(saved)
    new.update({name: value for name, value in values.items() if name in kinds})

    # a main flag switched off in this save switches its dependents off too (as the cascade of the page)
    for name, kind in kinds.items():
        if kind == "check" and saved.get(name) and not new.get(name):
            for child in dependents(name):
                new[child] = 0

    changed = [
        name for name, kind in kinds.items() if _normalize(kind, new.get(name)) != _normalize(kind, saved.get(name))
    ]
    if not changed:
        result["saved"] = True
        return result

    # every violation is one {fieldname, message}; nothing is written while the list is not empty
    errors = []
    for option, main in DEPENDENCIES.items():
        if new.get(option) and not new.get(main):
            if option == "block_expired_batch_sale":
                message = frappe._("Опція потребує увімкненого обліку партій")
            else:
                message = frappe._("Опція «{0}» потребує увімкненої опції «{1}»").format(
                    frappe._(OPTION_LABELS[option]), frappe._(OPTION_LABELS[main])
                )
            errors.append({"fieldname": option, "message": message})

    doc = frappe.get_doc(DOCTYPE)
    for option in DISABLE_BLOCKERS:
        if saved.get(option) and not new.get(option):
            errors.extend({"fieldname": option, "message": message} for message in _blocker_messages(option, new))
    if errors:
        return _rejected(result, errors)

    for name in changed:
        # the mode of the FOP goes through fop_mode.set_mode: it checks, remembers and restores the options
        if name != FOP_OPTION:
            doc.set(name, new.get(name))
    errors = _validation_errors(doc, saved, changed)
    if errors:
        return _rejected(result, errors)

    question = confirmation_text(changed)
    if question and not _flag(confirmed):
        result["confirm"] = frappe._(question)
        return result

    frappe.db.savepoint("accounting_settings_save")
    log_failed = []
    original = doc.save_version

    def save_version():
        # a failure of the change log (Version) does not cancel the save: it goes to the Error Log
        frappe.db.savepoint("accounting_settings_version")
        try:
            original()
        except Exception:
            frappe.db.rollback(save_point="accounting_settings_version")
            log_failed.append(True)
            frappe.log_error(title=frappe._(LOG_ERROR_TITLE), message=frappe.get_traceback())

    doc.save_version = save_version
    try:
        doc.save()
        if FOP_OPTION in changed:
            from beeone_app.company import fop_mode

            # runs after the other options are written: enable() remembers them as they are now
            fop_mode.set_mode(1 if _flag(new.get(FOP_OPTION)) else 0)
    except Exception:
        frappe.db.rollback(save_point="accounting_settings_save")
        raise
    result.update(saved=True, changed=changed, log_error=bool(log_failed))
    return result


FOP_OPTION = "use_fop_mode"
LOG_ERROR_TITLE = "Налаштування обліку: помилка журналу змін"

# Settings validation stops at the first violation; to report all of them the failing element is
# identified by its message and put back to the saved value, then the validation runs again.
_MESSAGE_FIELDS = (
    ("Не вказано валюту обліку", "accounting_currency"),
    ("Валюту обліку не можна змінити", "accounting_currency"),
    ("Вкажіть дату початку ведення обліку", "accounting_start_date"),
    ("Дата початку обліку не може бути пізнішою", "accounting_start_date"),
    ("Вкажіть найранішу дату курсу", "rate_min_date"),
    ("Найраніша дата курсу не може бути пізнішою", "rate_min_date"),
    ("Є курси раніше за", "rate_min_date"),
    ("Кількість днів наперед", "rate_max_days_ahead"),
    ("Поріг відхилення курсу", "rate_deviation_percent"),
    ("Ліміт готівкових розрахунків", "cash_settlement_limit"),
    ("Час кешу", "dashboard_cache_minutes"),
    ("Вкажіть режим контролю ліміту", "credit_limit_control"),
    ("Тривалість запису", "default_slot_minutes"),
    ("Строк має бути", "production_default_days"),
    ("Вкажіть основну організацію", "default_organization"),
    ("Організацію «", "default_organization"),
    ("Основний підрозділ має бути", "default_department"),
    ("Основний склад має бути", "default_warehouse"),
    ("Вид цін «", None),
    ("Ставку ПДВ «", "default_vat_rate"),
    ("Вкажіть стан нового замовлення покупця", "new_customer_order_state"),
    ("Вкажіть стан нового замовлення постачальнику", "new_supplier_order_state"),
    ("Вкажіть статтю надходжень", "cash_flow_item_customer_receipts"),
    ("Вкажіть статтю виплат", "cash_flow_item_supplier_payments"),
    ("Вкажіть основний напрям", "default_business_line"),
)


def _blocker_messages(option, new):
    from beeone_app.company.settings import DISABLE_BLOCKERS

    return [m for m in (blocker(new) for blocker in DISABLE_BLOCKERS.get(option, [])) if m]


def _field_of(message: str, doc, changed: list[str]):
    plain = frappe.safe_decode(message) if isinstance(message, bytes) else str(message)
    for prefix, fieldname in _MESSAGE_FIELDS:
        if plain.startswith(frappe._(prefix)) or plain.startswith(prefix):
            if fieldname:
                return fieldname
            for name in ("default_sales_price_type", "default_purchase_price_type"):
                if doc.get(name) and f"«{doc.get(name)}»" in plain:
                    return name
            return None
    if "«" in plain and "позначено на видалення" in plain:
        for name in ("default_organization", "default_department", "default_warehouse"):
            if doc.get(name) and f"«{doc.get(name)}»" in plain:
                return name
    if plain.startswith(frappe._("Початковий стан має належати")):
        for name in ("new_customer_order_state", "new_supplier_order_state"):
            if name in changed:
                return name
    return None


def _validation_errors(doc, saved: dict, changed: list[str]) -> list[dict]:
    """Violations of the settings validation as [{fieldname, message}] (references, limits, required values)."""
    errors, reset = [], set()
    while True:
        try:
            # nothing is written yet
            doc.load_doc_before_save()
            doc.run_method("validate")
            return errors
        except frappe.ValidationError as exc:
            frappe.clear_last_message()
            message = str(exc)
            fieldname = _field_of(message, doc, changed)
            if fieldname in reset:
                # the saved value is invalid too: the message is already in the list
                return errors
            errors.append({"fieldname": fieldname, "message": message})
            if not fieldname:
                return errors
            reset.add(fieldname)
            doc.set(fieldname, saved.get(fieldname))


def _rejected(result: dict, errors: list[dict]) -> dict:
    """Nothing is written: the transaction is rolled back, the page gets the list and one text of all messages."""
    frappe.db.rollback()
    result["errors"] = errors
    result["summary"] = "\n".join(e["message"] for e in errors)
    return result
