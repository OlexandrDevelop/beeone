# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The express waybill: creation on a basis, checks, commands (docs/доставка/експрес-накладна.md, А1…А7).

Every call to the service goes through `providers.get_provider`; the waybill never sees the JSON of the service.
The commands return {"ok", "message"}: an error of the service is a text for the user, saved in `last_error`
(the transaction is not rolled back, so the text stays), never an exception that loses it.
"""

import re

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate, nowtime

from beeone_app.delivery import constants as k
from beeone_app.delivery.providers import ProviderError, get_provider

MSG_ALREADY = "ЕН уже створена в НП: {0}"
MSG_LOCKED = "ЕН вже в НП — використайте „Змінити в НП“"
MSG_NO_SETTING = "Для організації {0} служба доставки не налаштована"
MSG_SETTING_OFF = "Налаштування служби вимкнене"
MSG_BASE = "Експрес-накладну можна створити лише за проведеним відвантаженням виду „Продаж“"
MSG_ORDER_CANCELLED = "Замовлення скасоване"
MSG_RECIPIENT = "Вкажіть одержувача: прізвище, ім'я і телефон"
MSG_PHONE = "Телефон має бути у форматі 380XXXXXXXXX"
MSG_NAME = "ПІБ має містити лише літери, апостроф і дефіс"
MSG_WAREHOUSE = "Вкажіть відділення одержувача"
MSG_CITY_MISMATCH = "Відділення не належить обраному місту"
MSG_CLOSED = "Відділення закрите — оберіть інше"
MSG_COST = "Оголошена вартість має бути не менше 1 грн"
MSG_DATE = "Дата відправлення має бути в межах 7 днів від сьогодні"
MSG_EMULATED = "ЕН створена в емуляторі — створіть нову в реальному режимі"
NAME_RE = re.compile(r"^[A-Za-zА-Яа-яІіЇїЄєҐґ'’ʼ\-\s]+$")
LOCKED_FIELDS = (
    "organization", "setting", "provider", "base_doctype", "base_name", "counterparty", "contract", "recipient",
    "recipient_last_name", "recipient_first_name", "recipient_middle_name", "recipient_phone", "recipient_city",
    "recipient_warehouse", "service_type", "payer", "payment_method", "cargo_type", "description", "declared_cost",
    "cod_enabled", "cod_form", "cod_amount", "cod_payer", "planned_date",
)


# ---------------------------------------------------------------- small helpers
def normalize_phone(value):
    """380XXXXXXXXX or None."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 10 and digits.startswith("0"):
        digits = "38" + digits
    elif len(digits) == 9:
        digits = "380" + digits
    return digits if re.fullmatch(r"380\d{9}", digits) else None


def split_name(full_name):
    parts = (full_name or "").replace(",", " ").split()
    return (parts[0] if parts else "", parts[1] if len(parts) > 1 else "", " ".join(parts[2:]))


def recipient_key(counterparty, phone, last_name=None):
    phone = normalize_phone(phone) or phone or ""
    return f"{counterparty}:{phone}" if counterparty else f"{phone}:{(last_name or '').lower()}"[:80]


def add_event(doc, event, text=None, code=None):
    doc.append("events", {"at": now_datetime(), "event": event, "provider_status_code": code, "text": text, "who": frappe.session.user})


def _save(doc):
    doc.flags.system_update = True
    doc.save(ignore_permissions=True)
    return doc


def log_event(name, event, text=None, code=None):
    """A line of the chronology written straight to the table: for a waybill whose data can not pass the save checks (an error text)."""
    count = frappe.db.count("Express Waybill Event", {"parent": name, "parentfield": "events"})
    frappe.get_doc({"doctype": "Express Waybill Event", "parent": name, "parenttype": k.WAYBILL, "parentfield": "events", "idx": count + 1,
                    "at": now_datetime(), "event": event, "provider_status_code": code, "text": text, "who": frappe.session.user}).insert(ignore_permissions=True)


def fail(doc, text, event="error"):
    """The text of an error is kept in the waybill and its chronology (never a secret)."""
    frappe.db.set_value(k.WAYBILL, doc.name, "last_error", (text or "")[:250], update_modified=False)
    log_event(doc.name, event, text)
    doc.last_error = (text or "")[:250]
    return {"ok": False, "message": text}


