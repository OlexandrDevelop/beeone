"""Рідкісні документи демо: складські ордери, розрахункові, комісійні, давальницькі, ПДВ, кадрові, податкові (T-2785).

Лише звичайний insert/submit без обходу перевірок і без зовнішніх відправлень.
"""

import frappe
from frappe.utils import add_days, add_months, flt, get_first_day, get_last_day, getdate, nowdate

# Залежні документи перед основними: порядок скасування й видалення демо
DOCUMENTS = ["Processor Report", "Toller Report", "Material Allocation", "Tax Invoice Adjustment", "Payroll Deposit", "Special Wear Monthly Writeoff", "Special Wear Writeoff",
    "Special Wear Return", "Lease Interest Accrual", "Landed Cost", "Customs Import Declaration",
    "Incoming Tax Invoice", "Packaging Return", "Debt Offset", "Debt Adjustment", "Commission Agent Report",
    "Consignor Report", "Expense Report", "Manual Operation", "Opening Balance Entry", "Dividend Accrual",
    "Provision Accrual", "Vacation Reserve Inventory", "Indexation Base Change", "Loan Interest Accrual",
    "SSC Self Calculation", "Regulated Report", "POS Return", "POS Cash Movement", "Retail Sales Report Doc",
    "Stock Reservation", "Stock Cost Adjustment"]
# Ордерний склад: випуск, відвантаження з нього, приймання, переміщення — саме в такому порядку скасування
ORDER_WAREHOUSE_CHAIN = ["Warehouse Issue Order", "Sales Shipment", "Warehouse Receipt Order", "Stock Transfer"]
CATALOGS = []


def generate(g):
    for step in (stock_documents, commission_and_processing, consignment_and_processing, tolling, settlements, finance_documents, loans_and_leases, purchase_extras, vat_documents, workwear, payroll_misc, other_documents, material_allocation, management_and_opening, reporting, retail_documents, register_demonstrations, people_and_states, production_payroll):
        print(f"Демо (документи): {step.__name__}", flush=True)
        step(g)


def at(g, time="10:00:00", back=1):
    """Шапка документа з минулою датою: документи за сьогодні отримують поточний час проведення."""
    return {"organization": g.demo.org, "posting_date": str(add_days(g.demo.today, -back)), "posting_time": time}


def month_end_header(g, months_back, time="22:00:00"):
    """Нарахування резервів і відсотків — на останній день одного з минулих місяців."""
    return {"organization": g.demo.org, "posting_time": time,
        "posting_date": str(get_last_day(add_months(g.demo.today, -months_back)))}


def row(d, item, qty, **extra):
    return {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.uom, **extra}


def order_item(name, doctype="Customer Order"):
    line = frappe.get_doc(doctype, name).inventory[0]
    return frappe._dict(name=line.item, uom=line.uom, sell=float(line.price or 100))


def stock_documents(g):
    d = g.demo
    receipts = frappe.get_all("Purchase Receipt", filters={"organization": d.org, "docstatus": 1}, pluck="name",
        order_by="posting_date asc, posting_time asc, name asc", limit_page_length=10)
    for i, name in enumerate(receipts):
        line = frappe.get_doc("Purchase Receipt", name).inventory[0]
        g.post("Stock Cost Adjustment", **at(g, "10:00:00", i % 8 + 2), items=[{"receipt_document_type": "Purchase Receipt",
            "receipt_document": name, "item": line.item, "warehouse": d.c.warehouse,
            "cost_after": round(float(line.price) * 1.05, 2)}])
    orders = frappe.get_all("Customer Order", filters={"organization": d.org, "docstatus": 1}, pluck="name",
        order_by="posting_date asc, name asc", limit_page_length=10)
    # Вільний залишок для резервування: окреме надходження перед документами резерву.
    items = {}
    for name in orders:
        items.setdefault(order_item(name).name, order_item(name))
    supplier = d.suppliers[0]
    g.post("Purchase Receipt", **at(g, "06:00:00"), operation_kind="from_supplier",
        counterparty=supplier.name, contract=supplier.contract, supplier_number="ДЕМО-РЕЗЕРВ-1",
        supplier_date=str(add_days(d.today, -3)), currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
        vat_taxation="taxable", warehouse=d.c.warehouse, department=d.c.department,
        inventory=[d.row(item, 100, 50) for item in items.values()])
    for i, name in enumerate(orders):
        item = order_item(name)
        g.post("Stock Reservation", **at(g, f"09:{i:02d}:00"), warehouse=d.c.warehouse, responsible=d.staff[1].name,
            inventory=[row(d, item, 2, order_to=name, conversion_factor=1)])
    order_warehouse(g, list(items.values()))


def order_warehouse(g, stocked):
    """Ордерний склад: переміщення з основного складу, приймання й відпуск за ордерами."""
    d = g.demo
    settings = frappe.get_single("BeeOne Settings")
    if not settings.use_order_scheme:
        settings.use_order_scheme = 1
        settings.save(ignore_permissions=True)
        from beeone_app.company.settings import clear_settings_cache
        clear_settings_cache()
    warehouse = g.insert("Business Unit", code="DEMO-ORD", title="Ордерний склад готової продукції",
        unit_type="warehouse", use_order_scheme=1, order_scheme_from=d.start)
    for i in range(10):
        item = stocked[i % len(stocked)]
        transfer = g.post("Stock Transfer", **at(g, "10:00:00", i % 6 + 3), operation_kind="between_warehouses",
            warehouse_from=d.c.warehouse, warehouse_to=warehouse.name, department=d.c.department,
            inventory=[row(d, item, 20, conversion_factor=1)])
        g.post("Warehouse Receipt Order", **at(g, "11:00:00", i % 6 + 3),
            warehouse=warehouse.name, basis_doctype="Stock Transfer", basis_document=transfer.name,
            responsible=d.staff[3].name, inventory=[row(d, item, 20, conversion_factor=1)])
        party = d.customers[i % 2]
        shipment = g.post("Sales Shipment", **at(g, "12:00:00", i % 6 + 2),
            operation_kind="sale", counterparty=party.name, contract=party.contract, currency=d.currency,
            exchange_rate=1, exchange_multiplicity=1, vat_taxation="taxable", warehouse=warehouse.name,
            department=d.c.department, business_line=d.business_line,
            inventory=[{**d.row(item, 5, item.sell), "stock_owner": "own"}])
        g.post("Warehouse Issue Order", **at(g, "12:30:00", i % 6 + 2),
            warehouse=warehouse.name, basis_document_type="Sales Shipment", basis_document=shipment.name,
            responsible=d.staff[3].name, inventory=[row(d, item, 5, conversion_factor=1)])


def partner(g, title, kind, *, customer=False, supplier=False, **contract):
    """Контрагент із договором заданого виду (комісіонер, комітент, переробник...)."""
    d = g.demo
    doc = g.insert("Counterparty", counterparty_name=title, counterparty_kind="legal_entity", is_group=0,
        is_customer=int(customer), is_supplier=int(supplier),
        is_commission_agent=int(kind == "with_commission_agent"), is_consignor=int(kind == "with_consignor"))
    agreement = g.insert("Counterparty Contract", counterparty=doc.name, organization=d.org, contract_kind=kind,
        contract_date=add_days(d.start, -30), settlement_currency=d.currency, settlement_mode="by_contract", **contract)
    return frappe._dict(name=doc.name, contract=agreement.name)


