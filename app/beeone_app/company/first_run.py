# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перший запуск порожньої бази: майстер налаштування і демодані (T-2731, docs/адміністрування/перший-запуск.md).

Щойно встановлена база має план рахунків, ставки ПДВ і валюту, але не має організації, облікової політики, складу, каси й
одиниць виміру — без них не провести жодного документа. `setup` створює їх за відповідями майстра, `load_demo` — для
демонстраційної організації і додає довідники та проведені документи поточного місяця.

	bench --site <site> execute beeone_app.company.first_run.load_demo
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_first_day, getdate, nowdate

from beeone_app.company.settings import ADMIN_ROLE, DOCTYPE as SETTINGS

DONE_KEY = "beeone_first_run_done"
KINDS = ("legal_entity", "individual_entrepreneur")
TAX_SYSTEMS = ("general", "simplified_1", "simplified_2", "simplified_3", "simplified_4")
# можливості, які пропонує крок 5 майстра
OPTIONS = (
	"use_vat_accounting",
	"use_payroll",
	"use_fixed_assets",
	"use_retail",
	"use_crm",
	"use_production",
	"use_multiple_organizations",
	"use_multi_currency",
)
DEMO = {
	"kind": "legal_entity",
	"title": "ТОВ «Демо Бджілка»",
	"full_name": "Товариство з обмеженою відповідальністю «Демо Бджілка»",
	"code": "12345678",
	"legal_address": "м. Київ, вул. Медова, 1",
	"tax_system": "general",
	"vat_payer": 1,
	"vat_number": "123456726501",
	"vat_return_periodicity": "month",
	"warehouse": "Основний склад",
	"department": "Офіс",
	"cash_box": "Основна каса",
	"iban": "UA143000010000026001234567890",
	"bank_title": "Демобанк",
	"options": ["use_vat_accounting", "use_payroll"],
}


def _is_admin() -> bool:
	roles = frappe.get_roles()
	return frappe.session.user == "Administrator" or "System Manager" in roles or ADMIN_ROLE in roles


def _empty() -> bool:
	return not frappe.db.count("Organization")


def _check_admin():
	if not _is_admin():
		frappe.throw(_("Перший запуск виконує адміністратор"), frappe.PermissionError)


@frappe.whitelist()
def get_state() -> dict:
	"""{needed: показати вікно першого запуску, can_load_demo: база порожня, done: перший запуск завершено}."""
	admin, empty = _is_admin(), _empty()
	done = bool(frappe.db.get_default(DONE_KEY))
	return {"needed": admin and empty and not done, "can_load_demo": admin and empty, "done": done}


def boot_session(bootinfo):
	if frappe.session.user != "Guest":
		bootinfo.beeone_first_run = get_state()


# ---------------------------------------------------------------- майстер


def _values(values) -> frappe._dict:
	if isinstance(values, str):
		values = json.loads(values or "{}")
	return frappe._dict(values or {})


def _digits(value) -> str:
	return "".join(str(value or "").split())