# ---------------------------------------------------------------- the setting of an organization
def settings_of(organization):
    return frappe.get_all(k.SETTING, filters={"organization": organization, "disabled": 0}, pluck="name", order_by="creation")


def default_setting(organization):
    found = settings_of(organization)
    if not found:
        frappe.throw(_(MSG_NO_SETTING).format(organization))
    return found[0]


# ---------------------------------------------------------------- the basis (А1)
def _base(base_doctype, base_name):
    doc = frappe.get_doc(base_doctype, base_name)
    if base_doctype == k.SHIPMENT:
        if doc.docstatus != 1 or doc.get("operation_kind") != "sale":
            frappe.throw(_(MSG_BASE))
    elif base_doctype == k.ORDER:
        state = frappe.db.get_value("Customer Order State", doc.get("order_state"), "state_group") if doc.get("order_state") else None
        if doc.docstatus == 2 or doc.get("deletion_mark") or state == "canceled":
            frappe.throw(_(MSG_ORDER_CANCELLED))
    else:
        frappe.throw(_(MSG_BASE))
    return doc


def sent_qty(base_doctype, base_name, exclude=None):
    """{base_row: qty} of the waybills of the basis that take part in the control (not cancelled, returned or refused)."""
    field = "sales_shipment" if base_doctype == k.SHIPMENT else "customer_order"
    rows = frappe.db.sql(
        f"""select i.base_row, coalesce(sum(i.qty), 0) from `tabExpress Waybill Item` i
        join `tabExpress Waybill` w on w.name = i.parent
        where w.{field} = %s and w.state in %s and w.name != %s and w.docstatus < 2 group by i.base_row""",
        (base_name, k.COUNTED, exclude or ""),
    )
    return {row: flt(qty) for row, qty in rows}


def base_remainder(base_doctype, base_name, exclude=None):
    """The rows of the basis with the not yet shipped quantity: [{row, item, uom, uom_doctype, qty, left, amount, weight}]"""
    base = _base(base_doctype, base_name)
    sent = sent_qty(base_doctype, base_name, exclude)
    result = []
    for row in base.get("inventory") or []:
        left = flt(row.qty) - sent.get(row.name, 0)
        if left <= 0:
            continue
        factor = flt(row.get("conversion_factor")) or 1
        item_weight = flt(frappe.db.get_value("Item", row.item, "weight"))
        total = flt(row.get("total") or row.get("amount"))
        result.append({
            "row": row.name, "item": row.item, "uom": row.get("uom"), "uom_doctype": row.get("uom_doctype") or "UOM", "qty": flt(row.qty),
            "left": left, "amount": round(total * left / flt(row.qty), 2) if flt(row.qty) else 0,
            "weight": round(item_weight * left * factor, 3), "has_weight": bool(item_weight),
        })
    return result


def unpaid_amount(base_doctype, base_name):
    """The unpaid rest of the basis: the debt of a shipment by documents, else the amount less the advances of the order."""
    base = frappe.get_doc(base_doctype, base_name)
    amount = flt(base.get("document_amount"))
    if base_doctype == k.SHIPMENT:
        mode = frappe.db.get_value("Counterparty Contract", base.contract, "settlement_mode") if base.get("contract") else None
        if mode == "by_documents":
            paid = frappe.db.sql(
                """select coalesce(sum(amount_currency), 0) from `tabCustomer Settlements`
                where settlement_document_type = %s and settlement_document = %s and settlement_type = 'debt'""",
                (k.SHIPMENT, base_name),
            )[0][0]
            return max(round(flt(paid), 2), 0)
        return amount
    advances = frappe.db.sql(
        """select coalesce(sum(amount_currency), 0) from `tabCustomer Settlements`
        where customer_order = %s and settlement_type = 'advance'""",
        (base_name,),
    )[0][0]
    return max(round(amount - flt(advances), 2), 0)