def partners(kind, count):
    """Контрагенти демо з договором заданого виду (разом із контрагентами обсягу): [(name, contract)]."""
    flag = "is_customer" if kind == "with_customer" else "is_supplier"
    found = []
    for name in frappe.get_all("Counterparty", filters={flag: 1, "is_group": 0}, pluck="name", order_by="creation asc"):
        contract = frappe.db.get_value("Counterparty Contract", {"counterparty": name, "contract_kind": kind}, "name")
        if contract:
            found.append(frappe._dict(name=name, contract=contract))
    return found[:count]


def stocked_items(g, count, qty=60, tag="КОМІСІЯ"):
    """Кілька позицій із вільним залишком на основному складі: окреме надходження."""
    d = g.demo
    items = d.items[10:10 + count]
    supplier = d.suppliers[0]
    g.post("Purchase Receipt", **at(g, "05:00:00"), operation_kind="from_supplier",
        counterparty=supplier.name, contract=supplier.contract, supplier_number=f"ДЕМО-{tag}-1",
        supplier_date=str(add_days(d.today, -3)), currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
        vat_taxation="taxable", warehouse=d.c.warehouse, department=d.c.department,
        inventory=[d.row(item, qty, item.buy) for item in items])
    return items


def commission_and_processing(g):
    d = g.demo
    items = stocked_items(g, 5)
    common = {"currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable"}
    for i, item in enumerate(items):
        agent = partner(g, f"ТОВ «Комісійна торгівля {i + 1}»", "with_commission_agent", customer=True,
            commission_percent=10)
        g.post("Sales Shipment", **at(g, "10:00:00"), operation_kind="commission_transfer",
            counterparty=agent.name, contract=agent.contract, warehouse=d.c.warehouse, department=d.c.department,
            business_line=d.business_line, **common, inventory=[{**d.row(item, 10, item.sell), "stock_owner": "own"}])
        g.post("Commission Agent Report", **at(g, "15:00:00"), counterparty=agent.name,
            contract=agent.contract, period_from=str(add_days(d.today, -5)), period_to=str(add_days(d.today, -1)), department=d.c.department,
            business_line=d.business_line, commission_percent=10, responsible=d.staff[1].name, **common,
            inventory=[{**d.row(item, 4, item.sell), "row_commission_percent": 10, "row_commission_amount": 0}])


