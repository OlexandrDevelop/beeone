"""Пов'язані сценарії повної демонстраційної бази (T-2785).

Лише звичайний insert/submit: перевірки й рухи залишаються такими самими,
як при введенні користувачем. Жодних запитів до зовнішніх сервісів.
"""

import frappe
from datetime import timedelta

from frappe.utils import add_days, getdate, now_datetime, nowdate

# T-2848: операція раніше за специфікацію, що її використовує (видалення — у зворотному порядку)
# T-2796: видалення йде у зворотному порядку: журнал прийому → ліди → форми й підключення Meta → джерела
CATALOGS = ["Contact Person", "Fixed Asset", "Lead Source", "Lead Stage", "Meta Lead Ads Settings", "Lead Capture Form", "Lead", "Lead Capture Log", "Resource Kind",
    "Work Kind", "Enterprise Resource", "Operation", "Bill of Materials", "Planning Scenario", "Driver", "Vehicle", "Discount Type", "Discount Card Type", "Discount Card", "Item Barcode", "Fiscal Device Setting", "POS Register", "Item Category", "Counterparty Segment", "Additional Attribute Kind", "Item UOM", "Responsible Person", "Item Variant", "Item Batch", "Item Bundle", "Serial Number", "Storage Bin"]
DOCUMENTS = ["Task Entry", "CRM Event", "Budget", "Production Order", "Vacation", "Sick Leave", "Business Trip", "Payroll Statement", "Customer Order", "Supplier Order", "Stock Transfer", "Price Setting", "Asset Acquisition", "Staffing Table", "Vacation Schedule", "Payment Request", "Service Act"]


# Можливості, які демонстрація вмикає: вся логіка розділів доступна без ручного налаштування.
# Розсилки й банківський обмін лишаються вимкненими: вони потребують зовнішніх сервісів.
OPTIONS_ON = ("use_budgeting", "use_payment_requests", "use_time_tracking", "use_piecework", "use_discounts",
    "use_discount_cards", "use_segments", "use_additional_attributes", "use_acquiring", "use_multiple_uom", "use_bundles",
    "use_item_variants", "use_batches", "use_serial_numbers", "use_storage_bins", "use_contracts", "use_order_scheme",
    "use_reservation", "use_commission_out", "use_commission_in", "use_automatic_discounts", "use_work_orders",
    "use_advance_holders", "use_cash_basis_reporting", "use_production", "use_delivery")


# T-2806: (назва, етап, днів тому, сума); етап — індекс відкритого етапу за порядком (0 — «Новий») або «won» / «lost».
# Ще кілька лідів на «Новий» дає прийом заявок (lead_capture.py).
CRM_LEADS = (
    ("Магазин «Медова лавка»", 0, 3, 12000), ("Кав'ярня «Бджілка»", 0, 4, 8500),
    ("ТОВ «Еко Маркет»", 1, 6, 45000), ("Мережа «Смачна полиця»", 1, 9, 120000), ("Готель «Карпатський»", 1, 8, 36000),
    ("ФОП Кравчук, крамниця", 1, 5, 15000), ("ТОВ «Органік Хаб»", 2, 12, 64000), ("Ресторан «Пасіка»", 2, 10, 28000),
    ("Мережа аптек «Фітодар»", 2, 14, 150000), ("ТОВ «Подарунки Карпат»", 3, 18, 90000), ("Супермаркет «Сільпо Лок»", 3, 20, 210000),
    ("Кондитерська «Солодкий двір»", 3, 16, 42000), ("Пекарня «Хлібний край»", 1, 7, 22000), ("ТОВ «Чайна гільдія»", 1, 5, 18000),
    ("Мережа кав'ярень «Зерно»", 2, 11, 86000), ("Санаторій «Поляна»", 2, 13, 54000), ("ТОВ «Рітейл Захід»", 3, 19, 175000),
    ("Фермерський ринок «Луг»", 3, 17, 38000), ("ТОВ «Вулик Трейд»", "won", 12, 56000), ("Магазин «Здорова їжа»", "won", 18, 33000),
    ("Кафе «Липовий цвіт»", "lost", 11, 19000), ("ТОВ «Агро Смак»", "lost", 15, 75000),
)
CRM_CONTACTS = ("Олена Коваль", "Ігор Савчук", "Марія Бондар", "Сергій Ткач", "Ірина Лисенко", "Василь Гнатюк")
CRM_LOST_REASONS = ("Дорого", "Обрали конкурента")
CRM_STEPS = ("Подзвонити щодо пробної партії", "Надіслати комерційну пропозицію", "Узгодити умови поставки",
    "Підготувати договір", "Уточнити обсяги на сезон")