def contact_values(counterparty):
    """Name and phone of the recipient from the card of the counterparty (docs: contact_info, main_phone)."""
    if not counterparty:
        return {}
    data = frappe.db.get_value("Counterparty", counterparty, ["full_name", "counterparty_name", "main_phone", "predefined_id"], as_dict=True)
    if not data or data.predefined_id == "retail_customer":
        return {}
    last, first, middle = split_name(data.full_name or data.counterparty_name)
    phone = normalize_phone(data.main_phone)
    if not phone:
        for row in frappe.get_all("Contact Info", filters={"owner_type": "counterparty", "owner": counterparty, "kind": "mobile_phone"}, fields=["phone_digits"]):
            phone = normalize_phone(row.phone_digits)
            if phone:
                break
    return {"recipient_last_name": last, "recipient_first_name": first, "recipient_middle_name": middle, "recipient_phone": phone}


def find_recipient(provider, counterparty, phone, last_name=None):
    key = recipient_key(counterparty, phone, last_name)
    name = frappe.db.get_value(k.RECIPIENT, {"provider": provider, "recipient_key": key})
    return frappe.get_doc(k.RECIPIENT, name) if name else None


def build_from_base(base_doctype, base_name, setting=None, cod=None):
    """А1: a draft waybill on a shipment or an order. Nothing is saved, the service is not called."""
    base = _base(base_doctype, base_name)
    setting = setting or default_setting(base.organization)
    setting_doc = frappe.get_doc(k.SETTING, setting)
    if setting_doc.disabled:
        frappe.throw(_(MSG_SETTING_OFF))
    doc = frappe.new_doc(k.WAYBILL)
    doc.update({
        "organization": base.organization, "setting": setting, "provider": setting_doc.provider, "posting_date": nowdate(),
        "base_doctype": base_doctype, "base_name": base_name, "counterparty": base.get("counterparty"), "contract": base.get("contract"),
        "responsible": base.get("responsible"), "state": k.DRAFT, "payer": setting_doc.default_payer,
        "payment_method": setting_doc.default_payment_method, "cargo_type": setting_doc.default_cargo_type,
        "description": setting_doc.default_description, "service_type": "warehouse_warehouse",
        "planned_date": nowdate() if nowtime() < "20:00:00" else add_days(nowdate(), 1), "emulated": 1 if setting_doc.mode == "emulator" else 0,
    })
    if base_doctype == k.SHIPMENT:
        doc.sales_shipment, doc.customer_order = base_name, base.get("customer_order")
    else:
        doc.customer_order = base_name
    doc.update(contact_values(base.get("counterparty")))
    known = find_recipient(setting_doc.provider, base.get("counterparty"), doc.recipient_phone, doc.recipient_last_name)
    if known:
        doc.recipient = known.name
        if known.last_city and not doc.recipient_city:
            doc.recipient_city = known.last_city
        if known.last_warehouse and frappe.db.get_value(k.WAREHOUSE, known.last_warehouse, "is_active"):
            doc.recipient_warehouse = known.last_warehouse
    for row in base_remainder(base_doctype, base_name):
        doc.append("items", {"item": row["item"], "qty": row["left"], "uom": row["uom"], "uom_doctype": row["uom_doctype"],
                             "weight": row["weight"], "amount": row["amount"], "base_row": row["row"]})
    # the weight of the rows (item weight × quantity); without it the minimum of the setting, the user confirms it
    weight = sum(flt(i.weight) for i in doc.items) or flt(setting_doc.default_weight)
    length, width, height = _default_dimensions(setting_doc)
    doc.append("seats", {"weight": max(weight, k.LIMITS["seat_min_weight"]), "length": length, "width": width, "height": height})
    amount = round(sum(flt(i.amount) for i in doc.items), 2) or flt(base.get("document_amount"))
    doc.declared_cost = max(amount, 1) if setting_doc.declared_cost_from_document else 1
    if cod:
        unpaid = unpaid_amount(base_doctype, base_name)
        total = flt(base.get("document_amount")) or 1
        doc.cod_enabled, doc.cod_form, doc.cod_payer = 1, setting_doc.cod_form, setting_doc.cod_payer
        doc.cod_amount = round(unpaid * (amount / total if total else 1), 2) if amount < total else unpaid
        if not doc.contract:
            doc.cod_enabled = 0
    recalc(doc)
    return doc