def validate(values) -> frappe._dict:
	"""Відповіді майстра → нормалізовані значення; помилка — до будь-якого запису."""
	from beeone_app.core.localization import validate_edrpou, validate_iban, validate_rnokpp

	v = _values(values)
	if not _empty():
		frappe.throw(_("Перший запуск уже виконано: у базі є організація"))
	v.kind = v.kind or "legal_entity"
	if v.kind not in KINDS:
		frappe.throw(_("Невідомий вид організації: {0}").format(v.kind))
	fop = v.kind == "individual_entrepreneur"
	v.title = (v.title or "").strip()
	if not v.title:
		frappe.throw(_("Вкажіть назву організації"))
	v.code = _digits(v.code)
	if fop:
		if len(v.code) != 10:
			frappe.throw(_("РНОКПП має містити 10 цифр"))
		validate_rnokpp(v.code)
		v.proprietor_name = (v.proprietor_name or "").strip()
		if not v.proprietor_name:
			frappe.throw(_("Вкажіть ПІБ підприємця"))
	else:
		if len(v.code) != 8:
			frappe.throw(_("ЄДРПОУ має містити 8 цифр"))
		validate_edrpou(v.code)
	v.legal_address = (v.legal_address or "").strip() or "—"
	v.tax_system = v.tax_system or "general"
	if v.tax_system not in TAX_SYSTEMS:
		frappe.throw(_("Невідома система оподаткування: {0}").format(v.tax_system))
	if not fop and v.tax_system in ("simplified_1", "simplified_2"):
		frappe.throw(_("Юридична особа не може бути платником єдиного податку 1–2 групи"))
	if fop and v.tax_system == "simplified_4":
		frappe.throw(_("Єдиний податок 4 групи — лише для сільськогосподарських товаровиробників (юридичних осіб)"))
	v.vat_payer = cint(v.vat_payer)
	if v.vat_payer:
		if v.tax_system in ("simplified_1", "simplified_2"):
			frappe.throw(_("Платник єдиного податку 1–2 групи не може бути платником ПДВ"))
		v.vat_number = _digits(v.vat_number)
		if len(v.vat_number) not in (10, 12) or not v.vat_number.isdigit():
			frappe.throw(_("ІПН платника ПДВ має містити 10 або 12 цифр"))
		v.vat_return_periodicity = v.vat_return_periodicity or "month"
	else:
		v.vat_number = None
	v.accounting_start_date = str(getdate(v.accounting_start_date or get_first_day(nowdate())))
	v.accounting_currency = v.accounting_currency or "UAH"
	if not frappe.db.exists("Currency", v.accounting_currency):
		frappe.throw(_("Немає валюти {0}").format(v.accounting_currency))
	v.warehouse = (v.warehouse or "").strip() or "Основний склад"
	v.department = (v.department or "").strip() or "Основний підрозділ"
	v.cash_box = (v.cash_box or "").strip() or "Основна каса"
	v.iban = _digits(v.iban).upper() or None
	if v.iban:
		v.iban = validate_iban(v.iban)
	options = v.options or []
	if isinstance(options, str):
		options = json.loads(options)
	unknown = [o for o in options if o not in OPTIONS]
	if unknown:
		frappe.throw(_("Невідомі можливості: {0}").format(", ".join(unknown)))
	if v.vat_payer and "use_vat_accounting" not in options:
		options.append("use_vat_accounting")
	v.options = options
	return v


def _uom() -> str:
	"""Одиниця «шт» (предвизначена, ДК 011-96 код 796) — без одиниць не створити товар; у базі без `migrate` її ще немає."""
	from beeone_app.products.data_uom import piece

	return piece()


def _unit(title, unit_type) -> str:
	found = frappe.db.get_value("Business Unit", {"title": title, "unit_type": unit_type})
	return found or frappe.get_doc({"doctype": "Business Unit", "title": title, "unit_type": unit_type}).insert(
		ignore_permissions=True).name


def _bank(iban, title) -> str:
	mfo = iban[4:10]
	if frappe.db.exists("Bank", mfo):
		return mfo
	return frappe.get_doc({"doctype": "Bank", "mfo": mfo, "title": title or _("Банк {0}").format(mfo), "is_manual": 1,
		"is_active": 1}).insert(ignore_permissions=True).name