def tolling(g):
    """Давальницька переробка з обох боків: передача сировини переробнику (ВН-6, 206) і звіт переробника; прийом
    сировини замовника (ПН-6, 022) і звіт давальцю."""
    d = g.demo
    common = {"currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "not_taxable"}
    exempt = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    raw, product = stocked_items(g, 2, qty=60, tag="ПЕРЕРОБКА")

    def line(item, qty, price=0):
        return {**row(d, item, qty), "conversion_factor": 1, "price": price, "amount": qty * price, "vat_rate": exempt,
            "vat_amount": 0, "total": qty * price, "stock_owner": "own"}

    processor = partner(g, "ТОВ «Переробник Мед-Пак»", "other", customer=True, supplier=True)
    unit = g.insert("Business Unit", code="DEMO-PROC", title="Склад переробника (давальницька сировина)", unit_type="warehouse")
    g.post("Sales Shipment", **at(g, "11:00:00", 1), operation_kind="processing_transfer", counterparty=processor.name,
        contract=processor.contract, warehouse=d.c.warehouse, processor_warehouse=unit.name,
        department=d.c.department, business_line=d.business_line, **common, inventory=[line(raw, 40)])
    g.post("Processor Report", **at(g, "15:00:00", 1), reflect_in_ledger=1, reflect_in_management=1,
        counterparty=processor.name, contract=processor.contract, processor_warehouse=unit.name,
        warehouse=d.c.warehouse, processing_fee=1000, vat_rate=d.vat, vat_amount=200,
        materials_used=[{"item": raw.name, "quantity": 30, "uom_doctype": "UOM", "uom": raw.uom}],
        products=[{"item": product.name, "quantity": 25, "uom_doctype": "UOM", "uom": product.uom, "distribution_base": 1}])

    customer = partner(g, "ТОВ «Замовник-давалець»", "other", customer=True, supplier=True)
    given = frappe._dict(name=g.insert("Item", item_name="Давальницький віск", item_type="stock", stock_uom=raw.uom,
        vat_rate=d.vat).name, uom=raw.uom)
    g.post("Purchase Receipt", **at(g, "11:30:00", 1), operation_kind="processing_receipt", counterparty=customer.name,
        contract=customer.contract, supplier_number="ДЕМО-ДАВ-1", supplier_date=str(add_days(d.today, -1)),
        warehouse=d.c.warehouse, department=d.c.department, **common, inventory=[{**line(given, 50, 40), "stock_owner": "own"}])
    g.post("Toller Report", **at(g, "16:00:00", 1), reflect_in_ledger=1, reflect_in_management=1,
        counterparty=customer.name, contract=customer.contract, warehouse=d.c.warehouse,
        service_item=frappe.db.get_value("Item", {"item_type": "service"}, "name"), processing_fee=1500, vat_rate=d.vat,
        vat_amount=300, business_line=d.business_line,
        materials_used=[{"item": given.name, "quantity": 35, "uom_doctype": "UOM", "uom": given.uom}],
        products=[{"item": product.name, "quantity": 30, "uom_doctype": "UOM", "uom": product.uom}])


def consignment_and_processing(g):
    d = g.demo
    common = {"currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable"}
    for i in range(5):
        item = frappe._dict(name=g.insert("Item", item_name=f"Комісійний товар від комітента {i + 1}", item_type="stock",
            stock_uom=d.items[0].uom, vat_rate=d.vat).name, uom=d.items[0].uom, sell=300, buy=200)
        principal = partner(g, f"ТОВ «Комітент {i + 1}»", "with_consignor", supplier=True, commission_percent=12)
        g.post("Purchase Receipt", **at(g, "10:00:00", 2), operation_kind="commission_receipt",
            counterparty=principal.name, contract=principal.contract, supplier_number=f"ДЕМО-КОМ-{i + 1}",
            supplier_date=str(add_days(d.today, -3)), warehouse=d.c.warehouse, department=d.c.department, **common,
            inventory=[d.row(item, 20, 300)])
        g.post("Consignor Report", **at(g, "16:00:00"), counterparty=principal.name,
            contract=principal.contract, period_from=str(add_days(d.today, -2)), period_to=str(add_days(d.today, -1)), department=d.c.department,
            commission_percent=12, responsible=d.staff[1].name, **common,
            inventory=[{**d.row(item, 8, 300), "row_commission_percent": 12, "row_commission_amount": 0}])


def settlements(g):
    d = g.demo
    common = {"currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable"}
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
    base = stocked_items(g, 5, 100, "РОЗРАХУНКИ")
    # Списання дебіторської заборгованості покупців (невеликі суми боргу за відвантаженнями)
    for i, customer in enumerate(partners("with_customer", 5)):
        g.post("Sales Shipment", **at(g, "08:30:00"), operation_kind="sale",
            counterparty=customer.name, contract=customer.contract, warehouse=d.c.warehouse,
            department=d.c.department, business_line=d.business_line, **common,
            inventory=[{**d.row(base[i], 1, base[i].sell), "stock_owner": "own"}])
        g.post("Debt Adjustment", **at(g, "12:00:00"), operation_kind="write_off_receivable",
            counterparty=customer.name, income_expense_item=expense, business_line=d.business_line,
            reason="Безнадійна заборгованість, строк позовної давності", responsible=d.staff[0].name,
            debts=[{"ledger_kind": "customer", "contract": customer.contract, "settlement_type": "debt",
                "settlement_amount": 10 + i, "amount": 10 + i}])
    # Тара: приймання разом із товаром і передача покупцям із таблицею «Тара»; повернення в обидва боки
    for i in range(5):
        pack = g.insert("Item", item_name=f"Скляна банка 0,5 л (обігова тара) {i + 1}", item_type="stock",
            stock_uom=d.items[0].uom, vat_rate=d.vat, is_returnable_packaging=1).name
        supplier, customer = d.suppliers[i % 2], d.customers[i % 2]
        deposit = {"item": pack, "quantity": 20, "price": 10, "amount": 200}
        g.post("Purchase Receipt", **at(g, "08:00:00", 2), operation_kind="from_supplier",
            counterparty=supplier.name, contract=supplier.contract, supplier_number=f"ДЕМО-ТАРА-{i + 1}",
            supplier_date=str(add_days(d.today, -3)), warehouse=d.c.warehouse, department=d.c.department, **common,
            inventory=[d.row(base[i], 5, base[i].buy), d.row(frappe._dict(name=pack, uom=d.items[0].uom), 100, 10)],
            packaging=[deposit])
        g.post("Sales Shipment", **at(g, "09:00:00"), operation_kind="sale", counterparty=customer.name,
            contract=customer.contract, warehouse=d.c.warehouse, department=d.c.department,
            business_line=d.business_line, **common,
            inventory=[{**d.row(base[i], 2, base[i].sell), "stock_owner": "own"}],
            packaging=[{"item": pack, "quantity": 40, "price": 10, "amount": 400}])
        g.post("Packaging Return", **at(g, "10:00:00"), operation_kind="from_customer",
            counterparty=customer.name, contract=customer.contract, warehouse=d.c.warehouse,
            packaging=[{"item": pack, "quantity": 15}])
        g.post("Packaging Return", **at(g, "11:00:00"), operation_kind="to_supplier",
            counterparty=supplier.name, contract=supplier.contract, warehouse=d.c.warehouse,
            packaging=[{"item": pack, "quantity": 10}])

    # Взаємозалік зустрічних вимог: контрагент і покупець, і постачальник
    for i in range(5):
        both = g.insert("Counterparty", counterparty_name=f"ТОВ «Партнер-взаємозалік {i + 1}»",
            counterparty_kind="legal_entity", is_group=0, is_customer=1, is_supplier=1)
        sales_contract = g.insert("Counterparty Contract", counterparty=both.name, organization=d.org,
            contract_kind="with_customer", contract_date=add_days(d.start, -30), settlement_currency=d.currency,
            settlement_mode="by_contract").name
        purchase_contract = g.insert("Counterparty Contract", counterparty=both.name, organization=d.org,
            contract_kind="with_supplier", contract_date=add_days(d.start, -30), settlement_currency=d.currency,
            settlement_mode="by_contract").name
        g.post("Purchase Receipt", **at(g, "08:00:00", 3), operation_kind="from_supplier", counterparty=both.name,
            contract=purchase_contract, supplier_number=f"ДЕМО-ЗАЛІК-{i + 1}", supplier_date=str(add_days(d.today, -4)),
            warehouse=d.c.warehouse, department=d.c.department, **common, inventory=[d.row(base[i], 10, 100)])
        g.post("Sales Shipment", **at(g, "09:00:00", 2), operation_kind="sale", counterparty=both.name,
            contract=sales_contract, warehouse=d.c.warehouse, department=d.c.department,
            business_line=d.business_line, **common,
            inventory=[{**d.row(base[i], 2, base[i].sell), "stock_owner": "own"}])
        g.post("Debt Offset", **at(g, "12:00:00"), operation_kind="counter_claims", counterparty=both.name,
            responsible=d.staff[0].name,
            customer_debts=[{"contract": sales_contract, "settlement_type": "debt", "settlement_amount": 100}],
            supplier_debts=[{"contract": purchase_contract, "settlement_type": "debt", "settlement_amount": 100}])


def finance_documents(g):
    from beeone_app.company.first_run import _demo_tax_id
    d = g.demo
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
    for i in range(5):
        founder = g.insert("Counterparty", counterparty_name=f"Засновник {i + 1}", counterparty_kind="individual", is_group=0,
            is_other_party=1, itn=_demo_tax_id(100 + i))
        g.insert("Counterparty Contract", counterparty=founder.name, organization=d.org, contract_kind="other",
            contract_date=add_days(d.start, -30), settlement_currency=d.currency, settlement_mode="by_contract",
            contract_name=f"Договір про участь у товаристві {i + 1}")
        g.post("Dividend Accrual", **at(g, "10:00:00", i + 1), decision=f"Протокол загальних зборів № {i + 1}",
            founders=[{"founder": founder.name, "amount": 10000 + i * 2500, "pit_rate": 9, "military_levy_rate": 5}])
    # Резерви — щомісяця від початку обліку до поточного місяця включно (інакше експрес-перевірка: «Не нараховано»; К0
    # закриття місяця теж). Резерв нараховується лише на останній день місяця, тож нарахування поточного місяця датоване
    # його останнім днем. Місяці до початку обліку не нараховуються: бухоблік у них не ведеться.
    from beeone_app.company import policy
    from beeone_app.ledger import provisions

    # «Резерв сумнівних боргів не ведеться» без ознаки політики: налаштування резервів уже є, тож політика демо теж створює
    # резерв (НП(С)БО 10 п. 8). Запис змінює лише ознаку: документи зміни облікової політики демо не потребує, а `save`
    # заборонений, коли від останнього запису залежать проведені документи.
    frappe.db.set_value("Accounting Policy", {"organization": d.org}, "create_bad_debt_reserve", 1, update_modified=False)
    policy.clear_cache()
    month, current = get_first_day(g.begin), get_first_day(d.today)
    for i in range(24):
        if month > current:
            break
        last_day = get_last_day(month)
        customer = d.customers[i % 2]
        header = {**at(g, "23:00:00"), "posting_date": str(last_day)}
        g.post("Provision Accrual", **header, operation_kind="vacation",
            rows=[{"counterparty": customer.name, "contract": customer.contract, "income_expense_item": expense,
                "expense_account": frappe.db.get_value("Ledger Account", {"code": "92"}, "name"),
                "department": d.c.department, "base_amount": 10000 + i * 1000, "percent": 10, "amount": 1000 + i * 100}])
        # Резерв сумнівних боргів — за класифікацією простроченої дебіторки на кінець місяця (налаштування в `rare.py`)
        debts = provisions.doubtful_rows(d.org, last_day)
        if debts:
            g.post("Provision Accrual", **header, operation_kind="doubtful_debts", rows=debts)
        month = add_months(month, 1)
    # Інвентаризація резерву відпусток — станом на 31 грудня: проєкт до кінця року
    g.insert("Vacation Reserve Inventory", organization=d.org, posting_date=f"{d.today.year}-12-31",
        posting_time="23:00:00", reflect_in_ledger=1, ssc_rate=22,
        rows=[{"employee": e.name, "unused_days": 10 + i, "average_daily_pay": 900 + i * 20}
            for i, e in enumerate(d.staff[:6])])
    for i, employee in enumerate(d.staff[:5]):
        g.insert("Indexation Base Change", **at(g, "13:00:00", i + 1),
            positions=[{"change_date": add_days(d.today, -i - 1), "department": employee.department,
                "position": employee.position}])


def loans_and_leases(g):
    d = g.demo
    interest = frappe.db.get_value("Income Expense Item", {"predefined_id": "loan_interest"})
    loans = frappe.get_all("Loan", pluck="name", limit_page_length=5)
    for i, loan in enumerate(loans):
        g.post("Loan Interest Accrual", **month_end_header(g, i % 3 + 1), reflect_in_ledger=1, reflect_in_management=1,
            income_expense_item=interest, business_line=d.business_line,
            loans=[{"loan": loan, "amount_currency": 1000 + i * 100}])
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
    first = get_first_day(add_months(d.today, -3))
    for i in range(5):
        asset = g.insert("Fixed Asset", title=f"Обладнання у фінансовій оренді {i + 1}", inventory_number=f"ДЕМО-ФО-{i + 1:03}",
            asset_group="machinery", depreciation_method="straight_line", useful_life_months=60, asset_state="not_accepted")
        party = d.suppliers[i % 2]
        contract = g.insert("Counterparty Contract", counterparty=party.name, organization=d.org, contract_kind="other",
            contract_date=add_days(first, -10), settlement_currency=d.currency, settlement_mode="by_contract",
            contract_name=f"Фінансова оренда обладнання {i + 1}")
        lease = g.insert("Lease Agreement", title=f"Фінансова оренда обладнання {i + 1}", organization=d.org,
            lease_kind="finance", counterparty=party.name, contract=contract.name, object_name=asset.title,
            asset=asset.name, start_date=first, end_date=add_months(first, 12), vat_rate=d.vat, department=d.c.department,
            fair_value=60000 + i * 10000, discount_rate=12,
            schedule=[{"payment_date": get_last_day(add_months(first, month)), "amount": 5500 + i * 800}
                for month in range(12)])
        g.post("Leased Asset Receipt", **{**at(g, "09:00:00", 10 + i)}, lease=lease.name, operation_kind="finance",
            amount=60000 + i * 10000, reflect_in_ledger=1, reflect_in_management=1)
        for back in (3, 2, 1):
            g.post("Lease Interest Accrual", **month_end_header(g, back), reflect_in_ledger=1,
                reflect_in_management=1, lease=lease.name, schedule_date=get_last_day(add_months(d.today, -back)),
                amount=500 + i * 50 - back * 10, income_expense_item=interest, business_line=d.business_line)


def purchase_extras(g):
    d = g.demo
    common = {"currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable"}
    service = frappe.db.get_value("Item", {"item_type": "service"}, "name")
    service_uom = frappe.db.get_value("Item", service, "stock_uom")
    carrier = d.suppliers[1]
    receipts = frappe.get_all("Purchase Receipt", filters={"organization": d.org, "docstatus": 1, "operation_kind": "from_supplier"},
        pluck="name", order_by="posting_date asc, posting_time asc, name asc", limit_page_length=10)
    # Платники ПДВ: ІПН постачальників потрібен для податкового кредиту за отриманими ПН (T-2848: за всіма надходженнями)
    all_receipts = frappe.get_all("Purchase Receipt", filters={"organization": d.org, "docstatus": 1, "operation_kind": "from_supplier",
        "vat_taxation": "taxable"}, pluck="name", order_by="posting_date asc, posting_time asc, name asc", limit_page_length=0)
    for supplier in sorted({frappe.db.get_value("Purchase Receipt", n, "counterparty") for n in all_receipts}):
        doc = frappe.get_doc("Counterparty", supplier)
        if not doc.itn:
            doc.itn = f"90{supplier[-10:]}"
            doc.save(ignore_permissions=True)
    for i, name in enumerate(receipts):
        receipt = frappe.get_doc("Purchase Receipt", name)
        line = receipt.inventory[0]
        base = float(line.amount)
        cost = 100 + i * 10
        g.post("Landed Cost", **at(g, "14:00:00", 1), counterparty=carrier.name, contract=carrier.contract,
            supplier_number=f"ДЕМО-ДОСТАВКА-{i + 1}", supplier_date=str(add_days(d.today, -2)),
            distribution_method="by_amount", department=d.c.department, **common,
            costs=[{"item": service, "cost_kind": "delivery", "qty": 1, "uom_doctype": "UOM", "uom": service_uom,
                "price": cost, "amount": cost, "vat_rate": d.vat, "vat_amount": round(cost * 0.2, 2),
                "total": round(cost * 1.2, 2)}],
            allocation=[{"receipt": name, "receipt_row": 1, "item": line.item, "qty": line.qty, "base_amount": base,
                "allocated_amount": cost}])
    # Імпорт: нерезидент-постачальник, митниця та митна декларація до надходжень
    customs = partner(g, "Київська митниця (демо)", "other", supplier=True)
    for i, name in enumerate(receipts[:5]):
        receipt = frappe.get_doc("Purchase Receipt", name)
        line = receipt.inventory[0]
        g.post("Customs Import Declaration", **at(g, "15:00:00", 1), reflect_in_ledger=1, reflect_in_management=1,
            declaration_number=f"UA100/2026/{i + 1:06}", supplier=receipt.counterparty, customs=customs.name,
            customs_contract=customs.contract,
            goods=[{"purchase_receipt": name, "item": line.item, "warehouse": d.c.warehouse, "quantity": line.qty,
                "customs_code": "0409000000", "customs_value": float(line.amount), "duty_rate": 10,
                "duty_amount": round(float(line.amount) * 0.1, 2), "vat_rate": d.vat,
                "vat_amount": round(float(line.amount) * 0.22, 2)}])
    # Податкові накладні постачальників (отримані): реєстрація права на податковий кредит. Отримано за більшістю надходжень:
    # кожне восьме лишається без ПН (постачальник ще не зареєстрував), тому непідтверджений кредит (6442) — лише частка
    issued = 0
    for i, name in enumerate(all_receipts):
        if i % 8 == 7:
            continue
        receipt = frappe.get_doc("Purchase Receipt", name)
        base = round(sum(float(row.amount or 0) for row in receipt.inventory), 2)
        date = str(receipt.posting_date)
        frappe.db.savepoint("incoming_tax_invoice")
        try:
            g.post("Incoming Tax Invoice", organization=d.org, posting_date=date, posting_time="16:00:00", operation_kind="invoice",
                counterparty=receipt.counterparty, contract=receipt.contract,
                supplier_invoice_number=f"ДЕМО-ПН-{i + 1}", supplier_invoice_date=date,
                erpn_reg_number=f"{9000000 + i}", erpn_reg_date=date,
                purchase_document_type="Purchase Receipt", purchase_document=name, credit_kind="full",
                currency=d.currency, exchange_rate=1,
                items=[{"item_description": "Продукція пасіки за накладною " + name, "vat_rate": d.vat,
                    "base": base, "vat_amount": round(base * 0.2, 2)}])
            issued += 1
        except frappe.ValidationError as error:
            frappe.db.rollback(save_point="incoming_tax_invoice")
            print(f"Демо: вхідну ПН за {name} не створено: {error}", flush=True)
    print(f"Демо: вхідні ПН — {issued} з {len(all_receipts)} надходжень", flush=True)


def vat_documents(g):
    d = g.demo
    drafts = frappe.get_all("Tax Invoice", filters={"organization": d.org, "docstatus": 0}, pluck="name",
        order_by="creation asc", limit_page_length=5)
    for i, name in enumerate(drafts):
        invoice = frappe.get_doc("Tax Invoice", name)
        invoice.submit()
        g.posted.append({"doctype": "Tax Invoice", "name": name})
        # Стан ЄРПН імітується в даних демо: підписання й відправлення не виконуються, номер синтетичний.
        invoice.db_set({"erpn_status": "registered", "erpn_reg_number": f"{9100000 + i}",
            "erpn_reg_date": invoice.invoice_date}, update_modified=False)
        row = invoice.items[0]
        g.post("Tax Invoice Adjustment", **at(g, "17:00:00", 1), operation_kind="decrease",
            counterparty=invoice.counterparty, contract=invoice.contract, tax_invoice=name,
            adjustment_date=add_days(d.today, -1), adjustment_reason="price_change",
            base_document_type=invoice.base_document_type, base_document=invoice.base_document, erpn_status="not_registered",
            currency=d.currency, exchange_rate=1,
            items=[{"invoice_row": 1, "item_description": row.item_description or "Продукція пасіки",
                "qty_before": row.qty, "qty_after": row.qty, "price_before": row.price,
                "price_after": round(float(row.price) * 0.95, 2), "vat_rate": row.vat_rate,
                "delta_base": -round(float(row.qty) * float(row.price) * 0.05, 2),
                "delta_vat": -round(float(row.qty) * float(row.price) * 0.01, 2)}])


def workwear(g):
    d = g.demo
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "workwear"}) or frappe.db.get_value(
        "Income Expense Item", {"predefined_id": "payroll"})
    wear = frappe.get_all("Item", filters={"item_name": ["like", "Рукавички пасічника%"]}, pluck="name",
        order_by="creation asc", limit_page_length=5)
    for i, item in enumerate(wear):
        employee = d.staff[(i + 5) % len(d.staff)]
        uom = frappe.db.get_value("Item", item, "stock_uom")
        common = {"warehouse": d.c.warehouse, "recipient_type": "employee", "employee": employee.name,
            "department": d.c.department, "reflect_in_ledger": 1, "reflect_in_management": 1}
        g.post("Special Wear Issue", **at(g, "09:00:00", 3), writeoff_method="at_once", income_expense_item=expense,
            business_line=d.business_line, **common,
            items=[{"item": item, "quantity": 2, "uom": uom, "cost": 80, "expensed": 80}])
        g.post("Special Wear Return", **at(g, "10:00:00", 2), warehouse=d.c.warehouse, employee=employee.name,
            reflect_in_ledger=1, reflect_in_management=1,
            items=[{"item": item, "quantity": 1}])
        g.post("Special Wear Writeoff", **at(g, "11:00:00", 1), employee=employee.name,
            business_line=d.business_line, reflect_in_ledger=1, reflect_in_management=1,
            items=[{"item": item, "quantity": 1}])
    g.post("Special Wear Monthly Writeoff", **month_end_header(g, 1), reflect_in_ledger=1, reflect_in_management=1)