def _default_dimensions(setting):
    text = (setting.default_dimensions or "").lower().replace("х", "x").replace("×", "x")
    parts = [flt(p) for p in re.split(r"[x ]+", text) if p.strip()]
    return tuple(parts[:3]) if len(parts) == 3 else k.LIMITS["default_dimensions"]


# ---------------------------------------------------------------- totals and checks
def recalc(doc):
    divisor = k.LIMITS["volumetric_divisor"]
    volume = 0.0
    for index, seat in enumerate(doc.seats, 1):
        seat.idx_no = index
        cube = flt(seat.length) * flt(seat.width) * flt(seat.height)
        seat.volumetric_weight = round(cube / divisor, 3)
        volume += cube
    doc.seats_amount = len(doc.seats) or 1
    doc.weight = round(sum(flt(s.weight) for s in doc.seats), 3)
    doc.volume_general = round(volume / 1_000_000, 4)
    return doc


def chargeable_weight(doc):
    return max(flt(doc.weight), sum(flt(s.volumetric_weight) for s in doc.seats))


def validate_waybill(doc):
    """The checks of the save (docs «Перевірки при записі»); the checks of the creation in the service are `check_ready`."""
    recalc(doc)
    if not doc.setting:
        frappe.throw(_(MSG_NO_SETTING).format(doc.organization))
    setting = frappe.db.get_value(k.SETTING, doc.setting, ["organization", "provider", "disabled", "mode"], as_dict=True)
    if setting.organization != doc.organization:
        frappe.throw(_(MSG_NO_SETTING).format(doc.organization))
    if doc.is_new() and setting.disabled:
        frappe.throw(_(MSG_SETTING_OFF))
    doc.provider = setting.provider
    if doc.is_new():
        doc.emulated = 1 if setting.mode == "emulator" else 0
    elif doc.number and cint(doc.emulated) != (1 if setting.mode == "emulator" else 0):
        frappe.throw(_(MSG_EMULATED))
    if doc.recipient_phone:
        phone = normalize_phone(doc.recipient_phone)
        if not phone:
            frappe.throw(_(MSG_PHONE))
        doc.recipient_phone = phone
    for field in ("recipient_last_name", "recipient_first_name", "recipient_middle_name"):
        if doc.get(field) and not NAME_RE.match(doc.get(field)):
            frappe.throw(_(MSG_NAME))
    if doc.base_doctype:
        _check_base(doc)
    _check_cod_forms(doc)
    if doc.recipient_warehouse and doc.recipient_city:
        city = frappe.db.get_value(k.WAREHOUSE, doc.recipient_warehouse, "city")
        if city != doc.recipient_city:
            frappe.throw(_(MSG_CITY_MISMATCH))
    if doc.state == k.DRAFT and doc.recipient_warehouse and doc.is_new() or (doc.state == k.DRAFT and doc.has_value_changed("recipient_warehouse")):
        if doc.recipient_warehouse and not frappe.db.get_value(k.WAREHOUSE, doc.recipient_warehouse, "is_active"):
            frappe.throw(_(MSG_CLOSED))
    if doc.planned_date and doc.state == k.DRAFT and (getdate(doc.planned_date) < getdate(nowdate()) and doc.is_new()
                                                       or getdate(doc.planned_date) > getdate(add_days(nowdate(), k.LIMITS["planned_days"]))):
        frappe.throw(_(MSG_DATE))
    if doc.payer == "third_party":
        frappe.throw(_("Платник «Третя особа» недоступний у цій версії"))
    if doc.payment_method == "non_cash" and not frappe.db.get_value(k.SETTING, doc.setting, "contract"):
        frappe.throw(_("Безготівкова оплата можлива лише за договором із службою доставки"))
    if not doc.is_new():
        _check_locked(doc)