def _create(v) -> dict:
	from beeone_app.company.settings import clear_settings_cache, ensure_defaults
	from beeone_app.core.install import ensure_seed_data

	ensure_seed_data()
	# предвизначені елементи, які створює `migrate` (стани замовлень постачальнику, одиниці, види нарахувань…):
	# база одразу після `bench new-site` без `migrate` їх ще не має
	from beeone_app.hooks import run_after_migrate

	run_after_migrate()
	_uom()
	fop = v.kind == "individual_entrepreneur"
	org = frappe.get_doc({
		"doctype": "Organization",
		"title": v.title,
		"full_name": v.full_name or v.title,
		"legal_entity_kind": v.kind,
		"legal_address": v.legal_address,
		"vat_number": v.vat_number,
		"current_tax_system": v.tax_system,
		("rnokpp" if fop else "edrpou"): v.code,
		**({"proprietor_name": v.proprietor_name, "activity_start_date": v.accounting_start_date} if fop else {}),
	}).insert(ignore_permissions=True)
	policy = {"doctype": "Accounting Policy", "organization": org.name, "valid_from": v.accounting_start_date,
		"tax_system": v.tax_system, "vat_payer": v.vat_payer, "cost_method": "fifo"}
	if v.vat_payer:
		policy["vat_return_periodicity"] = v.vat_return_periodicity
	frappe.get_doc(policy).insert(ignore_permissions=True)
	frappe.get_doc({"doctype": "Ledger Policy", "organization": org.name, "period": v.accounting_start_date,
		"ledger_enabled": 1, "statement_form": "micro" if fop else "small",
		"result_closing_period": "year"}).insert(ignore_permissions=True)
	warehouse = _unit(v.warehouse, "warehouse")
	department = _unit(v.department, "department")
	# нова організація може вже мати основну касу (створюється разом з організацією)
	cash_box = frappe.db.get_value("Cash Box", {"organization": org.name, "title": v.cash_box}) or frappe.get_doc({
		"doctype": "Cash Box", "title": v.cash_box, "organization": org.name, "currency": v.accounting_currency}).insert(
		ignore_permissions=True).name
	bank_account = None
	if v.iban:
		bank = _bank(v.iban, v.bank_title)
		bank_account = frappe.get_doc({"doctype": "Bank Account", "owner_type": "organization", "owner": org.name,
			"iban": v.iban, "bank": bank, "currency": v.accounting_currency,
			"title": f"{v.iban}, {frappe.db.get_value('Bank', bank, 'title')}"}).insert(ignore_permissions=True).name
	frappe.db.set_value("Organization", org.name, {"main_cash_box": cash_box, "main_bank_account": bank_account})

	# обов'язкові посилання налаштувань (ставка ПДВ, стани замовлень, статті руху коштів…) — їхні типові значення
	ensure_defaults()
	clear_settings_cache()
	settings = frappe.get_doc(SETTINGS)
	settings.update({"accounting_currency": v.accounting_currency, "accounting_start_date": v.accounting_start_date,
		"default_organization": org.name, "default_department": department, "default_warehouse": warehouse})
	for option in v.options:
		settings.set(option, 1)
	settings.save(ignore_permissions=True)
	clear_settings_cache()
	frappe.db.set_default(DONE_KEY, "1")
	return {"organization": org.name, "warehouse": warehouse, "department": department, "cash_box": cash_box,
		"bank_account": bank_account}


@frappe.whitelist(methods=["POST"])
def setup(values=None) -> dict:
	"""Майстер «Налаштувати свою організацію»."""
	_check_admin()
	created = _create(validate(values))
	frappe.db.commit()
	return created


@frappe.whitelist(methods=["POST"])
def dismiss():
	"""«Пізніше»: нічого не пише, вікно з'явиться при наступному вході."""
	return get_state()


# ---------------------------------------------------------------- демодані


@frappe.whitelist(methods=["POST"])
def load_demo() -> dict:
	"""Демонстраційна організація з довідниками і проведеними документами поточного місяця (лише в порожню базу)."""
	_check_admin()
	if not _empty():
		frappe.throw(_("Демодані завантажуються лише в порожню базу"))
	created = _create(validate(DEMO))
	documents = _Demo(created).run()
	frappe.db.commit()
	return {"organization": created["organization"], "documents": documents}