def payroll_misc(g):
    d = g.demo
    # Відомості на виплату нарахованої зарплати: дата після нарахування, тож борг перед працівниками є
    debts = dict(frappe.db.sql("""select employee, sum(amount) from "tabPayroll Settlements" group by employee"""))
    today = str(d.today)
    for i in range(5):
        staff = d.staff[i * 2: i * 2 + 2]
        if not staff or not all(debts.get(e.name) for e in staff):
            continue
        statement = g.insert("Payroll Statement", organization=d.org, posting_date=today, posting_time="23:00:00",
            pay_period=d.start, statement_kind="wages", payout_method="cash", cash_account_type="Cash Box",
            cash_account=d.c.cash_box, state="draft", funding_source="bank",
            cash_received_date=add_days(d.today, -14),
            cash_work_schedule=frappe.db.get_value("Work Schedule", {"schedule_type": "five_day"}, "name"),
            employees=[{"employee": e.name, "amount": round(float(debts[e.name]) * 0.3, 2)} for e in staff])
        statement.approve()
        if i < 3:
            g.post("Payroll Deposit", organization=d.org, posting_date=today, posting_time="23:30:00",
                payroll_statement=statement.name, pay_period=statement.pay_period,
                employees=[{"employee": e.name, "amount": round(float(debts[e.name]) * 0.1, 2)} for e in staff])