def _check_cod_forms(doc):
    if doc.cod_enabled:
        if not doc.cod_form:
            doc.cod_form = frappe.db.get_value(k.SETTING, doc.setting, "cod_form")
        if doc.cod_form == "payment_control":
            doc.cod_payer = None
        elif not doc.cod_payer:
            doc.cod_payer = frappe.db.get_value(k.SETTING, doc.setting, "cod_payer")
    else:
        doc.cod_form, doc.cod_amount, doc.cod_payer = None, 0, None


def _check_base(doc):
    if doc.is_new() or doc.has_value_changed("base_name") or doc.get_doc_before_save() is None:
        _base(doc.base_doctype, doc.base_name)
    sent = sent_qty(doc.base_doctype, doc.base_name, exclude=None if doc.is_new() else doc.name)
    if doc.state not in k.COUNTED:
        return
    base = frappe.get_doc(doc.base_doctype, doc.base_name)
    rows = {r.name: r for r in base.get("inventory") or []}
    mine = {}
    for item in doc.items:
        mine[item.base_row] = mine.get(item.base_row, 0) + flt(item.qty)
    for base_row, qty in mine.items():
        row = rows.get(base_row)
        if not row:
            continue
        left = flt(row.qty) - sent.get(base_row, 0)
        if qty > left + 1e-9:
            frappe.throw(_("Кількість {0} за рядком {1} перевищує невідправлену ({2})").format(qty, row.idx, left))


def _check_locked(doc):
    before = doc.get_doc_before_save()
    if before is None or before.state == k.DRAFT or doc.flags.get("system_update"):
        return
    for field in LOCKED_FIELDS:
        if before.get(field) != doc.get(field) and not (before.get(field) in (None, "") and doc.get(field) in (None, "")):
            frappe.throw(_(MSG_LOCKED))
    if [(s.weight, s.length, s.width, s.height) for s in before.seats] != [(s.weight, s.length, s.width, s.height) for s in doc.seats]:
        frappe.throw(_(MSG_LOCKED))


def check_ready(doc):
    """The checks before the creation in the service (docs «Перевірки при записі і проведенні»); the first problem is returned."""
    limits = k.LIMITS
    if not (doc.recipient_last_name and doc.recipient_first_name and doc.recipient_phone):
        return MSG_RECIPIENT
    if not (doc.recipient_city and doc.recipient_warehouse):
        return MSG_WAREHOUSE
    warehouse = frappe.db.get_value(k.WAREHOUSE, doc.recipient_warehouse, ["is_active", "max_weight", "max_seat_weight", "warehouse_kind", "city"], as_dict=True)
    if not warehouse or not warehouse.is_active:
        return MSG_CLOSED
    for seat in doc.seats:
        if flt(seat.weight) < limits["seat_min_weight"] or not all(
            limits["dimension_min"] <= flt(d) <= limits["dimension_max"] for d in (seat.length, seat.width, seat.height)
        ):
            return _("Не вказано вагу/габарити місця {0}").format(seat.idx_no)
        if doc.cargo_type == "parcel" and flt(seat.weight) > limits["parcel_seat_max_weight"]:
            return _("Для місця понад 30 кг оберіть тип вантажу „Великогабаритний“")
        if warehouse.warehouse_kind == "postomat" and warehouse.max_seat_weight and flt(seat.weight) > flt(warehouse.max_seat_weight):
            return _("Місце {0} завелике для поштомата").format(seat.idx_no)
    if warehouse.max_weight and flt(doc.weight) > flt(warehouse.max_weight):
        return _("Загальна вага {0} кг перевищує допустиму для відділення ({1} кг)").format(doc.weight, warehouse.max_weight)
    if flt(doc.declared_cost) < 1:
        return MSG_COST
    if doc.cargo_type == "documents" and (flt(doc.weight) > limits["document_max_weight"] or doc.cod_enabled):
        return _("Тип „Документи“: вага до 1 кг і без післяплати")
    if doc.cod_enabled:
        if not doc.base_doctype:
            return _("Для післяплати потрібна основа (відвантаження або замовлення)")
        if flt(doc.cod_amount) <= 0:
            return _("Для післяплати вкажіть суму більше нуля")
        if flt(doc.cod_amount) > limits["cod_max"]:
            return _("Сума післяплати перевищує ліміт служби доставки ({0} грн)").format(limits["cod_max"])
        if doc.counterparty and not doc.contract:
            return _("Для післяплати за контрагентом потрібен договір")
        base_amount = flt(frappe.db.get_value(doc.base_doctype, doc.base_name, "document_amount"))
        if flt(doc.cod_amount) > base_amount + 0.005:
            return _("Сума післяплати перевищує суму документа-основи")
    seat_costs = [flt(s.declared_cost) for s in doc.seats if flt(s.declared_cost)]
    if seat_costs and abs(sum(seat_costs) - flt(doc.declared_cost)) > 0.005:
        return _("Сума оголошеної вартості місць не збігається з оголошеною вартістю відправлення")
    return None