def enable_options(*flags):
    """Вмикає можливості (за замовчуванням усі з OPTIONS_ON) і скидає кеш налаштувань."""
    from beeone_app.company.settings import clear_settings_cache
    settings = frappe.get_single("BeeOne Settings")
    changed = False
    for flag in flags or OPTIONS_ON:
        if not settings.get(flag):
            settings.set(flag, 1)
            changed = True
    if changed:
        settings.save(ignore_permissions=True)
        clear_settings_cache()


def generate(demo, seed):
    from beeone_app.company.settings import clear_settings_cache
    currency = frappe.get_doc("Currency", demo.currency)
    if not currency.enabled:
        currency.enabled = 1
        currency.save(ignore_permissions=True)
    enable_options()
    generator = Scenarios(demo)
    generator.run()
    from .more import generate as more
    more(generator)
    from .rare import generate as rare
    rare(generator)
    from .commercial import generate as commercial
    commercial(generator)
    from .extra import generate as extra
    extra(generator)
    from .extra_docs import generate as extra_docs
    extra_docs(generator)
    from .delivery import generate as delivery
    delivery(generator)
    from .cash_gap import generate as cash_gap
    cash_gap(generator)
    from .lead_capture import generate as lead_capture
    lead_capture(generator)
    # T-2848: ПН і закриття — після всіх документів демо: ПН охоплюють усі відвантаження й надходження, закритий місяць не змінюється
    from .vat_bulk import generate as vat_bulk
    vat_bulk(generator)
    # T-3122: повернення — після ПН, за документами без ПН (інакше ПП-3 / ПвП-3 дають протилежне сальдо 6432 / 6442)
    from .more import returns
    returns(generator)
    from .closing import generate as closing
    closing(generator)
    return {"documents": generator.posted}