def other_documents(g):
    d = g.demo
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"})
    # Звіт про використання коштів: витрати підзвітної особи
    for i, employee in enumerate(d.staff[:5]):
        g.post("Expense Report", **at(g, "20:00:00", 1), advance_holder=employee.name, department=d.c.department,
            currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
            expenses=[{"description": f"Господарські витрати пасіки {i + 1}", "income_expense_item": expense,
                "business_line": d.business_line, "amount": 500 + i * 50, "vat_rate": d.vat,
                "vat_amount": round((500 + i * 50) * 0.2, 2), "total": round((500 + i * 50) * 1.2, 2)}])


def management_and_opening(g):
    d = g.demo
    pairs = (("50.2", "50.1"), ("50.1", "50.2"), ("50.2", "50.1"), ("50.1", "50.2"), ("50.2", "50.1"))
    for i, (debit, credit) in enumerate(pairs):
        g.post("Manual Operation", **at(g, "21:00:00", i + 1), content="Управлінське коригування за рішенням керівника",
            entries=[{"debit_account": debit, "credit_account": credit, "amount": 1000 + i * 250, "currency": d.currency}])
    # Початкові залишки склад і каса, дата до початку обліку
    first = add_days(get_first_day(add_months(d.today, -3)), -1)
    unit = g.insert("Business Unit", code="DEMO-OPEN", title="Склад із початковими залишками", unit_type="warehouse")
    g.post("Opening Balance Entry", posting_date=first, posting_time="08:00:00", operation_kind="inventory",
        organization=d.org, business_unit=unit.name, responsible=d.staff[3].name,
        inventory=[{"item": item.name, "qty": 10, "uom_doctype": "UOM", "uom": item.uom, "conversion_factor": 1,
            "price": item.buy, "amount": item.buy * 10} for item in d.items[:5]])
    base = {"posting_date": first, "organization": d.org}
    g.post("Opening Balance Entry", **base, posting_time="08:10:00", operation_kind="cash",
        cash=[{"cash_type": "cash", "cash_box": d.c.cash_box, "currency": d.currency, "exchange_rate": 1,
            "exchange_multiplicity": 1, "amount": 5000, "amount_accounting": 5000}])
    g.post("Opening Balance Entry", **base, posting_time="08:20:00", operation_kind="customer_settlements",
        customer_settlements=[{"counterparty": c.name, "contract": c.contract, "settlement_type": "debt",
            "currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
            "amount": 1000 + i * 100, "amount_currency": 1000 + i * 100}
            for i, c in enumerate(d.customers[:5])])
    g.post("Opening Balance Entry", **base, posting_time="08:30:00", operation_kind="supplier_settlements",
        supplier_settlements=[{"counterparty": s.name, "contract": s.contract, "settlement_type": "debt",
            "currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
            "amount": 2000 + i * 100, "amount_currency": 2000 + i * 100}
            for i, s in enumerate(d.suppliers[:5])])
    capital_from_opening_balances(g, g.begin)