# ---------------------------------------------------------------- commands
def _doc(name):
    return frappe.get_doc(k.WAYBILL, name) if isinstance(name, str) else name


def _remember_recipient(doc, refs=None):
    """The memory of the recipients: the last place and office, the refs in the service (docs: «Одержувач служби доставки»)."""
    key = recipient_key(doc.counterparty, doc.recipient_phone, doc.recipient_last_name)
    existing = find_recipient(doc.provider, doc.counterparty, doc.recipient_phone, doc.recipient_last_name)
    values = {
        "last_name": doc.recipient_last_name, "first_name": doc.recipient_first_name, "middle_name": doc.recipient_middle_name,
        "phone": doc.recipient_phone, "last_city": doc.recipient_city, "last_warehouse": doc.recipient_warehouse,
        "last_service_type": doc.service_type, "last_shipped_at": nowdate(),
    }
    if refs:
        values.update(provider_recipient_ref=refs.get("ref"), provider_contact_ref=refs.get("contact_ref"))
    if existing:
        existing.update(values)
        existing.save(ignore_permissions=True)
        return existing
    recipient = frappe.get_doc({"doctype": k.RECIPIENT, "provider": doc.provider, "counterparty": doc.counterparty, "recipient_key": key,
                                "title": f"{doc.recipient_last_name} {doc.recipient_first_name}, {doc.recipient_phone}", **values})
    return recipient.insert(ignore_permissions=True)


def _recipient_refs(doc, provider):
    recipient = find_recipient(doc.provider, doc.counterparty, doc.recipient_phone, doc.recipient_last_name)
    if recipient and recipient.provider_recipient_ref and recipient.provider_contact_ref:
        return {"ref": recipient.provider_recipient_ref, "contact_ref": recipient.provider_contact_ref}
    edrpou = frappe.db.get_value("Counterparty", doc.counterparty, "edrpou") if doc.counterparty else None
    legal = bool(edrpou and re.fullmatch(r"\d{8}", edrpou))
    return provider.ensure_recipient({
        "recipient_key": recipient_key(doc.counterparty, doc.recipient_phone, doc.recipient_last_name),
        "last_name": doc.recipient_last_name, "first_name": doc.recipient_first_name, "middle_name": doc.recipient_middle_name,
        "phone": doc.recipient_phone, "edrpou": edrpou if legal else None,
    })


def create_in_provider(name):
    """А2: «Створити в НП»."""
    doc = _doc(name)
    if doc.number or doc.state != k.DRAFT:
        return {"ok": False, "message": _(MSG_ALREADY).format(doc.number or "")}
    problem = check_ready(doc)
    if problem:
        return fail(doc, problem)
    setting = frappe.get_doc(k.SETTING, doc.setting)
    try:
        provider = get_provider(setting)
        if getattr(provider, "emulated", False) != bool(cint(doc.emulated)):
            return fail(doc, _(MSG_EMULATED))
        refs = _recipient_refs(doc, provider)
        try:
            result = provider.create(doc)
        except ProviderError as exc:
            # a timeout: the waybill may have been created, look for it before a second try (no duplicate)
            result = provider.find_existing(doc) if exc.retryable else None
            if not result:
                raise
    except ProviderError as exc:
        return fail(doc, exc.text)
    doc.number, doc.provider_ref = result["number"], result["ref"]
    doc.estimated_cost = flt(result.get("estimated_cost"))
    doc.scheduled_delivery_date = result.get("scheduled_delivery_date")
    doc.state, doc.last_error = k.CREATED, None
    doc.provider_status_code, doc.provider_status_text, doc.last_status_at = "1", _("Створено, не відправлено"), now_datetime()
    add_event(doc, "created", _("Створено в НП: {0}").format(doc.number), "1")
    _save(doc)
    recipient = _remember_recipient(doc, refs)
    frappe.db.set_value(k.WAYBILL, doc.name, "recipient", recipient.name, update_modified=False)
    from beeone_app.delivery import orders

    orders.refresh_for_waybill(doc)
    return {"ok": True, "message": doc.number, "number": doc.number}


