# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Демо-сайт BeeOne (T-2780, docs/адміністрування/демо-сайт.md).

Механізм демо-режиму — у ядрі (`frappe.beeone.demo_mode`): вхід без пароля, перевірки на сервері, нічне скидання,
`bench beeone setup-demo`. Застосунок підключається хуком `beeone_demo_site` → `demo_site`:

- користувач «Демо» і його права: профіль доступу «Демо» (усі ролі обліку, без System Manager) і група «Демо»;
- що відвідувачам заборонено: групи й профілі доступу, налаштування обліку, обмін з банком, ПРРО, e-звітність і КЕП,
  M.E.Doc, обмін з 1С, розсилки (email, SMS, Telegram, Viber);
- обсяг демоданих демо-сайту (`medium`: три місяці документів — звіти мають тисячі рядків) — `generate_volume`.
"""

import frappe
from frappe.utils import add_days, cint, date_diff, getdate, nowdate

SIGNUP_URL = "https://beeone.tech/"
PROFILE = "Демо"
GROUP = "Демо"
# «Адміністратор» дається: поля його рівня доступу (позначка видалення складу, організації…) читають форми документів
# (відбори посилань); користувачі, групи доступу й налаштування заборонені демо-режимом на сервері незалежно від ролей.
# System Manager (ролі ядра) не дається.
EXCLUDED_ROLES = {"System Manager"}

BLOCKED_DOCTYPES = [
	# права
	"Access Profile", "Access Group",
	# налаштування обліку й завантаження курсів
	"BeeOne Settings", "Currency Rate Import", "Exchange Rule",
	# банк
	"Bank Exchange Format", "Bank Exchange Run", "Bank Statement Line",
	# ПРРО / РРО
	"Fiscal Device Setting",
	# e-звітність, КЕП, M.E.Doc
	"Employee Certificate", "Reporting Setting", "Signed Document", "MEDoc Form Map", "MEDoc Export Log", "MEDoc Document State",
	# обмін з 1С
	"OneC Sync Packet", "OneC Sync Issue", "OneC Ledger Check",
	# розсилки
	"Mailing Channel Setting", "Campaign Mailing",
]
BLOCKED_DELETE = ["Organization"]
BLOCKED_METHODS = [
	# обмін з банком (виписки з банку, платіжки в банк)
	"beeone_app.money.bank_exchange.*",
	"beeone_app.money.page.bank_exchange.*",
	"beeone_app.money.doctype.bank_exchange_run.*",
	"beeone_app.money.bank_statement.save_bank_settings",
	"beeone_app.money.bank_statement.fetch_from_bank",
	"beeone_app.money.doctype.payment_order.payment_order.send_to_bank*",
	# ПРРО, РРО, програма на ПК
	"beeone_app.retail.fiscalization.*",
	"beeone_app.retail.fiscal.*",
	"beeone_app.retail.agent.*",
	"beeone_app.retail.doctype.fiscal_device_setting.*",
	"beeone_app.retail.page.pos_workplace.pos_workplace.send_diagnostics",
	# e-звітність, КЕП, ЄРПН, M.E.Doc
	"beeone_app.tax_reporting.e_filing.*",
	"beeone_app.tax_reporting.integrations.*",
	"beeone_app.tax_reporting.medoc_*",
	"beeone_app.tax_reporting.page.regulated_reporting.regulated_reporting.send_to_dps",
	"beeone_app.tax_reporting.page.reporting_submission.*",
	"beeone_app.vat.integrations.*",
	# обмін з 1С
	"beeone_app.migration.*",
	"beeone_app.administration.doctype.onec_*",
	"beeone_app.administration.page.onec_*",
	# розсилки: email, SMS, Telegram, Viber
	"beeone_app.crm.mailing_service.*",
	"beeone_app.payroll.payslip_mailing.*",
	# завантаження класифікаторів і курсів з інтернету
	"beeone_app.company.doctype.bank.classifier_import.*",
	"beeone_app.company.doctype.economic_activity.classifier_import.*",
	"beeone_app.company.doctype.currency.classifier.*",
	"beeone_app.company.doctype.currency_rate_import.*",
]
HEAVY_METHODS = [
	"beeone_app.*.report.*",
	"beeone_app.*.page.*_report*",
]


# T-3096: the first desk of a visitor — the widgets of the manager (desk_widgets), sales, money, receivables
DESK_WIDGETS = [
	{"type": "beeone_app.sales_kpi", "size": "l"},
	{"type": "beeone_app.gross_margin", "size": "m"},
	{"type": "beeone_app.overdue_payments", "size": "m"},
	{"type": "beeone_app.debts", "size": "l"},
	{"type": "beeone_app.payment_plan", "size": "l"},
	{"type": "beeone_app.sales_dynamics", "size": "l"},
]


def demo_site() -> dict:
	return {
		"user": {"email": "demo@beeone.tech", "first_name": "Демо", "last_name": "BeeOne", "language": "uk"},
		"grant": grant,
		"blocked_doctypes": BLOCKED_DOCTYPES,
		"blocked_delete": BLOCKED_DELETE,
		"blocked_methods": BLOCKED_METHODS,
		"heavy_methods": HEAVY_METHODS,
		"scale": "medium",
		"signup_url": SIGNUP_URL,
		"desk_widgets": DESK_WIDGETS,
	}


def demo_roles() -> list[str]:
	from beeone_app.administration.setup_profiles import _application_roles, _usable

	return [r for r in _usable(_application_roles()) if r not in EXCLUDED_ROLES]


def grant(user: str):
	"""Профіль доступу «Демо» (усі ролі обліку, без System Manager; усі організації, склади, групи контрагентів) і
	група «Демо» з користувачем. Повторний виклик оновлює склад ролей."""
	from beeone_app.administration.setup_profiles import ACCESS_KINDS

	roles = demo_roles()
	if frappe.db.exists("Access Profile", PROFILE):
		profile = frappe.get_doc("Access Profile", PROFILE)
		profile.set("roles", [{"role": r} for r in roles])
	else:
		profile = frappe.get_doc({"doctype": "Access Profile", "profile_name": PROFILE,
			"description": "Демо-сайт: усі розділи обліку, без адміністрування", "roles": [{"role": r} for r in roles]})
	profile.set("access_kinds", [{"access_kind": kind, "all_allowed": 1} for kind in ACCESS_KINDS])
	profile.flags.ignore_permissions = True
	profile.save()
	if frappe.db.exists("Access Group", GROUP):
		group = frappe.get_doc("Access Group", GROUP)
		if user not in {row.user for row in group.users}:
			group.append("users", {"user": user})
	else:
		group = frappe.get_doc({"doctype": "Access Group", "group_name": GROUP, "profile": PROFILE,
			"users": [{"user": user}]})
	for flag in ("all_organizations", "all_warehouses", "all_counterparty_groups"):
		if group.meta.has_field(flag):
			group.set(flag, 1)
	group.flags.ignore_permissions = True
	group.save()
	frappe.clear_cache(user=user)


# ---------------------------------------------------------------- обсяг демо-сайту (scale medium)

ITEMS = (
	# назва, ціна закупівлі, ціна продажу
	("Мед гречаний, 0,5 кг", 80, 135), ("Мед гречаний, 1 кг", 150, 250), ("Мед липовий, 0,5 кг", 85, 140),
	("Мед липовий, 1 кг", 160, 265), ("Мед соняшниковий, 1 кг", 110, 185), ("Мед різнотрав'я, 1 кг", 130, 215),
	("Мед каштановий, 0,25 кг", 70, 120), ("Мед у стільниках, 0,3 кг", 120, 210), ("Крем-мед з малиною, 0,25 кг", 75, 130),
	("Крем-мед з чорницею, 0,25 кг", 75, 130), ("Перга, 100 г", 160, 270), ("Маточне молочко, 10 г", 180, 310),
	("Свічка воскова, 20 см", 40, 75), ("Набір свічок воскових, 6 шт", 190, 330), ("Бальзам з прополісом, 30 мл", 55, 95),
	("Настоянка прополісу, 50 мл", 45, 80), ("Подарунковий набір «Пасіка»", 320, 540), ("Подарунковий набір «Мала бджілка»", 210, 360),
	("Медовий пряник", 18, 35), ("Чай з медом і чебрецем", 60, 105), ("Горіхи в меду, 0,3 кг", 110, 190),
	("Вощина, 1 кг", 260, 390), ("Рамка вулика, 10 шт", 150, 240), ("Димар пасічника", 420, 650),
)
SUPPLIERS = ("ТОВ «Пасіка Полісся»", "ФГ «Золотий стільник»", "ТОВ «Бджолопром»", "ФОП Пасічник О. В.",
	"ТОВ «Свічковий двір»", "ТОВ «Пакування Плюс»")
CUSTOMERS = ("ТОВ «Еко-маркет»", "ТОВ «Фермерська лавка»", "ФОП Гречко І. М.", "ТОВ «Солодкий дім»",
	"ТОВ «Здорова родина»", "ТОВ «Кав'ярні Львова»", "ФОП Липа Н. С.", "ТОВ «Подарунки для всіх»", "ТОВ «Органік Київ»",
	"ТОВ «Смак Карпат»", "ФОП Бортник Р. П.", "ТОВ «Мережа Медок»", "ТОВ «Аптека Здоров'я»", "ТОВ «Чайна хата»",
	"ФОП Соловей Д. А.", "ТОВ «Сувеніри України»", "ТОВ «Пекарня Злагода»", "ТОВ «Вітамінка»")
CASH_LIMIT = 9000  # добовий ліміт готівкових розрахунків з контрагентом — 10 000 грн
MEDIUM = {"months": 3, "items": 60, "suppliers": 6, "customers": 18, "shipments": [2, 5], "lines": [2, 5],
	"receipt_every": 3, "paid_share": 0.75}


def generate_volume(demo, cfg: dict, seed: int, start) -> list[dict]:
	"""Документи демо-сайту від `start` до сьогодні: надходження кожні `receipt_every` робочих днів, `shipments`
	відвантажень на робочий день, оплати покупців (частка `paid_share`) і оплати постачальникам, поки є гроші на
	рахунку. Залишки товарів не стають від'ємними. `demo` — `first_run._Demo` після його документів."""
	from frappe.beeone.demo import make_rng

	rng = make_rng(seed)
	cfg = {**MEDIUM, **{k: v for k, v in (cfg or {}).items() if v is not None}}
	base = (demo.documents, demo.start, demo.items)
	demo.documents, demo.start = [], getdate(start)
	items = []
	try:
		items = _items(demo, cint(cfg["items"]))
		demo.items = items
		suppliers = [demo.counterparty(t, "with_supplier", demo.terms[0], None, is_supplier=1)
			for t in SUPPLIERS[: cint(cfg["suppliers"])]]
		customers = [demo.counterparty(t, "with_customer", demo.terms[1], (150000, 1, 30), is_customer=1)
			for t in CUSTOMERS[: cint(cfg["customers"])]]
		stock = [0] * len(items)
		bank = 0.0
		unpaid = []  # надходження, ще не оплачені постачальнику
		cash_days = set()  # (покупець, день): готівка від покупця — раз на день і в межах ліміту готівкових розрахунків
		workday = 0
		for n in range(date_diff(nowdate(), demo.start) + 1):
			if getdate(add_days(demo.start, n)).weekday() >= 5:
				continue
			if workday % cint(cfg["receipt_every"]) == 0:
				# перше надходження — усі товари, далі — частина асортименту
				picks = range(len(items)) if workday == 0 else rng.sample(range(len(items)), min(len(items), rng.randint(4, 8)))
				lines = [(i, rng.randint(20, 60)) for i in sorted(picks)]
				receipt = demo.receipt(n, "08:30:00", rng.choice(suppliers), lines)
				for i, qty in lines:
					stock[i] += qty
				unpaid.append(receipt)
			workday += 1
			for k in range(rng.randint(*cfg["shipments"])):
				lines = []
				for i in rng.sample(range(len(items)), min(len(items), rng.randint(*cfg["lines"]))):
					qty = min(rng.randint(1, 10), stock[i])
					if qty:
						lines.append((i, qty))
						stock[i] -= qty
				if not lines:
					continue
				customer = rng.choice(customers)
				shipment = demo.shipment(n, f"{10 + k:02d}:00:00", customer, sorted(lines))
				if rng.random() < float(cfg["paid_share"]):
					cash = rng.random() < 0.2 and shipment.document_amount <= CASH_LIMIT and (customer.name, n) not in cash_days
					if cash:
						cash_days.add((customer.name, n))
					demo.money("Cash Receipt" if cash else "Bank Receipt", n, f"{10 + k:02d}:30:00", customer,
						shipment.document_amount, operation_kind="customer_payment", cash_flow_item=demo.cf_in)
					bank += 0 if cash else shipment.document_amount
			# оплата постачальнику найстарішого надходження, коли на рахунку досить грошей
			while unpaid and bank >= unpaid[0].document_amount:
				receipt = unpaid.pop(0)
				supplier = frappe._dict(name=receipt.counterparty, contract=receipt.contract)
				# оплата двома платежами за договором надходження (T-2851): так у medium-демо банківських оплат ≥ 10
				first = round(receipt.document_amount / 2, 2)
				for part, amount in enumerate((first, round(receipt.document_amount - first, 2))):
					demo.money("Bank Payment", n, f"17:{part * 30:02d}:00", supplier, amount,
						operation_kind="supplier_payment", cash_flow_item=demo.cf_out,
						payment_purpose=f"Оплата за товар, платіж {part + 1} з 2")
				bank -= receipt.document_amount
		return demo.documents
	finally:
		# номенклатура сайту лишається доступною наступним сценаріям (T-2785): базові позиції та всі позиції обсягу
		demo.documents, demo.start, demo.items = base[0], base[1], [*base[2], *items]