class _Demo:
	ITEMS = (
		# назва, ціна закупівлі, ціна продажу
		("Мед акацієвий, 1 кг", 120, 200),
		("Віск бджолиний, 1 кг", 200, 320),
		("Пилок квітковий, 100 г", 150, 250),
		("Прополіс, 50 г", 90, 150),
		("Медовуха, 0,5 л", 180, 300),
	)
	SUPPLIERS = ("ТОВ «Медовий двір»", "ФГ «Пасіка Карпати»")
	CUSTOMERS = ("ТОВ «Смачна крамниця»", "ФОП Соти (кав'ярня «Соти»)")

	def __init__(self, created):
		from beeone_app.company.settings import get_setting

		self.c = frappe._dict(created)
		self.org = self.c.organization
		self.currency = get_setting("accounting_currency")
		self.vat = get_setting("default_vat_rate") or frappe.db.get_value("VAT Rate", {"vat_kind": "taxable", "rate": 20})
		self.business_line = get_setting("default_business_line")
		self.cf_in = get_setting("cash_flow_item_customer_receipts")
		self.cf_out = get_setting("cash_flow_item_supplier_payments")
		self.start = getdate(get_first_day(nowdate()))
		self.today = getdate(nowdate())
		self.sales_department = _unit("Відділ продажів", "department")
		self.documents = []

	def day(self, n):
		return str(min(getdate(add_days(self.start, n)), self.today))

	def run(self) -> list:
		self.catalogs()
		self.post_documents()
		return self.documents

	# довідники
	def catalogs(self):
		uom = _uom()
		self.items = []
		for title, buy, sell in self.ITEMS:
			item = frappe.get_doc({"doctype": "Item", "item_name": title, "item_type": "stock", "stock_uom": uom,
				"vat_rate": self.vat}).insert(ignore_permissions=True)
			self.items.append(frappe._dict(name=item.name, uom=uom, buy=buy, sell=sell))
		frappe.get_doc({"doctype": "Item", "item_name": "Доставка", "item_type": "service", "stock_uom": uom,
			"vat_rate": self.vat}).insert(ignore_permissions=True)
		self.suppliers = [self.counterparty(t, "with_supplier", is_supplier=1) for t in self.SUPPLIERS]
		self.customers = [self.counterparty(t, "with_customer", is_customer=1) for t in self.CUSTOMERS]
		price_type = frappe.get_doc({"doctype": "Price Type", "title": "Роздрібна", "currency": self.currency,
			"rounding_method": "step_0_01", "for_sale": 1}).insert(ignore_permissions=True).name
		for item in self.items:
			frappe.get_doc({"doctype": "Item Price", "item": item.name, "price_type": price_type, "price": item.sell,
				"period": f"{self.start} 00:00:00"}).insert(ignore_permissions=True)
		frappe.db.set_single_value(SETTINGS, "default_sales_price_type", price_type)
		self.employees()

	def counterparty(self, title, contract_kind, **flags):
		doc = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": title, "counterparty_kind": "legal_entity",
			"is_group": 0, **flags}).insert(ignore_permissions=True)
		contract = frappe.get_doc({"doctype": "Counterparty Contract", "counterparty": doc.name, "organization": self.org,
			"contract_kind": contract_kind, "contract_date": str(add_days(self.start, -30)),
			"settlement_currency": self.currency, "settlement_mode": "by_contract"}).insert(ignore_permissions=True)
		return frappe._dict(name=doc.name, contract=contract.name)

	def employees(self):
		people = (
			("0001", "Бджолярчук", "Олена", "Петрівна", "female", "1985-04-12", "3123456789", self.c.department, 30000,
				"Директор"),
			("0002", "Медовик", "Андрій", "Іванович", "male", "1992-09-03", "2987654320", self.sales_department, 22000,
				"Менеджер з продажу"),
		)
		self.staff = []
		for number, last, first, middle, gender, birth, tax_id, department, salary, position in people:
			person = frappe.get_doc({"doctype": "Individual", "last_name": last, "first_name": first,
				"middle_name": middle, "gender": gender, "birth_date": birth, "tax_id": tax_id}).insert(
				ignore_permissions=True)
			employee = frappe.get_doc({"doctype": "Employee", "employee_number": number, "individual": person.name,
				"organization": self.org, "employment_type": "main", "payout_method": "cash"}).insert(
				ignore_permissions=True)
			position = frappe.db.get_value("Position", {"title": position}) or frappe.get_doc({"doctype": "Position",
				"code": number, "title": position}).insert(ignore_permissions=True).name
			self.staff.append(frappe._dict(name=employee.name, department=department, salary=salary, position=position))

	# документи
	def row(self, item, qty, price):
		amount = qty * price
		vat = round(amount * 0.2, 2)
		return {"item": item.name, "qty": qty, "uom_doctype": "UOM", "uom": item.uom, "conversion_factor": 1,
			"price": price, "amount": amount, "vat_rate": self.vat, "vat_amount": vat, "total": amount + vat}

	def submit(self, doc) -> frappe.model.document.Document:
		doc = (doc if isinstance(doc, frappe.model.document.Document) else frappe.get_doc(doc)).insert(ignore_permissions=True)
		doc.submit()
		self.documents.append({"doctype": doc.doctype, "name": doc.name})
		return doc

	def receipt(self, n, time, supplier, lines):
		rows = [self.row(self.items[i], qty, self.items[i].buy) for i, qty in lines]
		date = self.day(n)
		return self.submit({"doctype": "Purchase Receipt", "posting_date": date, "posting_time": time,
			"operation_kind": "from_supplier", "supplier_number": f"ДЕМО-{len(self.documents) + 1}",
			"supplier_date": date, "organization": self.org, "counterparty": supplier.name,
			"contract": supplier.contract, "currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1,
			"vat_taxation": "taxable", "warehouse": self.c.warehouse, "department": self.c.department,
			"inventory": rows, "document_amount": round(sum(r["total"] for r in rows), 2)})

	def shipment(self, n, time, customer, lines):
		rows = [{**self.row(self.items[i], qty, self.items[i].sell), "stock_owner": "own"} for i, qty in lines]
		return self.submit({"doctype": "Sales Shipment", "operation_kind": "sale", "posting_date": self.day(n),
			"posting_time": time, "organization": self.org, "counterparty": customer.name, "contract": customer.contract,
			"currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "vat_taxation": "taxable",
			"warehouse": self.c.warehouse, "department": self.sales_department, "business_line": self.business_line,
			"inventory": rows})

	def payment_row(self, contract, amount):
		return {"contract": contract, "settlement_type": "debt", "settlement_rate": 1, "settlement_multiplicity": 1,
			"settlement_amount": amount, "payment_amount": amount, "vat_rate": self.vat,
			"vat_amount": round(amount / 6, 2)}

	def money(self, doctype, n, time, party, amount, **values):
		cash = doctype == "Cash Receipt"
		self.submit({"doctype": doctype, "posting_date": self.day(n), "posting_time": time, "organization": self.org,
			**({"cash_box": self.c.cash_box, "accepted_from": "Касир"} if cash else {"bank_account": self.c.bank_account}),
			"currency": self.currency, "exchange_rate": 1, "exchange_multiplicity": 1, "counterparty": party.name,
			"document_amount": amount, "payment_details": [self.payment_row(party.contract, amount)], **values})

	def post_documents(self):
		honey, wax, pollen, propolis, mead = range(5)
		medovyi, karpaty = self.suppliers
		shop, cafe = self.customers
		pr1 = self.receipt(0, "09:00:00", medovyi, [(honey, 50), (wax, 20)])
		pr2 = self.receipt(0, "09:30:00", karpaty, [(pollen, 30), (propolis, 40), (mead, 24)])
		ss1 = self.shipment(1, "10:00:00", shop, [(honey, 20), (pollen, 10)])
		ss2 = self.shipment(1, "12:00:00", cafe, [(honey, 10), (mead, 12)])
		ss3 = self.shipment(2, "10:00:00", shop, [(wax, 5), (propolis, 15)])
		self.money("Bank Receipt", 1, "13:00:00", shop, ss1.document_amount, operation_kind="customer_payment",
			cash_flow_item=self.cf_in)
		self.money("Bank Receipt", 2, "13:30:00", cafe, ss2.document_amount, operation_kind="customer_payment",
			cash_flow_item=self.cf_in)
		self.money("Cash Receipt", 2, "14:00:00", shop, ss3.document_amount, operation_kind="customer_payment",
			cash_flow_item=self.cf_in)
		self.money("Bank Payment", 2, "15:00:00", medovyi, pr1.document_amount, operation_kind="supplier_payment",
			cash_flow_item=self.cf_out, payment_purpose="Оплата за товар")
		# на рахунку — лише оплати покупців: постачальнику «Пасіка Карпати» — частина боргу
		self.money("Bank Payment", 2, "15:30:00", karpaty, 2000, operation_kind="supplier_payment",
			cash_flow_item=self.cf_out, payment_purpose="Часткова оплата за товар")
		self.payroll()

	def payroll(self):
		"""Прийом співробітників з першого числа і нарахування окладу за поточний місяць (ПДФО, військовий збір, ЄСВ —
		розрахунком документа)."""
		from beeone_app.payroll.accrual_calc import recalc_deductions
		from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal import SALARY_KIND

		schedule = frappe.db.get_value("Work Schedule", {}, "name", order_by="name")
		self.submit({"doctype": "Hire Transfer Dismissal", "operation_kind": "hire", "posting_date": str(self.start),
			"posting_time": "08:00:00", "organization": self.org, "employees": [
				{"employee": e.name, "effective_date": str(self.start), "department": e.department, "position": e.position,
					"work_schedule": schedule, "employment_type": "main", "salary_amount": e.salary} for e in self.staff]})
		expense = frappe.db.get_value("Income Expense Item", {"predefined_id": "payroll"})
		accrual = frappe.get_doc({"doctype": "Payroll Accrual", "organization": self.org, "pay_period": str(self.start),
			"posting_date": str(self.today), "posting_time": "18:00:00", "accruals": [
				{"employee": e.name, "earning_kind": SALARY_KIND, "amount": e.salary, "department": e.department,
					"business_line": self.business_line, "income_expense_item": expense} for e in self.staff]})
		recalc_deductions(accrual)
		self.submit(accrual)