def estimate(name):
    """А6: «Розрахувати вартість» — a hint, a failure does not block the creation."""
    doc = _doc(name)
    try:
        result = get_provider(doc.setting).estimate(doc)
    except ProviderError as exc:
        return {"ok": False, "message": exc.text}
    frappe.db.set_value(k.WAYBILL, doc.name, {"estimated_cost": flt(result["cost"]), "scheduled_delivery_date": result.get("delivery_date")}, update_modified=False)
    return {"ok": True, "cost": result["cost"], "delivery_date": result.get("delivery_date")}


def update_in_provider(name):
    """«Змінити в НП»: the current fields go to the service while it allows."""
    doc = _doc(name)
    if doc.state != k.CREATED:
        return {"ok": False, "message": _(MSG_LOCKED)}
    if doc.registry and frappe.db.get_value(k.REGISTRY, doc.registry, "state") == "handed_over":
        return {"ok": False, "message": _("Реєстр передано кур'єру")}
    problem = check_ready(doc)
    if problem:
        return fail(doc, problem)
    try:
        provider = get_provider(doc.setting)
        if not provider.can_change(doc):
            return fail(doc, _("Змінити можна лише до передачі відправлення"))
        provider.update(doc)
    except ProviderError as exc:
        return fail(doc, exc.text)
    doc.last_error = None
    add_event(doc, "updated", _("Змінено в НП"))
    _save(doc)
    return {"ok": True, "message": doc.number}


def cancel_draft(name):
    doc = _doc(name)
    if doc.state != k.DRAFT:
        return {"ok": False, "message": _("Скасувати без НП можна лише чернетку")}
    doc.state = k.CANCELLED
    add_event(doc, "cancelled", _("Чернетку скасовано"))
    _save(doc)
    from beeone_app.delivery import orders

    orders.refresh_for_waybill(doc)
    return {"ok": True}


def cancel_in_provider(name):
    """А3: «Скасувати в НП» — only before the shipment leaves."""
    doc = _doc(name)
    if doc.state != k.CREATED:
        return {"ok": False, "message": _("Скасувати в НП можна лише ЕН у стані „Створена в НП“")}
    try:
        provider = get_provider(doc.setting)
        provider.delete(doc)
        if doc.registry:
            try:
                provider.registry_remove(frappe.db.get_value(k.REGISTRY, doc.registry, "provider_ref"), [doc.provider_ref])
            except ProviderError:
                pass
    except ProviderError as exc:
        return fail(doc, exc.text)
    old_registry = doc.registry
    doc.state, doc.registry, doc.last_error = k.CANCELLED, None, None
    add_event(doc, "cancelled", _("Скасовано в НП"))
    _save(doc)
    if old_registry:
        from beeone_app.delivery import registry

        registry.recount(old_registry)
    from beeone_app.delivery import orders

    orders.refresh_for_waybill(doc)
    return {"ok": True, "message": doc.number}