def _items(demo, count: int) -> list:
	from beeone_app.company.first_run import _uom
	from beeone_app.company.settings import get_setting

	uom = _uom()
	price_type = get_setting("default_sales_price_type")
	items = []
	groups = []
	for title in ("Мед і продукти бджільництва", "Подарунки та солодощі", "Інвентар пасічника"):
		parent = frappe.get_doc({"doctype": "Item", "item_name": title, "is_group": 1}).insert(ignore_permissions=True)
		for child in ("Стандартний асортимент", "Преміальна колекція"):
			group = frappe.get_doc({"doctype": "Item", "item_name": child, "is_group": 1,
				"parent_item": parent.name}).insert(ignore_permissions=True)
			groups.append(group.name)
	for n in range(count):
		title, buy, sell = ITEMS[n % len(ITEMS)]
		if n >= len(ITEMS):
			title += (" — подарункове пакування" if n < 2 * len(ITEMS) else " — сімейне пакування")
			buy, sell = buy * 2, sell * 2
		item = frappe.get_doc({"doctype": "Item", "item_name": title, "item_type": "stock", "stock_uom": uom,
			"vat_rate": demo.vat, "parent_item": groups[n % len(groups)]}).insert(ignore_permissions=True)
		items.append(frappe._dict(name=item.name, uom=uom, buy=buy, sell=sell))
		if price_type:
			frappe.get_doc({"doctype": "Item Price", "item": item.name, "price_type": price_type, "price": sell,
				"period": f"{demo.start} 00:00:00"}).insert(ignore_permissions=True)
	return items