def capital_from_opening_balances(g, date):
    """Власний капітал як різниця на 000: фіксується бухгалтерською операцією Дт 000 Кт 401 (docs введення залишків)."""
    from beeone_app.ledger.queries import balance

    d = g.demo
    total = sum(row["amount"] for row in balance(d.org, ["000"], d.today))
    if not flt(total, 2):
        return
    entry = {"account_dr": "000", "account_cr": "401", "amount": abs(total), "content": "Власний капітал за початковими залишками"}
    if total > 0:
        entry.update(account_dr="401", account_cr="000")
    g.post("Ledger Operation", posting_date=date, posting_time="09:00:00", organization=d.org,
        operation_content="Власний капітал за початковими залишками", entries=[entry])


def reporting(g):
    d = g.demo
    # «ЄСВ за себе» only for a sole proprietor (T-2883): the company of this demo has none; the FOP demo makes its own
    kinds = frappe.get_all("Report Kind", pluck="name", order_by="name asc", limit_page_length=8)
    for i, kind in enumerate(kinds):
        first = get_first_day(add_months(d.today, -(i % 3 + 1)))
        g.insert("Regulated Report", organization=d.org, posting_date=d.today, report_kind=kind,
            periodicity="month", period_from=first, period_to=get_last_day(first), report_type="original",
            status=("draft", "filled", "checked")[i % 3], responsible=d.staff[2].name, signer=d.staff[0].name)


def retail_documents(g):
    """Роздріб: повернення за фіскальними чеками, службові внесення/видачі, звіт про роздрібні продажі."""
    d = g.demo
    register = frappe.get_all("POS Register", filters={"organization": d.org}, pluck="name", limit_page_length=1)[0]
    reg = frappe.get_doc("POS Register", register)
    shift = frappe.get_all("POS Shift", filters={"pos_register": register}, pluck="name", limit_page_length=1)[0]
    cashier = reg.cashiers[0].user
    receipts = frappe.get_all("POS Receipt", filters={"pos_register": register, "docstatus": 1},
        pluck="name", order_by="creation asc", limit_page_length=3)
    for name in receipts:
        receipt = frappe.get_doc("POS Receipt", name)
        line = receipt.inventory[0]
        g.post("POS Return", posting_date=str(d.today), posting_time="23:00:00", receipt_uid=f"RET-{name}",
            receipt=name, organization=d.org, pos_register=register, shift=shift, warehouse=receipt.warehouse,
            cashier=cashier, reason="Покупець змінив рішення", receipt_status="draft", counterparty=receipt.counterparty,
            contract=receipt.contract, currency=receipt.currency, fiscal_mode="online",
            inventory=[{"receipt_row": 1, "item": line.item, "qty": 1, "uom": line.uom, "price": line.price,
                "amount": line.amount, "vat_rate": line.vat_rate, "vat_amount": line.vat_amount, "total": line.total}],
            payments=[{"payment_kind": "cash", "amount": line.total}])
    for i, kind in enumerate(("service_in", "service_out", "service_in", "service_out")):
        g.post("POS Cash Movement", posting_date=str(d.today), posting_time=f"23:{10 + i}:00", operation_kind=kind,
            organization=d.org, pos_register=register, shift=shift, cash_box=d.c.cash_box,
            counterparty_kind="cash_box", amount=200 + i * 50, currency=d.currency, cashier=cashier,
            receipt_status="draft")
    # Неавтоматизована торгова точка: звіт про роздрібні продажі замість чеків
    price = reg.price_type
    store = g.insert("Business Unit", code="DEMO-KSK", title="Кіоск на ярмарку", unit_type="retail_store",
        retail_point_kind="non_automated", retail_price_type=price)
    supplier = d.suppliers[0]
    items = d.items[:5]
    g.post("Purchase Receipt", **at(g, "08:00:00", 3), operation_kind="from_supplier", counterparty=supplier.name,
        contract=supplier.contract, supplier_number="ДЕМО-КІОСК-1", supplier_date=str(add_days(d.today, -4)),
        currency=d.currency, exchange_rate=1, exchange_multiplicity=1, vat_taxation="taxable", warehouse=store.name,
        department=d.c.department, inventory=[d.row(item, 20, item.buy) for item in items])
    for i in range(5):
        item = items[i]
        total = round(item.sell * 1.2, 2) * 3
        g.post("Retail Sales Report Doc", **at(g, "20:00:00", 2 - i % 2), operation_kind="non_automated",
            store=store.name, warehouse=store.name, period_from=str(add_days(d.today, -3)),
            period_to=str(add_days(d.today, -1)), counterparty=reg.retail_customer, contract=reg.retail_contract,
            price_type=price, vat_taxation="taxable", business_line=d.business_line, cash_box=d.c.cash_box,
            inventory=[{"item": item.name, "qty": 3, "uom": item.uom, "price": round(item.sell * 1.2, 2),
                "amount": round(total / 1.2, 2), "vat_rate": d.vat, "vat_amount": round(total - total / 1.2, 2),
                "total": total}])


def material_allocation(g):
    """Витрати на виробниче замовлення накопичуються в НЗВ, потім розподіляються на продукцію."""
    d = g.demo
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
    for i, order in enumerate(frappe.get_all("Production Order", filters={"organization": d.org, "docstatus": 1},
            pluck="name", order_by="creation asc", limit_page_length=5)):
        party = d.suppliers[i % 2]
        g.post("Other Expenses", **at(g, "08:30:00", 2), counterparty=party.name, contract=party.contract,
            supplier_doc_number=f"ДЕМО-ВИР-{i + 1}", supplier_doc_date=str(add_days(d.today, -3)), currency=d.currency,
            exchange_rate=1, exchange_multiplicity=1, department=d.c.department,
            expenses=[{"income_expense_item": expense, "description": "Послуги з виготовлення подарункового набору",
                "business_line": d.business_line, "department": d.c.department, "production_order": order,
                "amount": 600, "vat_rate": d.vat, "vat_amount": 120, "total": 720}])
        products = frappe.get_doc("Production Order", order).products
        g.post("Material Allocation", **at(g, "19:00:00", 1), production_order=order, department=d.c.department,
            costs=[{"cost_element": "other", "amount": 500, "balance": 600}],
            products=[{"item": products[0].item, "qty": products[0].qty, "share_percent": 100}])