def print_labels(names, fmt="a4"):
    """А4: the PDF of the labels of the waybills (up to 50 per file); the key never reaches the browser."""
    names = list(dict.fromkeys(names))[: k.LIMITS["label_batch_max"] * 1000]
    docs = [_doc(n) for n in names]
    docs = [d for d in docs if d.state in (k.CREATED, k.IN_TRANSIT, k.ARRIVED, k.RECEIVED, k.REFUSED, k.RETURNED) and d.number]
    if not docs:
        return {"ok": False, "message": _("Немає ЕН для друку наклейок")}
    if len(docs) > k.LIMITS["label_batch_max"]:
        return {"ok": False, "message": _("За один запит — не більше {0} ЕН").format(k.LIMITS["label_batch_max"])}
    if len({d.setting for d in docs}) > 1:
        return {"ok": False, "message": _("ЕН різних налаштувань служби друкуються окремо")}
    fmt = "100x100" if fmt in ("100x100", "label_100", "waybill_label_100") else "a4"
    try:
        content = get_provider(docs[0].setting).fetch_label(docs, fmt)
    except ProviderError as exc:
        return {"ok": False, "message": exc.text}
    for doc in docs:
        add_event(doc, "label_printed", "A4" if fmt == "a4" else "100x100")
        _save(doc)
    return {"ok": True, "content": content, "count": len(docs)}


@frappe.whitelist()
def download_labels(names, fmt="a4"):
    names = frappe.parse_json(names) if isinstance(names, str) else names
    for name in names:
        frappe.has_permission(k.WAYBILL, "read", name, throw=True)
    result = print_labels(names, fmt)
    if not result["ok"]:
        frappe.throw(result["message"])
    frappe.response["filename"] = "labels.pdf"
    frappe.response["filecontent"] = result["content"]
    frappe.response["type"] = "pdf"


def copy_waybill(name):
    """«Створити ЕН-копію»: a new draft for a repeated shipment."""
    source = _doc(name)
    doc = frappe.copy_doc(source)
    doc.update({"state": k.DRAFT, "number": None, "provider_ref": None, "registry": None, "bank_receipt": None, "customer_return": None,
                "return_number": None, "provider_status_code": None, "provider_status_text": None, "last_status_at": None,
                "received_at": None, "arrived_at": None, "transferred_amount": 0, "transfer_date": None, "withheld_commission": 0,
                "last_error": None, "actual_cost": 0, "estimated_cost": 0, "docstatus": 0, "posting_date": nowdate(),
                "planned_date": nowdate(), "delivery_attempt_failed": 0, "scheduled_delivery_date": None})
    doc.set("events", [])
    return doc


# ---------------------------------------------------------------- the whitelisted commands of the form
def _check_write(name):
    frappe.has_permission(k.WAYBILL, "write", name, throw=True)


@frappe.whitelist()
def command(name, command):
    """The commands of the form: create / update / cancel / cancel_draft / estimate / refresh / create_return / customer_return."""
    _check_write(name)
    from beeone_app.delivery import orders, statuses

    handlers = {
        "create": create_in_provider, "update": update_in_provider, "cancel": cancel_in_provider, "cancel_draft": cancel_draft,
        "estimate": estimate, "refresh": lambda n: statuses.refresh([n]), "create_return": create_return,
        "customer_return": orders.create_customer_return,
    }
    if command not in handlers:
        frappe.throw(_("Невідома команда"))
    return handlers[command](name)


@frappe.whitelist()
def create_from_base(base_doctype, base_name, cod=0):
    frappe.has_permission(base_doctype, "read", base_name, throw=True)
    frappe.has_permission(k.WAYBILL, "create", throw=True)
    return build_from_base(base_doctype, base_name, cod=cint(cod)).as_dict()


def create_return(name):
    """А7: «Створити повернення» (the service's return waybill) for a refused or arrived shipment."""
    doc = _doc(name)
    if doc.state not in (k.REFUSED, k.ARRIVED):
        return {"ok": False, "message": _("Повернення в НП доступне для ЕН у станах „Відмова“ і „Прибула“")}
    try:
        provider = get_provider(doc.setting)
        if not provider.can_return(doc):
            return fail(doc, _("Службою доставки повернення цього відправлення не дозволено"))
        result = provider.create_return(doc)
    except ProviderError as exc:
        return fail(doc, exc.text)
    doc.return_number, doc.state, doc.last_error = result["number"], k.RETURNED, None
    add_event(doc, "created", _("Створено ЕН повернення {0}").format(result["number"]))
    _save(doc)
    from beeone_app.delivery import orders

    orders.refresh_for_waybill(doc)
    return {"ok": True, "message": result["number"]}
