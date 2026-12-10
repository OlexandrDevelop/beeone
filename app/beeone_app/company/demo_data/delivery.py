"""Доставка в демо: служба «Нова Пошта» в режимі емулятора, відвантаження до відправки й експрес-накладні в усіх станах (T-2788).

Лише емулятор (docs/доставка/емулятор-нової-пошти.md): жодних запитів до api.novaposhta.ua і my.novaposhta.ua. Дані вигадані
(телефони 38050000xxxx, 38067000xxxx). Створення й статуси — ті самі сервіси, що й у користувача: `create_in_provider`,
`statuses.apply_status`, реєстр, переказ від НП розпізнається за номерами ЕН у виписці.
"""

import frappe
from frappe.utils import add_days, now_datetime

from beeone_app.delivery import constants as k

# стани за docs/доставка/емулятор-нової-пошти.md, «Демо-дані»
PLAN = (
    ("draft", 2), ("created", 3), ("in_transit", 3), ("arrived", 2), ("received", 4), ("refused", 1), ("returned", 1), ("cancelled", 1),
)
RECIPIENTS = (
    ("Коваленко", "Олена", "Петрівна", "380500000101"), ("Шевчук", "Тарас", "Іванович", "380500000102"),
    ("Бондаренко", "Марія", "Олексіївна", "380500000103"), ("Мельник", "Андрій", "Сергійович", "380670000104"),
    ("Ткаченко", "Ірина", "Василівна", "380670000105"), ("Кравченко", "Богдан", "Михайлович", "380670000106"),
    ("Олійник", "Наталія", "Юріївна", "380670000107"), ("Мороз", "Дмитро", "Олегович", "380500000108"),
    ("Савченко", "Леся", "Романівна", "380500000109"), ("Руденко", "Віктор", "Андрійович", "380670000110"),
)
EXTRA_SHIPMENTS = 9  # відвантаження без ЕН (вкладка «До відправки»)


def generate(g):
    from beeone_app.company.demo_data import enable_options
    from beeone_app.company.demo_data.extra_docs import at, partner
    from beeone_app.delivery import directories, install, setup_connection

    d = g.demo
    enable_options("use_delivery")
    install.execute()
    np = g.insert("Counterparty", counterparty_name="ТОВ «НОВА ПОШТА»", counterparty_kind="legal_entity", is_group=0, is_supplier=1,
        edrpou="31316718", full_name="Товариство з обмеженою відповідальністю «НОВА ПОШТА»")
    contract = g.insert("Counterparty Contract", counterparty=np.name, organization=d.org, contract_kind="with_supplier",
        contract_date=str(add_days(d.start, -30)), settlement_currency=d.currency, settlement_mode="by_documents")
    frappe.db.set_value(k.PROVIDER, k.PROVIDER_NP, "counterparty", np.name)
    setting = g.insert(k.SETTING, organization=d.org, provider=k.PROVIDER_NP, mode="emulator", contract=contract.name, sender_phone="380500000000")
    directories.refresh(setting.name)
    setup_connection.connect(setting.name)
    setting.reload()

    # покупці: два з основного набору й приватні особи; усі з телефоном і договором
    buyers = [frappe._dict(name=c.name, contract=c.contract) for c in d.customers]
    for index, (last, first, middle, phone) in enumerate(RECIPIENTS[:4]):
        person = partner(g, f"{last} {first} {middle}", "with_customer", customer=True)
        frappe.db.set_value("Counterparty", person.name, {"main_phone": phone, "full_name": f"{last} {first} {middle}", "counterparty_kind": "individual"})
        buyers.append(person)

    items = _stock(g, at)

    def shipment(index, price=500, qty=1):
        buyer = buyers[index % len(buyers)]
        line = {**d.row(items[index % 2], qty, price), "stock_owner": "own"}
        return g.post("Sales Shipment", **at(g, "10:00:00", index % 14 + 1), operation_kind="sale", counterparty=buyer.name,
            contract=buyer.contract, currency=d.currency, exchange_rate=1, exchange_multiplicity=1, vat_taxation="taxable",
            warehouse=d.c.warehouse, department=d.c.department, business_line=d.business_line, inventory=[line])

    cities = frappe.get_all(k.CITY, filters={"is_active": 1}, pluck="name", order_by="title", limit_page_length=12)
    waybills, index = {state: [] for state, _n in PLAN}, 0
    for state, count in PLAN:
        for _n in range(count):
            doc = _waybill(g, setting, shipment(index, price=500 + 100 * (index % 3), qty=1 + index % 2), index, cities,
                cod=state == "received" or index % 3 != 1)
            waybills[state].append(doc.name)
            index += 1
    for _n in range(EXTRA_SHIPMENTS):
        shipment(index, price=300 + 50 * (index % 4))  # без ЕН: список «До відправки»
        index += 1
    _drive(waybills)
    _registries(g, waybills)
    _transfers(g, waybills)