class Scenarios:
    def __init__(self, demo):
        self.demo = demo
        self.posted = []
        self.date = str(demo.start)
        # початок обліку: ОЗ вводяться в перший день демоперіоду, щоб амортизація йшла щомісяця (T-2848)
        from beeone_app.company.settings import get_setting
        accounting_start = get_setting("accounting_start_date")
        self.begin = min(getdate(demo.start), getdate(accounting_start)) if accounting_start else getdate(demo.start)

    def insert(self, doctype, **values):
        return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)

    def post(self, doctype, **values):
        doc = self.insert(doctype, **values)
        doc.submit()
        self.posted.append({"doctype": doctype, "name": doc.name})
        return doc

    def header(self, n=0):
        return {"organization": self.demo.org, "posting_date": self.demo.day(n), "posting_time": "09:00:00"}

    def run(self):
        for method in ("orders", "cash", "personnel", "contacts", "assets", "crm", "services", "production", "budgets",
                "logistics", "stock", "price_documents", "extra_documents", "invoices", "vat", "retail", "settlements", "classification", "product_details"):
            print(f"Демо: {method}", flush=True)
            getattr(self, method)()

    def orders(self):
        d = self.demo
        before = len(d.documents)
        d.receipt(0, "08:00:00", d.suppliers[0], [(i, 300) for i in range(len(d.items))])
        self.posted.extend(d.documents[before:])
        del d.documents[before:]
        for i in range(30):
            purchase = i % 3 == 0
            dt = "Supplier Order" if purchase else "Customer Order"
            party = (d.suppliers if purchase else d.customers)[i % 2]
            item = d.items[i % len(d.items)]
            row = d.row(item, 5 + i, item.buy if purchase else item.sell)
            state_dt = "Supplier Order State" if purchase else "Customer Order State"
            state = frappe.db.get_value(state_dt, {"state_group": "open"}, "name")
            data = {**self.header(i % 8), "counterparty": party.name, "contract": party.contract,
                "currency": d.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
                "vat_taxation": "taxable", "department": d.c.department, "inventory": [row],
                "order_state": state, "comment": "Демо: регулярне постачання продукції пасіки",
                "use_payment_calendar": 1, "payment_terms": d.terms[i % len(d.terms)]}
            if purchase:
                data.update(receipt_warehouse=d.c.warehouse, receipt_date=d.day(i % 8 + 3))
            else:
                data.update(operation_kind="sale", reserve_warehouse=d.c.warehouse, shipment_date=d.day(i % 8 + 3))
            order = self.post(dt, **data)
            # Часткове та повне виконання показують реальні документи-підстави, не штучна зміна статусу.
            if not purchase and i % 3 != 1:
                qty = (5 + i) if i % 2 else max(1, (5 + i) // 2)
                rows = [{**d.row(item, qty, item.sell), "stock_owner": "own", "customer_order": order.name}]
                self.post("Sales Shipment", **self.header(i % 8 + 1), operation_kind="sale",
                    counterparty=party.name, contract=party.contract, currency=d.currency, exchange_rate=1,
                    exchange_multiplicity=1, vat_taxation="taxable", warehouse=d.c.warehouse,
                    department=d.c.department, business_line=d.business_line, customer_order=order.name, inventory=rows)

    def cash(self):
        d = self.demo
        before = len(d.documents)
        for i in range(10):
            d.money("Cash Receipt", i % 8, "14:00:00", d.customers[i % 2], 400,
                operation_kind="customer_payment", cash_flow_item=d.cf_in)
            d.money("Cash Payment", i % 8, "14:30:00", d.suppliers[i % 2], 200,
                operation_kind="supplier_payment", cash_flow_item=d.cf_out)
        self.posted.extend(d.documents[before:])
        del d.documents[before:]

    def contacts(self):
        since = frappe.db.get_value("Organization", self.demo.org, "creation")
        parties = frappe.get_all("Counterparty", filters={"is_group": 0, "creation": [">=", since]},
            or_filters={"is_supplier": 1, "is_customer": 1}, fields=["name", "is_supplier"], limit_page_length=0)
        for i, party in enumerate(parties):
            supplier = bool(party.is_supplier)
            self.insert("Contact Person", contact_name=f"Менеджер партнера {i + 1}",
                counterparty=party.name, position="Менеджер з продажу" if supplier else "Менеджер закупівель",
                contact_role="sales_manager" if supplier else "purchasing_manager",
                main_email=f"partner{i+1}@example.com", main_phone=f"+38050000{i+1:04d}")

    def assets(self):
        for i, title in enumerate(("Фасувальна лінія", "Медогонка", "Вантажний автомобіль", "Ноутбук бухгалтера", "Стелаж складський")):
            asset = self.insert("Fixed Asset", title=title, inventory_number=f"ДЕМО-ОЗ-{i+1:03}",
                asset_group="vehicles" if i == 2 else "machinery", depreciation_method="straight_line",
                useful_life_months=60, asset_state="not_accepted")
            expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
            # введення в експлуатацію — у перший день обліку; амортизація (з наступного місяця, на вартість із залишку на початок місяця) — щомісяця далі
            self.post("Asset Acquisition", organization=self.demo.org, posting_date=str(self.begin), posting_time="09:00:00",
                operation_kind="surplus", department=self.demo.c.department,
                assets=[{"asset": asset.name, "qty": 1, "cost": 15000 + i * 12000,
                    "commissioning_date": str(self.begin), "depreciation_method": "straight_line", "useful_life_months": 60,
                    "income_expense_item": expense, "business_line": self.demo.business_line}])

    def crm(self):
        """T-2806: ліди на всіх етапах воронки з історією в регістрі, наступними кроками та виграними й втраченими."""
        d = self.demo
        sources = [frappe.db.get_value("Lead Source", {"title": title}) or self.insert("Lead Source", title=title).name
            for title in ("Сайт", "Рекомендація", "Виставка", "Реклама", "Вхідний дзвінок")]
        stages = frappe.get_all("Lead Stage", filters={"stage_kind": "open", "is_inactive": 0, "deletion_mark": 0},
            pluck="name", order_by="sort_order asc")
        if not stages:
            stages = [self.insert("Lead Stage", code="DEMO", title="Перший контакт", stage_kind="open",
                sort_order=1, probability=10, color="#2563eb").name]
        won = frappe.db.get_value("Lead Stage", {"stage_kind": "won", "is_inactive": 0}, "name")
        lost = frappe.db.get_value("Lead Stage", {"stage_kind": "lost", "is_inactive": 0}, "name")
        now = now_datetime()
        for i, (title, target, days, amount) in enumerate(CRM_LEADS):
            created = now - timedelta(days=days, hours=2)
            lead = self.insert("Lead", code=f"ДЕМО-{i+1:03}", lead_name=title, is_company=1,
                contact_name=CRM_CONTACTS[i % len(CRM_CONTACTS)], source=sources[i % 5], stage=stages[0],
                responsible=d.staff[i % 2].name, main_email=f"shop{i+1}@example.com",
                main_phone=f"+38067555{i+1:04d}", expected_amount=amount, created_on=created,
                expected_close_date=add_days(nowdate(), 7 + i * 3), interest="Регулярні поставки меду та подарункових наборів")
            if i:
                # перший дзвінок уже відбувся (А3: лід «В роботі»); перший лід лишається зовсім новим
                call = created + timedelta(hours=1)
                self.insert("CRM Event", event_kind="call", direction="outgoing", state="done", subject="Перший дзвінок",
                    result="Цікавляться асортиментом, просять умови співпраці", lead=lead.name,
                    responsible=d.staff[i % 2].name, start_at=call, end_at=call + timedelta(minutes=15))
            # відкритий лід доходить до свого етапу; виграний проходить усі, втрачений відпадає після другого
            path = {"won": stages[1:], "lost": stages[1:2]}.get(target) if not isinstance(target, int) else \
                stages[1:min(target, len(stages) - 1) + 1]
            for stage in path:
                doc = frappe.get_doc("Lead", lead.name)
                doc.stage = stage
                doc.save(ignore_permissions=True)
            if target == "won" and won:
                doc = frappe.get_doc("Lead", lead.name)
                doc.stage = won
                doc.save(ignore_permissions=True)
                # виграний лід став покупцем (А2): у демо, як і в інших покупців, у нього є договір
                counterparty = frappe.db.get_value("Lead", lead.name, "counterparty")
                # демоджерела видаляються раніше за контрагентів (`first_run.DEMO_CATALOGS`), а джерело, на яке
                # посилається контрагент, видалити не можна: у демо зв'язок із джерелом лишається через ліда
                if counterparty and frappe.get_meta("Counterparty").has_field("lead_source"):
                    frappe.db.set_value("Counterparty", counterparty, "lead_source", None, update_modified=False)
                if counterparty and getattr(d, "org", None):
                    self.insert("Counterparty Contract", counterparty=counterparty, organization=d.org,
                        contract_kind="with_customer", contract_date=nowdate(), settlement_currency=d.currency,
                        settlement_mode="by_contract")
            elif target == "lost" and lost:
                doc = frappe.get_doc("Lead", lead.name)
                doc.lost_reason = CRM_LOST_REASONS[i % len(CRM_LOST_REASONS)]
                doc.stage = lost
                doc.save(ignore_permissions=True)
            self._spread_history(lead.name, created, now - timedelta(hours=1))
            if isinstance(target, int):
                self._next_step(lead, i, created, now)

    def _spread_history(self, lead, start, end):
        """Рядки регістру воронки розставляються рівномірно від створення ліда: видно цикл і час на етапах."""
        rows = frappe.get_all("Lead Stage Register", filters={"lead": lead}, pluck="name", order_by="creation asc")
        step = (end - start) / max(len(rows) - 1, 1)
        for n, name in enumerate(rows):
            frappe.db.set_value("Lead Stage Register", name, "period", start + step * n, update_modified=False)

    def _next_step(self, lead, i, created, now):
        """Наступний крок ліда: прострочений, сьогодні, майбутній; кожен п'ятий лід — без кроку (червоний світлофор)."""
        kind = i % 5
        if kind == 4:
            return
        due = {0: now - timedelta(days=2), 1: f"{nowdate()} 23:59:00", 2: add_days(now, 3), 3: add_days(now, 7)}[kind]
        assignee = self.demo.staff[i % 2].name
        self.insert("Task Entry", subject=CRM_STEPS[i % len(CRM_STEPS)], posting_date=created,
            due_date=due, author_employee=self.demo.staff[0].name, assignee=assignee, priority="normal",
            state="new", lead=lead.name)
        if kind == 3:
            at = add_days(nowdate(), 5)
            self.insert("CRM Event", event_kind="meeting", state="planned", subject="Презентація асортименту",
                lead=lead.name, responsible=assignee, start_at=f"{at} 10:00:00", end_at=f"{at} 10:30:00")

    def production(self):
        d = self.demo
        # the norm of the operations (T-2844) gives the labour cost; the orders and productions fill it from the bill
        operation = frappe.db.get_value("Operation", {"title": "Пакування"}, "name")
        for i in range(5):
            material = d.items[i]
            product_doc = self.insert("Item", item_name=f"Набір «Пасіка»: колекція {i+1}", item_type="stock",
                stock_uom=material.uom, vat_rate=d.vat, replenishment_method="production")
            product = frappe._dict(name=product_doc.name, uom=material.uom)
            bom = self.insert("Bill of Materials", title=f"Пакування: {product.name}", item=product.name,
                qty=1, uom=product.uom, state="active", materials=[{"item": material.name, "qty": 1,
                    "uom_doctype": "UOM", "uom": material.uom, "conversion_factor": 1}],
                operations=[{"operation": operation, "qty": 2, "norm_hours": 0.25, "rate": 100}] if operation else [])
            order = self.post("Production Order", **self.header(), department=d.c.department,
                warehouse_output=d.c.warehouse, warehouse_materials=d.c.warehouse,
                start_date=nowdate(), finish_date=add_days(nowdate(), 7), business_line=d.business_line,
                state="planned", products=[{"item": product.name, "bom": bom.name, "qty": 10,
                    "uom_doctype": "UOM", "uom": product.uom, "conversion_factor": 1}])
            self.post("Production", **self.header(), operation_kind="assembly", production_order=order.name,
                department=d.c.department, source_warehouse=d.c.warehouse, target_warehouse=d.c.warehouse,
                business_line=d.business_line, labour_source="norms", products=[{"item": product.name,
                    "bom": bom.name, "qty": 5, "uom_doctype": "UOM", "uom": product.uom,
                    "conversion_factor": 1, "cost_share": 1}], materials=[{"product_row": 1,
                    "item": material.name, "qty": 5, "uom_doctype": "UOM", "uom": material.uom,
                    "conversion_factor": 1}])

    def budgets(self):
        for i, title in enumerate(("Базовий", "Оптимістичний", "Консервативний", "Розвиток", "Сезонний")):
            scenario = self.insert("Planning Scenario", code=f"DEMO{i+1}", title=f"Демо: {title}", periodicity="month", is_active=1)
            self.post("Budget", **self.header(), budget_kind="cash_flow", scenario=scenario.name,
                period_from=self.demo.start, period_to=add_days(self.demo.start, 27), state="draft",
                lines=[{"period": self.demo.start, "cash_flow_item": self.demo.cf_in, "amount": 250000 + i*50000},
                    {"period": self.demo.start, "cash_flow_item": self.demo.cf_out, "amount": 180000 + i*20000}])

    def personnel(self):
        d = self.demo
        # Нові працівники вже прийняті базовим сценарієм; майбутні відсутності не змінюють нараховану зарплату.
        for i, employee in enumerate(d.staff):
            first = add_days(nowdate(), i * 7 + 1)
            self.post("Vacation", **self.header(), employee=employee.name, vacation_kind="unpaid",
                date_from=first, date_to=add_days(first, 2), comment="Відпустка за сімейними обставинами")
        for i in range(10):
            employee = d.staff[i % len(d.staff)]
            self.insert("Sick Leave", **self.header(), employee=employee.name, sick_kind="illness",
                certificate_number=f"ДЕМО-ЛН-{i+1:03}", date_from=add_days(nowdate(), 100+i*7),
                date_to=add_days(nowdate(), 102+i*7), insurance_manual=1, insurance_years=10,
                comment="Демонстраційний лікарняний — очікує розрахунку")
            self.insert("Business Trip", **self.header(), employee=employee.name, destination="м. Львів",
                purpose="Переговори з торговельною мережею", date_from=add_days(nowdate(), 200+i*7),
                date_to=add_days(nowdate(), 202+i*7), daily_allowance=500)
            self.insert("Payroll Statement", **self.header(), pay_period=d.start, statement_kind="wages",
                payout_method="cash", cash_account_type="Cash Box", cash_account=d.c.cash_box,
                state="draft", employees=[{"employee": employee.name, "amount": employee.salary * 0.77}])
        for i, employee in enumerate(d.staff[2:]):
            self.post("Hire Transfer Dismissal", **self.header(), operation_kind="transfer", employees=[{
                "employee": employee.name, "effective_date": nowdate(), "department": d.sales_department,
                "position": employee.position, "employment_type": "main", "salary_amount": employee.salary + 1000,
                "work_schedule": frappe.db.get_value("Work Schedule", {}, "name")}])

    def services(self):
        d = self.demo
        schedule = frappe.db.get_value("Work Schedule", {}, "name")
        for i, title in enumerate(("Фасування", "Пакування", "Доставка", "Дегустація", "Підготовка замовлення")):
            kind = self.insert("Resource Kind", title=f"Ресурси: {title}", resource_type="equipment")
            work = self.insert("Work Kind", title=title, is_billable=1)
            self.insert("Enterprise Resource", title=f"Робоче місце: {title}", resource_kind=kind.name,
                work_schedule=schedule, department=d.c.department, capacity=2, cost_per_hour=150, is_active=1)
            self.insert("Operation", title=title, norm_hours=0.25, rate=100, resource_kind=kind.name, work_kind=work.name)

    def logistics(self):
        d = self.demo
        for i in range(5):
            driver = self.insert("Driver", title=f"Водій доставки {i+1}", license_number=f"ДЕМО{i+1:06}")
            self.insert("Vehicle", title=f"Автомобіль доставки {i+1}", vehicle_number=f"AA{1000+i}BB",
                vehicle_model="Renault Master", driver=driver.name)
            self.insert("Discount Type", title=f"Партнерська знижка {i+1}%", nature="discount", percent=i+1)
            card_type = self.insert("Discount Card Type", title=f"Постійний покупець {i+1}%", card_kind="fixed",
                code_kind="barcode", fixed_percent=i+1)
            self.insert("Discount Card", title=f"Картка покупця {i+1}", card_type=card_type.name,
                card_code=f"DEMO{i+1:08}", owner_counterparty=d.customers[i % 2].name, issue_date=nowdate())
        for i, item in enumerate(d.items):
            self.insert("Item Barcode", barcode=f"DEMO{i+1:08}", item=item.name, uom=item.uom, barcode_type="internal")

    def stock(self):
        d = self.demo
        warehouse = self.insert("Business Unit", code="DEMO-W2", title="Склад готових замовлень", unit_type="warehouse")
        for i in range(10):
            item = d.items[i % len(d.items)]
            self.post("Stock Transfer", **self.header(), operation_kind="between_warehouses",
                warehouse_from=d.c.warehouse, warehouse_to=warehouse.name, department=d.c.department,
                inventory=[{"item": item.name, "qty": 1, "uom_doctype": "UOM", "uom": item.uom, "conversion_factor": 1}])

    def price_documents(self):
        d = self.demo
        price_type = frappe.db.get_single_value("BeeOne Settings", "default_sales_price_type")
        for i in range(10):
            item = d.items[i % len(d.items)]
            self.post("Price Setting", posting_date=d.day(0), posting_time=f"08:{i:02d}:00", operation_kind="own_prices",
                prices=[{"price_type": price_type, "item": item.name, "uom": item.uom,
                    "conversion_factor": 1, "price": item.sell, "currency": d.currency}])

    def extra_documents(self):
        d = self.demo
        service = frappe.db.get_value("Item", {"item_type": "service"}, "name")
        unit = frappe.db.get_value("Item", service, "stock_uom")
        for i in range(10):
            self.insert("Payment Request", **self.header(), requester=d.staff[i % len(d.staff)].name,
                counterparty=d.suppliers[i % 2].name, contract=d.suppliers[i % 2].contract,
                cash_kind="bank", bank_account=d.c.bank_account, currency=d.currency,
                exchange_rate=1, exchange_multiplicity=1, cash_flow_item=d.cf_out,
                document_amount=2000+i*500, payment_date=add_days(nowdate(), i+1),
                payment_purpose="Оплата пакувальних матеріалів", approval_state="draft")
            self.post("Service Act", **self.header(), counterparty=d.customers[i % 2].name,
                contract=d.customers[i % 2].contract, department=d.c.department, currency=d.currency,
                exchange_rate=1, exchange_multiplicity=1, vat_taxation="taxable", business_line=d.business_line,
                services=[d.row(frappe._dict(name=service, uom=unit), 1, 200+i*50)])
        self.post("Staffing Table", **self.header(), effective_date=d.start,
            rows=[{"department": e.department, "position": e.position, "staff_units": 2,
                "salary": e.salary, "salary_max": e.salary+5000} for e in
                {e.position: e for e in d.staff}.values()])
        self.insert("Vacation Schedule", **self.header(), year=getdate(nowdate()).year+1,
            rows=[{"employee": e.name, "date_from": f"{getdate(nowdate()).year+1}-07-01",
                "date_to": f"{getdate(nowdate()).year+1}-07-14", "days": 14} for e in d.staff])

    def invoices(self):
        from beeone_app.sales.doctype.customer_order.customer_order_basis import make_sales_invoice
        from beeone_app.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment_basis import make_from_supplier_order
        for dt, factory in (("Customer Order", make_sales_invoice), ("Supplier Order", make_from_supplier_order)):
            for name in frappe.get_all(dt, filters={"organization": self.demo.org}, pluck="name", limit_page_length=10):
                doc = factory(name)
                if doc.doctype == "Sales Invoice for Payment":
                    from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_basis import fill_from_order
                    fill_from_order(doc, name)
                if doc.doctype == "Supplier Invoice for Payment":
                    doc.supplier_number = f"ДЕМО-{name}"
                    doc.supplier_date = frappe.db.get_value(dt, name, "posting_date")
                doc.posting_date = frappe.db.get_value(dt, name, "posting_date")
                doc.due_date = max(str(doc.due_date or doc.posting_date), str(doc.posting_date))
                doc.insert(ignore_permissions=True)
                doc.submit()
                self.posted.append({"doctype": doc.doctype, "name": doc.name})

    def vat(self):
        from beeone_app.vat.doctype.tax_invoice.tax_invoice_form import fill_by_base
        for name in frappe.get_all("Sales Shipment", filters={"organization": self.demo.org, "docstatus": 1},
                pluck="name", order_by="posting_date asc, posting_time asc", limit_page_length=10):
            doc = frappe.new_doc("Tax Invoice")
            doc.operation_kind = "shipment"
            doc.base_document_type = "Sales Shipment"
            doc.base_document = name
            fill_by_base(doc)
            for row in doc.items:
                title = (frappe.db.get_value("Item", row.item, "item_name") or "").lower()
                row.uktzed_code = "1521" if "віск" in title else ("2206" if "медовуха" in title else
                    ("1212" if "пилок" in title else ("1302" if "прополіс" in title else "0409")))
            doc.comment = "Демонстраційна ПН: синтетичні дані, без відправлення"
            doc.insert(ignore_permissions=True)
            # Чернетки ПН можна розглянути й доповнити, але не підписати й не відправити.

    def retail(self):
        """Магазин із РРО: пристрій-емулятор (без звернень до провайдера) і проведені чеки без фіскалізації."""
        d = self.demo
        cashier = frappe.conf.get("beeone_demo_user") or "demo@beeone.tech"
        if not frappe.db.exists("User", cashier):
            self.insert("User", email=cashier, first_name="Демо", last_name="BeeOne", send_welcome_email=0,
                roles=[{"role": "Касир"}])
        elif "Касир" not in frappe.get_roles(cashier):
            frappe.get_doc("User", cashier).add_roles("Касир")
        # Емулятор заборонений у робочій базі лише для ручного введення; демонстраційна база його створює
        # самостійно (пристрій нікуди не звертається: стан зміни живе в кеші сайту).
        developer_mode = frappe.conf.get("developer_mode")
        frappe.conf.developer_mode = 1
        try:
            device = self.insert("Fiscal Device Setting", title="Демонстраційний РРО (емулятор)",
                organization=d.org, provider="emulator", fiscal_number="999999999", test_mode=1)
        finally:
            frappe.conf.developer_mode = developer_mode
        price = self.insert("Price Type", title="Ціни магазину (з ПДВ)", currency=d.currency,
            for_sale=1, amount_includes_vat=1, rounding_method="step_0_01")
        store = self.insert("Business Unit", code="DEMO-POS", title="Магазин при пасіці", unit_type="retail_store",
            retail_point_kind="automated", retail_price_type=price.name)
        customer = frappe.db.get_value("Counterparty", {"predefined_id": "retail_customer"}, "name")
        contract = self.insert("Counterparty Contract", counterparty=customer, organization=d.org,
            contract_kind="with_customer", contract_date=d.start, settlement_currency=d.currency, settlement_mode="by_contract")
        register = self.insert("POS Register", title="Каса магазину", organization=d.org, store=store.name,
            warehouse=store.name, fiscal_device=device.name, cash_box=d.c.cash_box, currency=d.currency,
            price_type=price.name, retail_customer=customer, retail_contract=contract.name,
            business_line=d.business_line, cashiers=[{"user": cashier, "can_close_shift": 1}])
        # товар у магазині: надходження від постачальника на склад магазину
        supplier = d.suppliers[0]
        stocked = d.items[:10]
        self.post("Purchase Receipt", **self.header(), operation_kind="from_supplier", counterparty=supplier.name,
            contract=supplier.contract, supplier_number="ДЕМО-МАГАЗИН-1", supplier_date=d.day(0), currency=d.currency,
            exchange_rate=1, exchange_multiplicity=1, vat_taxation="taxable", warehouse=store.name,
            department=d.c.department, inventory=[d.row(item, 20, item.buy) for item in stocked])
        retail_header = {**self.header(), "posting_date": nowdate(), "posting_time": frappe.utils.nowtime()}
        shift = self.insert("POS Shift", **retail_header, pos_register=register.name, store=store.name,
            cashier=cashier, shift_state="open", opening_cash=500, fiscal_mode="online")
        for i in range(10):
            item = stocked[i]
            receipt = self.insert("POS Receipt", **retail_header, pos_register=register.name, shift=shift.name,
                store=store.name, warehouse=store.name, cashier=cashier, counterparty=customer,
                contract=contract.name, price_type=price.name, currency=d.currency, vat_taxation="taxable",
                business_line=d.business_line, amount_includes_vat=1,
                inventory=[{**d.row(item, 1, item.sell), "price": round(item.sell*1.2, 2), "amount": round(item.sell*1.2, 2)}],
                payments=[{"payment_kind": "cash", "amount": round(item.sell*1.2, 2)}],
                comment="Демонстраційний чек без фіскалізації")
            # три чеки лишаються чернетками, решта проводиться; фіскалізація (навіть в емуляторі) не виконується:
            # фіскалізований чек не скасовується, а демо має скидатися щоночі
            if i >= 3:
                receipt.submit()
                self.posted.append({"doctype": "POS Receipt", "name": receipt.name})

    def settlements(self):
        from beeone_app.settlements.doctype.reconciliation_act.reconciliation_act import fill
        d = self.demo
        for i in range(10):
            party = (d.customers + d.suppliers)[i % 4]
            doc = frappe.get_doc({"doctype": "Reconciliation Act", **self.header(), "counterparty": party.name,
                "contract": party.contract, "currency": d.currency, "period_from": d.start,
                "period_to": nowdate(), "state": "draft", "our_opening": 0, "our_closing": 0, "difference": 0})
            fill(doc)
            doc.insert(ignore_permissions=True)

    def classification(self):
        d = self.demo
        for i, title in enumerate(("Мед", "Вироби з воску", "Солодощі", "Пакування", "Інвентар")):
            self.insert("Item Category", category_name=title)
            self.insert("Counterparty Segment", segment_name=f"Покупці: {title}", segment_kind="static",
                members=[{"counterparty": p.name} for p in d.customers])
            self.insert("Additional Attribute Kind", title=f"Характеристики: {title}", scope="item", value_types=[{"value_type": "Data"}])
        pack = frappe.db.get_value("UOM", {"uom_name": "Пакування 6 шт."}, "name") or self.insert(
            "UOM", uom_name="Пакування 6 шт.", symbol="уп6", is_integer=1).name
        for i, item in enumerate(d.items):
            self.insert("Item UOM", item=item.name, uom=pack, conversion_factor=6, uom_name="Упаковка 6 шт.")
        for i, kind in enumerate(("head", "chief_accountant", "cashier", "storekeeper", "vat_authorized")):
            self.insert("Responsible Person", organization=d.org, responsible_kind=kind, valid_from=d.start,
                person_name=frappe.db.get_value("Individual", frappe.db.get_value("Employee", d.staff[i].name, "individual"), "full_name") or f"Відповідальна особа {i+1}",
                position_name="Відповідальний за напрям")

    def product_details(self):
        d = self.demo
        bins = self.insert("Business Unit", code="DEMO-BINS", title="Адресний склад пакування",
            unit_type="warehouse", use_bins=1)
        for i in range(5):
            item = self.insert("Item", item_name=f"Мед фасований, характеристика {i+1}", item_type="stock",
                stock_uom=d.items[0].uom, vat_rate=d.vat, use_variants=1, use_batches=1)
            self.insert("Item Variant", item=item.name, variant_name="Подарункове пакування")
            self.insert("Item Batch", item=item.name, batch_no=f"ДЕМО-ПАРТІЯ-{i+1}")
            bundle = self.insert("Item", item_name=f"Подарунковий комплект {i+1}", item_type="bundle",
                stock_uom=d.items[0].uom, vat_rate=d.vat)
            self.insert("Item Bundle", bundle_item=bundle.name, components=[
                {"component": d.items[i].name, "qty": 2, "uom": d.items[i].uom, "conversion_factor": 1}])
            serial = self.insert("Item", item_name=f"Медогонка серійна, модель {i+1}", item_type="stock",
                stock_uom=d.items[0].uom, vat_rate=d.vat, use_serial_numbers=1)
            self.insert("Serial Number", item=serial.name, serial_number=f"DEMO-SN-{i+1:04}")
            self.insert("Storage Bin", title=f"Стелаж {i+1}, полиця 1", warehouse=bins.name)
