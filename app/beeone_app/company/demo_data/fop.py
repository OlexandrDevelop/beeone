# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Демо режиму ФОП: «ФОП 3 група, ІТ-послуги» (T-2902, масштаб `fop`, docs/фоп/режим-фоп.md).

За 12 місяців щомісяця: рахунок, акт і оплата від одного з трьох клієнтів (один — іноземний, розрахунки в USD за курсом
з Currency Rate). Щокварталу: розрахунок ЄСВ; єдиний податок, військовий збір і ЄСВ за минулі квартали сплачені платежами
`tax_payment`; не сплачено лише те, строк чого ще не настав (демо не показує «прострочено»); реквізити казначейства для ЄП, ВЗ
і ЄСВ заповнені, тож квитанція не просить вводити рахунок; декларації `ep_fop` за всі завершені квартали прийняті.
Усі документи створюються наявними функціями режиму ФОП, а не прямим записом у базу.
"""

import calendar
from datetime import date

import frappe
from frappe.utils import add_days, add_months, flt, get_first_day, getdate, nowdate

SERVICES = ("Розробка програмного забезпечення", "Технічна підтримка", "Консультація з архітектури")
# назва, код (ЄДРПОУ), email; іноземний клієнт кодів не має й платить у USD
CUSTOMERS = (
	("ТОВ «Софтлайн Демо»", "32855961", "billing@softline-demo.example.com"),
	("ТОВ «Фінтех Демо»", "14360570", "pay@fintech-demo.example.com"),
)
FOREIGN = "Nordic Retail GmbH"
FOREIGN_EMAIL = "ap@nordic-retail-demo.example.com"
CURRENCY = "USD"
REGISTRATION_NUMBER = "9000000001"
# проведені документи демо ФОП, яких немає в загальному переліку: скасовуються першими
DOCUMENTS = ["Regulated Report", "SSC Self Calculation"]
# реквізити казначейства: одержувач (ГУК), його код ЄДРПОУ й номер рахунку для кожного податку
TREASURY_RECIPIENT = ("ГУК у м.Києві", "37993783")
TREASURY_ACCOUNTS = {"single_tax": "33", "military_levy": "34", "ssc_self": "35"}


def _tax_period_quarters(start, today):
	"""Завершені на `today` квартали, що починаються не раніше кварталу `start`: [(рік, квартал)]."""
	quarters = []
	year, quarter = start.year, (start.month - 1) // 3 + 1
	while True:
		last_month = quarter * 3
		if date(year, last_month, calendar.monthrange(year, last_month)[1]) > today:
			return quarters
		quarters.append((year, quarter))
		year, quarter = (year + 1, 1) if quarter == 4 else (year, quarter + 1)


def _usd_iban(uah_iban):
	"""IBAN валютного рахунку в тому ж банку: номер рахунку змінено в останніх двох цифрах, контрольні цифри перераховано."""
	bban = uah_iban[4:-2] + ("11" if not uah_iban.endswith("11") else "22")
	return f"UA{98 - int(bban + '301000') % 97:02d}{bban}"


def _treasury_iban(account):
	"""IBAN рахунку казначейства (код банку 899998) з номером рахунку `account` (до 19 цифр), контрольні цифри перераховано."""
	bban = "899998" + account.rjust(19, "0")
	return f"UA{98 - int(bban + '301000') % 97:02d}{bban}"


class FopDemo:
	def __init__(self, created, seed):
		from frappe.beeone.demo import make_rng

		self.org = created["organization"]
		self.uah_account = created["bank_account"]
		self.rng = make_rng(seed)
		self.today = getdate(nowdate())
		# 12 місяців, останній — поточний; параметри податків (ЄСВ, ставки ЄП) засіяні з 2026 року
		self.start = getdate(get_first_day(add_months(self.today, -11)))
		self.documents = []
		self.rates = []
		self.income = 0.0  # Σ надходжень у гривнях: гривневі як є, валютні за курсом дня оплати

	# ---- довідники

	def prepare(self):
		from beeone_app.company.settings import clear_settings_cache
		from beeone_app.sales import fop_invoice

		# ФОП без ПДВ: грошові документи беруть «Без ПДВ»
		frappe.db.set_single_value("BeeOne Settings", "default_vat_rate", fop_invoice._no_vat_rate())
		clear_settings_cache()
		# перший запис політики (з 2000 року) діє до початку обліку: ЄСВ за кварталі до початку діяльності не нараховується
		frappe.db.set_value("Accounting Policy", {"organization": self.org, "valid_from": ["<", self.start]},
			{"ssc_self_payer": 0, "ssc_base_kind": ""}, update_modified=False)
		from beeone_app.company.policy import clear_cache

		clear_cache()
		currency = frappe.get_doc("Currency", CURRENCY)
		if not currency.enabled:
			currency.enabled = 1
			currency.save(ignore_permissions=True)
		bank, uah_iban = frappe.db.get_value("Bank Account", self.uah_account, ["bank", "iban"])
		self.usd_account = frappe.get_doc({"doctype": "Bank Account", "owner_type": "organization", "owner": self.org,
			"iban": _usd_iban(uah_iban), "bank": bank, "currency": CURRENCY,
			"title": "Валютний рахунок, USD"}).insert(ignore_permissions=True).name
		foreign = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": FOREIGN, "counterparty_kind": "legal_entity",
			"is_customer": 1, "is_group": 0, "is_nonresident": 1}).insert(ignore_permissions=True)
		from beeone_app.counterparties import contact_info

		contact_info.set_contact_info("counterparty", foreign.name, [{"kind": "email", "presentation": FOREIGN_EMAIL}])
		self.foreign = foreign.name
		self.customers = [
			{"new_counterparty": {"name": name, "code": code, "email": email}, "currency": None} for name, code, email in CUSTOMERS
		] + [{"counterparty": self.foreign, "currency": CURRENCY}]

	def rate_for(self, month_start):
		"""Курс USD на перше число місяця, введений вручну (завантаження з НБУ в демо вимкнено)."""
		rate = round(40.5 + (month_start.year - self.start.year) * 12 * 0.05 + month_start.month * 0.05
			+ self.rng.random() * 0.2, 4)
		self.rates.append(frappe.get_doc({"doctype": "Currency Rate", "rate_date": str(month_start), "currency": CURRENCY,
			"rate": rate, "multiplicity": 1, "source": "manual"}).insert(ignore_permissions=True).name)
		return rate

	# ---- щомісяця: рахунок, акт, оплата

	def month(self, index):
		from beeone_app.sales import fop_invoice

		month_start = getdate(add_months(self.start, index))
		self.rate_for(month_start)
		customer = dict(self.customers[index % len(self.customers)])
		currency = customer.pop("currency")
		foreign = currency == CURRENCY
		price = self.rng.randrange(18, 26) * 100 if foreign else self.rng.randrange(40, 90) * 1000
		day = min(getdate(add_days(month_start, 4)), self.today)
		rows = [{"service": SERVICES[index % len(SERVICES)], "qty": 1, "price": price}]
		if index % 4 == 0:
			rows.append({"service": SERVICES[1], "qty": 1, "price": price // 10})
		invoice = frappe.get_doc("Sales Invoice for Payment", fop_invoice.create_invoice({
			**customer, "rows": rows, "no_vat": 1, "posting_date": str(day), "due_date": str(add_days(day, 10)),
			**({"currency": currency} if foreign else {})})["name"])
		self.documents.append({"doctype": invoice.doctype, "name": invoice.name})
		# клієнт створений першим рахунком: далі рахунки йдуть на нього, а не на нового контрагента
		self.customers[index % len(self.customers)] = {"counterparty": invoice.counterparty, "currency": currency}
		act = self.act(invoice, day)
		self.pay(invoice, min(getdate(add_days(day, 9)), self.today))
		return act

	def open_invoices(self):
		"""T-3100: invoices in other states than «Оплачений» — one overdue by ~10 days (the client is late) and one
		issued yesterday (in time); without acts and payments. Not income: the income book counts payments only."""
		from beeone_app.sales import fop_invoice

		for number, (back, client) in enumerate(((20, 0), (2, 1))):
			day = getdate(add_days(self.today, -back))
			customer = dict(self.customers[client])
			currency = customer.pop("currency")
			invoice = frappe.get_doc("Sales Invoice for Payment", fop_invoice.create_invoice({
				**customer, "rows": [{"service": SERVICES[number], "qty": 1, "price": 12000 + number * 3000}], "no_vat": 1,
				"posting_date": str(day), "due_date": str(add_days(day, 10))})["name"])
			self.documents.append({"doctype": invoice.doctype, "name": invoice.name})

	def act(self, invoice, day):
		from beeone_app.sales.doctype.sales_invoice_for_payment import sales_invoice_for_payment_basis as basis

		act = basis.make_service_act(invoice.name)
		if not act.get("department"):
			from beeone_app.company.settings import get_setting

			act.department = get_setting("default_department")
		act.posting_date = str(day)
		act.insert(ignore_permissions=True)
		act.submit()
		self.documents.append({"doctype": act.doctype, "name": act.name})
		return act

	def pay(self, invoice, day):
		from beeone_app.money.doctype.bank_receipt import bank_receipt_basis, bank_receipt_form as form

		receipt = bank_receipt_basis.make_from_invoice(invoice.name)
		receipt.posting_date = str(day)
		receipt.bank_account = self.usd_account if invoice.currency == CURRENCY else self.uah_account
		form._apply_account(receipt)
		form.recalculate_row_vat(receipt)
		form.calculate_totals_bank_receipt(receipt)
		receipt.insert(ignore_permissions=True)
		receipt.submit()
		self.documents.append({"doctype": receipt.doctype, "name": receipt.name})
		self.income += flt(receipt.document_amount) * flt(receipt.exchange_rate) / (flt(receipt.exchange_multiplicity) or 1)

	# ---- щокварталу: ЄСВ, сплата податків, декларація

	def taxes(self):
		from beeone_app.tax_reporting import fop_receipt, fop_taxes
		from beeone_app.tax_reporting.doctype.ssc_self_calculation.ssc_self_calculation import create_for_quarter

		quarters = _tax_period_quarters(self.start, self.today)
		for year, quarter in quarters:
			name = create_for_quarter(self.org, year, quarter)
			self.documents.append({"doctype": "SSC Self Calculation", "name": name})
		self.quarters = quarters
		if not quarters:
			return
		# сплачено все, строк чого минув: демо не має «прострочено»; що ще в строк — лишається «до сплати»
		for year in sorted({y for y, _q in quarters}):
			for row in fop_taxes.obligations(self.org, year, on=self.today):
				if getdate(row["deadline"]) >= self.today or row["due"] <= 0:
					continue
				paid = fop_receipt.mark_paid(self.org, row["charge_kind"], row["tax_period"])
				self.documents.append({"doctype": "Bank Payment", "name": paid["payment"]})

	def treasury(self):
		"""Реквізити одержувача ЄП, ВЗ і ЄСВ: рахунки казначейства, які квитанція бере, не просячи ввести рахунок."""
		from beeone_app.tax_reporting import fop_receipt

		recipient, code = TREASURY_RECIPIENT
		for kind, suffix in TREASURY_ACCOUNTS.items():
			fop_receipt.save_requisites(self.org, kind, _treasury_iban(code + suffix), recipient, code)

	def declaration(self):
		"""Декларації `ep_fop` за всі завершені квартали подано й прийнято (не «Готова до перевірки»); повертає останню."""
		from beeone_app.tax_reporting import e_filing, fop_declaration

		name = None
		for year, quarter in self.quarters:
			name = fop_declaration.prepare(self.org, year, quarter)
			doc = frappe.get_doc("Regulated Report", name)
			if doc.docstatus == 0:
				doc.submit()
			# подання в ДПС і квитанція в демо імітуються: підпису КЕП немає
			e_filing._set_source_state("Regulated Report", name, "registered", f"{int(REGISTRATION_NUMBER) + len(self.documents)}")
			self.documents.append({"doctype": "Regulated Report", "name": name})
		return name

	def run(self) -> dict:
		self.prepare()
		self.treasury()
		for index in range(12):
			self.month(index)
		self.open_invoices()
		self.taxes()
		report = self.declaration()
		return {"documents": self.documents, "declaration": report, "income": flt(self.income, 2), "currency_rates": self.rates}


def generate(created, seed) -> dict:
	"""Демо ФОП на вже створеній організації (`first_run._create`); повертає документи, декларацію й суму надходжень."""
	return FopDemo(created, seed).run()


def check(result) -> dict:
	"""Усі документи проведені: 12 актів і оплат, 14 рахунків (12 оплачених + 2 відкриті, T-3100), у книзі доходів лише
	надходження демо, декларація прийнята."""
	from beeone_app.money import fop_income

	documents = result.get("documents") or []
	posted = [d for d in documents if frappe.db.get_value(d["doctype"], d["name"], "docstatus") == 1]
	counts = {doctype: sum(d["doctype"] == doctype for d in documents)
		for doctype in ("Sales Invoice for Payment", "Service Act", "Bank Receipt")}
	declaration = result.get("declaration")
	accepted = bool(declaration) and frappe.db.get_value("Regulated Report", declaration, "status") == "accepted"
	book = fop_income.income_total(result["organization"], "1900-01-01", "2999-12-31")
	return {"ok": len(posted) == len(documents) and counts == {"Sales Invoice for Payment": 14, "Service Act": 12, "Bank Receipt": 12} and accepted
		and flt(book, 2) == flt(result.get("income"), 2),
		"posted": len(posted), "income": flt(book, 2), "declaration": declaration}