def register_demonstrations(g):
    """Документи, що наповнюють регістри: закриття місяців, курси, серійні номери, табель, оплата податків."""
    d = g.demo
    # Закриття місяців: проводиться лише найстаріше (скасування закритих місяців — від пізнішого до раннього,
    # а скидання демо скасовує за порядком створення); решта лишається чернетками
    for doctype in ("Month Closing", "Ledger Period Closing"):
        field = "period_month" if doctype == "Month Closing" else "period"
        for doc in frappe.get_all(doctype, filters={"organization": d.org, "docstatus": 0}, fields=["name", field],
                order_by=f"{field} asc"):
            if getdate(doc[field]) < get_first_day(d.today):
                frappe.get_doc(doctype, doc.name).submit()
                g.posted.append({"doctype": doctype, "name": doc.name})
                break
    # Серійні номери: надходження серійної техніки з введеними номерами
    supplier = d.suppliers[0]
    serial_items = frappe.get_all("Item", filters={"use_serial_numbers": 1, "item_type": "stock"}, fields=["name", "stock_uom"],
        order_by="creation asc", limit_page_length=5)
    for i, item in enumerate(serial_items):
        qty = 3
        g.post("Purchase Receipt", **at(g, "07:00:00", 4), operation_kind="from_supplier", counterparty=supplier.name,
            contract=supplier.contract, supplier_number=f"ДЕМО-СЕРІЙНІ-{i + 1}", supplier_date=str(add_days(d.today, -5)),
            currency=d.currency, exchange_rate=1, exchange_multiplicity=1, vat_taxation="taxable",
            warehouse=d.c.warehouse, department=d.c.department,
            counterparty_price_type=frappe.db.get_value("Counterparty Price Type", {"counterparty": supplier.name}, "name"),
            register_supplier_prices=1,
            inventory=[d.row(frappe._dict(name=item.name, uom=item.stock_uom), qty, 4000 + i * 500)],
            serial_numbers=[{"inventory_row": 1, "serial_text": f"DEMO-RC-{i + 1}-{n + 1:03}"} for n in range(qty)])
    # Табель і відрядна робота: проведення чернеток
    for doctype in ("Time Sheet Entry", "Piecework Order"):
        for name in frappe.get_all(doctype, filters={"organization": d.org, "docstatus": 0} if doctype == "Time Sheet Entry"
                else {"docstatus": 0}, pluck="name", order_by="creation asc", limit_page_length=10):
            frappe.get_doc(doctype, name).submit()
            g.posted.append({"doctype": doctype, "name": name})
    # Замовлення-наряди на послуги: виконавці та ресурси (завантаження ресурсів)
    service = frappe.db.get_value("Item", {"item_type": "service"}, "name")
    service_uom = frappe.db.get_value("Item", service, "stock_uom")
    resources = frappe.get_all("Enterprise Resource", pluck="name", order_by="creation asc", limit_page_length=5)
    state = frappe.db.get_value("Customer Order State", {"state_group": "open"}, "name")
    for i in range(10):
        customer = d.customers[i % 2]
        start = f"{add_days(d.today, i + 1)} 09:00:00"
        end = f"{add_days(d.today, i + 1)} 12:00:00"
        g.post("Customer Order", **at(g, "11:00:00", 1), operation_kind="work_order", counterparty=customer.name,
            contract=customer.contract, currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
            vat_taxation="taxable", department=d.c.department, order_state=state, default_performer=d.staff[i % 6].name,
            work_start=start, work_end=end, work_object=f"Замовлення покупця {i + 1}: подарункові набори",
            comment="Демо: наряд на фасування й пакування замовлення",
            works=[{"item": service, "qty": 3, "uom_doctype": "UOM", "uom": service_uom, "conversion_factor": 1,
                "price": 200, "amount": 600, "vat_rate": d.vat, "vat_amount": 120, "total": 720, "duration_hours": 3,
                "content": "Фасування меду у подарункове пакування"}],
            performers=[{"employee": d.staff[i % 6].name, "enterprise_resource": resources[i % len(resources)] if resources else None,
                "line_start": start, "line_end": end, "hours": 3}])


def production_payroll(g):
    """Оплата праці виробничого персоналу: Дт 23 Кт 661 (Інструкція № 291), ЄСВ — Дт 23 Кт 651.

    Виробництво оцінює випуск (ВР-2, Кт 23) за собівартістю з оплатою праці за нормативом операцій, а Дт 23 цієї суми дає
    лише нарахування зарплати (docs/бухоблік/проводки-документів.md, ВР-2, рішення T-2846). Без нього 23 мав би кредитове
    сальдо в незакритому місяці (T-3122). Двоє виробничих працівників приймаються з початку місяця; їхня зарплата за місяць
    нараховується окремим документом з рахунком витрат 23 у рядках, а не «залатується» сумою норм (мінімальна зарплата,
    ст. 3-1 Закону про оплату праці, не дозволяє нарахувати менше). ПДФО, військовий збір, ЄСВ документ рахує сам."""
    from beeone_app.company.first_run import _demo_tax_id
    from beeone_app.payroll.accrual_calc import recalc_deductions
    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal import SALARY_KIND

    d = g.demo
    schedule = frappe.db.get_value("Work Schedule", {}, "name", order_by="name")
    expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
    account = frappe.db.get_value("Ledger Account", {"code": "23"}, "name")
    workers = []
    for i, (last_name, salary) in enumerate((("Складальник", 14000), ("Пакувальник", 11000))):
        person = g.insert("Individual", last_name=last_name, first_name="Іван", middle_name="Петрович", gender="male",
            birth_date="1990-05-10", tax_id=_demo_tax_id(210 + i))
        employee = g.insert("Employee", employee_number=f"{310 + i:04}", individual=person.name, organization=d.org,
            employment_type="main", payout_method="cash")
        g.post("Hire Transfer Dismissal", organization=d.org, posting_date=str(d.start), posting_time="08:30:00",
            operation_kind="hire", employees=[{"employee": employee.name, "effective_date": str(d.start),
                "department": d.c.department, "position": d.staff[0].position, "work_schedule": schedule,
                "employment_type": "main", "salary_amount": salary}])
        workers.append((employee, salary))
    accrual = frappe.get_doc({"doctype": "Payroll Accrual", **at(g, "19:00:00", 0), "pay_period": str(d.start),
        "accruals": [{"employee": employee.name, "earning_kind": SALARY_KIND, "amount": salary,
            "department": d.c.department, "business_line": d.business_line, "income_expense_item": expense,
            "expense_account": account} for employee, salary in workers]})
    recalc_deductions(accrual)
    accrual.insert(ignore_permissions=True)
    accrual.submit()
    g.posted.append({"doctype": "Payroll Accrual", "name": accrual.name})