def _stock(g, at):
    """Два товари з вагою й запасом із надходження за 16 днів до сьогодні: відвантаження за останні 14 днів мають із чого відвантажуватись."""
    d = g.demo
    items = d.items[10:12]
    supplier = d.suppliers[0]
    g.post("Purchase Receipt", **at(g, "05:00:00", 16), operation_kind="from_supplier", counterparty=supplier.name, contract=supplier.contract,
        supplier_number="ДЕМО-ДОСТАВКА-1", supplier_date=str(add_days(d.today, -16)), currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
        vat_taxation="taxable", warehouse=d.c.warehouse, department=d.c.department, inventory=[d.row(item, 400, item.buy) for item in items])
    for item in items:
        frappe.db.set_value("Item", item.name, "weight", 0.6)
    return items


def _waybill(g, setting, shipment, index, cities, cod):
    from beeone_app.delivery import waybill

    doc = waybill.build_from_base(k.SHIPMENT, shipment.name, setting=setting.name, cod=cod)
    last, first, middle, phone = RECIPIENTS[index % len(RECIPIENTS)]
    city = cities[index % len(cities)]
    office = frappe.db.get_value(k.WAREHOUSE, {"city": city, "is_active": 1, "warehouse_kind": "branch"}, "name", order_by="number")
    doc.update({"recipient_last_name": last, "recipient_first_name": first, "recipient_middle_name": middle, "recipient_phone": phone,
        "recipient_city": city, "recipient_warehouse": office, "payer": "recipient" if index % 4 else "sender"})
    doc.insert(ignore_permissions=True)
    return doc


# кроки сценарію емулятора до потрібного стану: код НП, що має бути останнім
STEPS = {"created": 0, "in_transit": 1, "arrived": 3, "received": 4, "refused": 4, "returned": 5, "cancelled": 1}


def _drive(waybills):
    from beeone_app.delivery import emulator, statuses, waybill

    for state, names in waybills.items():
        for position, name in enumerate(names):
            if state == "draft":
                continue
            outcome = waybill.create_in_provider(name)
            if not outcome["ok"]:
                raise RuntimeError(f"Демо: ЕН {name}: {outcome['message']}")
    # «Створені», що їх беруть у реєстр, лишаються на кроці 0 — реєстр формується до руху


def _registries(g, waybills):
    from beeone_app.delivery import registry

    in_transit = waybills["in_transit"]
    registry.build(in_transit)  # реєстр, що стане «Передано»
    open_registry = waybills["created"][:1]
    registry.build(open_registry)  # відкритий реєстр дня
    _walk(waybills)
    for name in waybills["arrived"][:1]:
        frappe.db.set_value(k.WAYBILL, name, "arrived_at", add_days(now_datetime(), -4), update_modified=False)  # «зависла» 4 дні


def _walk(waybills):
    """Кожна ЕН проходить кроки свого сценарію опитуванням статусів (замороженим кроком), тож хронологія й проведення — справжні."""
    from beeone_app.delivery import emulator, statuses

    scenario = {"refused": "refusal", "returned": "refusal", "arrived": "stuck", "cancelled": "deleted"}
    for state, names in waybills.items():
        if state in ("draft", "created"):
            for name in names:
                number = frappe.db.get_value(k.WAYBILL, name, "number")
                if number:
                    emulator.set_step(number, 0)
            continue
        for name in names:
            number = frappe.db.get_value(k.WAYBILL, name, "number")
            if state in scenario:
                emulator.force_scenario(number, scenario[state])
            elif state in ("in_transit", "received"):
                emulator.force_scenario(number, "success")
            for step in range(1, STEPS[state] + 1):
                emulator.set_step(number, step)
                statuses.refresh([name])
    # відмова → повернення від покупця на основі ЕН (чернетка)
    from beeone_app.delivery import orders

    for name in waybills["refused"]:
        orders.create_customer_return(name)


def _transfers(g, waybills):
    """Виписка: переказ від НП за двома отриманими ЕН (розпізнається) і рядок, що не розпізнається (різниця > 5 %);
    ще дві отримані ЕН — борг НП, одна з них прострочена."""
    from beeone_app.delivery import emulator
    from beeone_app.money.bank_exchange import create_documents, recognize

    d = g.demo
    received = [n for n in waybills["received"] if frappe.db.get_value(k.WAYBILL, n, "cod_enabled")]
    # ЕН без післяплати переказу не мають; потрібно ≥ 4 отриманих з післяплатою: решту доводимо до післяплати
    pay, debt = received[:2], received[2:]
    if len(pay) == 2:
        line = emulator.make_statement_line(pay, d.c.bank_account)
        recognize.recognize_line(line.name)
        create_documents.create_documents([line.name], auto_post=True)
    if debt:
        unrecognised = emulator.make_statement_line(debt[:1], d.c.bank_account, purpose=f"Переказ коштів за ЕН {frappe.db.get_value(k.WAYBILL, debt[0], 'number')}")
        frappe.db.set_value("Bank Statement Line", unrecognised.name, "amount", round(float(unrecognised.amount) * 0.7, 2))
        recognize.recognize_line(unrecognised.name)
        frappe.db.set_value(k.WAYBILL, debt[-1], "received_at", add_days(now_datetime(), -20), update_modified=False)  # прострочений переказ