def people_and_states(g):
    """Кадрові події, виплата зарплати, договори засновників, стани замовлень і виробництва."""
    from beeone_app.company.first_run import _demo_tax_id
    from beeone_app.payroll.doctype.payroll_statement.payroll_statement import make_payout

    d = g.demo
    schedule = frappe.db.get_value("Work Schedule", {}, "name", order_by="name")
    # Виплата зарплати за затвердженими відомостями: готівкою з каси
    for name in frappe.get_all("Payroll Statement", filters={"organization": d.org, "state": "approved"}, pluck="name",
            order_by="creation desc", limit_page_length=2):
        payout = make_payout(name)
        payout.issued_to = "Працівники за відомістю"
        payout.currency, payout.exchange_rate, payout.exchange_multiplicity = d.currency, 1, 1
        payout.insert(ignore_permissions=True)
        payout.submit()
        g.posted.append({"doctype": "Cash Payment", "name": payout.name})
    # Нові працівники: прийняття, переведення, звільнення
    position = d.staff[0].position
    for i in range(3):
        person = g.insert("Individual", last_name=("Тимчасовий", "Сезонний", "Літній")[i], first_name="Василь", middle_name="Сезонович",
            gender="male", birth_date="1995-03-10", tax_id=_demo_tax_id(200 + i))
        employee = g.insert("Employee", employee_number=f"{300 + i:04}", individual=person.name, organization=d.org,
            employment_type="main", payout_method="cash")
        row = {"employee": employee.name, "effective_date": str(add_days(d.today, -8)), "department": d.c.department,
            "position": position, "work_schedule": schedule, "employment_type": "main", "salary_amount": 18000}
        g.post("Hire Transfer Dismissal", **at(g, "09:00:00", 8), operation_kind="hire", employees=[row])
        if i < 2:
            g.post("Hire Transfer Dismissal", **at(g, "09:00:00", 1), operation_kind="dismissal",
                employees=[{**row, "effective_date": str(add_days(d.today, -1)), "dismissal_reason": "За угодою сторін, закінчення сезонних робіт"}])
    # Стани замовлень: за виконанням відвантаженнями (повністю — виконано, частково — у роботі), частина скасована
    states = {group: frappe.db.get_value("Customer Order State", {"state_group": group}, "name")
        for group in ("open", "in_progress", "completed", "canceled")}
    for i, name in enumerate(frappe.get_all("Customer Order", filters={"organization": d.org, "docstatus": 1,
            "operation_kind": "sale"}, pluck="name", order_by="creation asc", limit_page_length=0)):
        order = frappe.get_doc("Customer Order", name)
        ordered = sum(float(r.qty) for r in order.inventory)
        shipped = float(frappe.db.sql(
            """select coalesce(sum(i.qty), 0) from "tabSales Shipment Inventory" i join "tabSales Shipment" s on s.name = i.parent
            where s.docstatus = 1 and s.customer_order = %s""", name)[0][0] or 0)
        group = "completed" if shipped >= ordered else ("in_progress" if shipped > 0 else "open")
        if group == "open" and i % 3 == 0:
            group = "canceled"
        # переходи станів — послідовні: відкрите → у роботі → завершене
        for step in (("in_progress", "completed") if group == "completed" else (group,)):
            if states[step] and order.order_state != states[step]:
                order.order_state = states[step]
                order.save(ignore_permissions=True)
    # Замовлення постачальникам: часткове й повне приймання за замовленням, решта відкриті або скасовані
    purchase_states = {group: frappe.db.get_value("Supplier Order State", {"state_group": group}, "name")
        for group in ("open", "in_progress", "completed", "canceled")}
    for i, name in enumerate(frappe.get_all("Supplier Order", filters={"organization": d.org, "docstatus": 1},
            pluck="name", order_by="creation asc", limit_page_length=0)):
        order = frappe.get_doc("Supplier Order", name)
        line = order.inventory[0]
        group = ("open", "in_progress", "completed", "canceled")[i % 4]
        if group in ("in_progress", "completed"):
            qty = float(line.qty) if group == "completed" else max(1, float(line.qty) // 2)
            item = frappe._dict(name=line.item, uom=line.uom)
            g.post("Purchase Receipt", **at(g, "13:00:00", 3), operation_kind="from_supplier",
                counterparty=order.counterparty, contract=order.contract, supplier_number=f"ДЕМО-ЗАМ-{i + 1}",
                supplier_date=str(add_days(d.today, -4)), warehouse=d.c.warehouse, department=d.c.department,
                supplier_order=name, currency=d.currency, exchange_rate=1, exchange_multiplicity=1,
                vat_taxation="taxable", inventory=[{**d.row(item, qty, float(line.price)), "row_supplier_order": name}])
        for step in (("in_progress", "completed") if group == "completed" else (group,)):
            if purchase_states[step] and order.order_state != purchase_states[step]:
                order.order_state = purchase_states[step]
                order.save(ignore_permissions=True)
    # Відпустки: щорічні основні (оплачувані) з розрахунком середнього заробітку; дати в майбутньому
    for i, employee in enumerate(d.staff[:5]):
        first = add_days(d.today, 60 + i * 10)
        g.post("Vacation", **at(g, "14:00:00", 1), employee=employee.name, vacation_kind="annual_main",
            date_from=first, date_to=add_days(first, 13), responsible=frappe.session.user)
    # Виробництво: два замовлення виконано повністю й завершено, ще три заплановані
    boms = frappe.get_all("Bill of Materials", fields=["name", "item", "uom"], order_by="creation asc", limit_page_length=5)
    for order in frappe.get_all("Production Order", filters={"organization": d.org, "docstatus": 1}, pluck="name",
            order_by="creation asc", limit_page_length=2):
        doc = frappe.get_doc("Production Order", order)
        line = doc.products[0]
        g.post("Production", **at(g, "16:00:00", 1), operation_kind="assembly", production_order=order,
            department=d.c.department, source_warehouse=d.c.warehouse, target_warehouse=d.c.warehouse,
            business_line=d.business_line, labour_source="norms",
            products=[{"item": line.item, "bom": line.bom, "qty": 5, "uom_doctype": "UOM", "uom": line.uom,
                "conversion_factor": 1, "cost_share": 1}],
            materials=[{"product_row": 1, "item": frappe.get_doc("Bill of Materials", line.bom).materials[0].item,
                "qty": 5, "uom_doctype": "UOM", "uom": frappe.get_doc("Bill of Materials", line.bom).materials[0].uom,
                "conversion_factor": 1}])
        doc.reload()
        doc.state = "completed"
        doc.save(ignore_permissions=True)
    for bom in boms[2:5]:
        g.post("Production Order", **at(g, "17:00:00", 1), department=d.c.department, warehouse_output=d.c.warehouse,
            warehouse_materials=d.c.warehouse, start_date=str(add_days(d.today, 3)), finish_date=str(add_days(d.today, 10)),
            business_line=d.business_line, state="planned",
            products=[{"item": bom.item, "bom": bom.name, "qty": 20, "uom_doctype": "UOM", "uom": bom.uom,
                "conversion_factor": 1}])
    # Бюджети: затверджені (з основного сценарію) і чернетки доходів і витрат на наступний період
    scenarios = frappe.get_all("Planning Scenario", pluck="name", order_by="creation asc", limit_page_length=3)
    income = frappe.db.get_value("Income Expense Item", {"predefined_id": "sales_revenue"})
    for i, scenario in enumerate(scenarios):
        first = get_first_day(add_months(d.today, 1))
        g.insert("Budget", **at(g, "18:00:00", 1), budget_kind="income_expense", scenario=scenario, period_from=first,
            period_to=get_last_day(first), state="draft", responsible=d.staff[0].name,
            lines=[{"period": first, "income_expense_item": income, "business_line": d.business_line,
                "department": d.c.department, "amount": 300000 + i * 40000}])
