# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перший запуск порожньої бази: кроки майстра і демодані (T-2731, docs/адміністрування/перший-запуск.md).

Щойно встановлена база має план рахунків, ставки ПДВ і валюту, але не має організації, облікової політики, складу, каси й
одиниць виміру — без них не провести жодного документа. Екран першого запуску, сторінку «Початкове налаштування»
(`/app/beeone-setup`) і фонове завантаження демо дає ядро (`frappe.beeone.setup`, `frappe.beeone.demo`); застосунок
підключається хуками:

- `beeone_setup_steps` → `setup_steps`: п'ять кроків майстра; кроки 1–4 перевіряють і запам'ятовують відповіді, крок 5
  створює все в одній транзакції (`create`); після створення організації кроки більше не потрібні;
- `beeone_demo` → `demo_provider`: демонстраційна організація з довідниками й проведеними документами поточного місяця.

	bench --site <site> beeone demo --app beeone_app            # завантажити; --delete-only — видалити
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, get_first_day, getdate, now_datetime, nowdate

from beeone_app.company.settings import DOCTYPE as SETTINGS

ANSWERS_KEY = "beeone_first_run_answers"
DEMO_TAG = "beeone-demo"
KINDS = ("legal_entity", "individual_entrepreneur")
TAX_SYSTEMS = ("general", "simplified_1", "simplified_2", "simplified_3", "simplified_4")
# можливості, які пропонує крок 5 майстра
OPTIONS = (
	("use_vat_accounting", "Облік ПДВ"),
	("use_payroll", "Зарплата і кадри"),
	("use_fixed_assets", "Основні засоби"),
	("use_retail", "Роздрібна торгівля"),
	("use_crm", "CRM"),
	("use_production", "Виробництво"),
	("use_multiple_organizations", "Кілька організацій"),
	("use_multi_currency", "Облік у валютах"),
)
OPTION_FIELDS = tuple(o for o, _label in OPTIONS)
# підписи значень у списках майстра (Select ядра показує саме значення)
KIND_LABELS = {"legal_entity": "Юридична особа (ТОВ)", "individual_entrepreneur": "ФОП"}
TAX_LABELS = {"general": "Загальна система", "simplified_1": "Єдиний податок, 1 група",
	"simplified_2": "Єдиний податок, 2 група", "simplified_3": "Єдиний податок, 3 група",
	"simplified_4": "Єдиний податок, 4 група"}
MODE_LABELS = {"simple": "Простий режим ФОП (рекомендовано)", "full": "Повний облік"}
# єдиний податок 1–2 групи: ставку встановлює місцева рада (ПКУ п. 293.2), не більше граничної з Tax Parameter
COUNCIL_PARAMETERS = {"simplified_1": "ep1_rate", "simplified_2": "ep2_rate"}
COUNCIL_COMMENT = "Рішення місцевої ради"
PERIOD_LABELS = {"month": "Щомісяця", "quarter": "Щокварталу"}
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
# масштаб `fop` (T-2902): ФОП 3 групи без ПДВ у простому режимі; облікова валюта гривня, USD — рахунок іноземного клієнта
FOP_DEMO = {
	"kind": "individual_entrepreneur",
	"title": "ФОП «Демо Розробник»",
	"proprietor_name": "Розробник Демо Іванович",
	"legal_address": "м. Київ, вул. Програмістів, 3",
	"tax_system": "simplified_3",
	"vat_payer": 0,
	"mode": "simple",
	"warehouse": "Основний склад",
	"department": "Офіс",
	"cash_box": "Основна каса",
	"iban": "UA143000010000026001234567890",
	"bank_title": "Демобанк",
	"options": ["use_multi_currency"],
}


def _empty() -> bool:
	return not frappe.db.count("Organization")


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
	if v.tax_system.startswith("simplified"):
		# типова ставка групи: 1 — 10 % і 2 — 20 % (від прожиткового мінімуму / мінімальної зарплати), 3 — 5 % або 3 % з ПДВ,
		# 4 — ставка за гектар (0,95 %)
		group = v.tax_system[-1]
		v.single_tax_rate = flt(v.single_tax_rate) or {"1": 10, "2": 20, "3": 3 if v.vat_payer else 5, "4": 0.95}[group]
		if v.single_tax_rate <= 0 or v.single_tax_rate > 100:
			frappe.throw(_("Ставка єдиного податку має бути від 0 до 100 %"))
	else:
		v.single_tax_rate = None
	if v.vat_payer:
		if v.tax_system in ("simplified_1", "simplified_2"):
			frappe.throw(_("Платник єдиного податку 1–2 групи не може бути платником ПДВ"))
		v.vat_number = _digits(v.vat_number)
		if len(v.vat_number) not in (10, 12) or not v.vat_number.isdigit():
			frappe.throw(_("ІПН платника ПДВ має містити 10 або 12 цифр"))
		v.vat_return_periodicity = v.vat_return_periodicity or "month"
		if v.vat_return_periodicity == "quarter" and v.tax_system != "simplified_3":
			frappe.throw(_("Квартальна декларація з ПДВ доступна лише платникам єдиного податку 3 групи"))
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
	v.mode = _code(MODE_LABELS, v.mode) if v.mode else "full"
	if v.mode not in MODE_LABELS:
		frappe.throw(_("Невідомий режим обліку: {0}").format(v.mode))
	# простий режим — лише ФОП на єдиному податку 1–3 групи без ПДВ (docs/фоп/режим-фоп.md)
	if not (fop and v.tax_system in ("simplified_1", "simplified_2", "simplified_3") and not v.vat_payer):
		v.mode = "full"
	# порожньо (0) — ставка не перевизначається, діє гранична
	v.council_rate = (flt(v.council_rate) or None) if fop and v.tax_system in COUNCIL_PARAMETERS else None
	if v.council_rate is not None:
		from beeone_app.company.tax_parameters import tax_parameter

		limit = tax_parameter(COUNCIL_PARAMETERS[v.tax_system], None, v.accounting_start_date)
		if v.council_rate < 0 or v.council_rate > flt(limit if limit is not None else 100):
			frappe.throw(_("Ставка за рішенням ради має бути від 0 до {0} %").format(flt(limit if limit is not None else 100)))
	options = v.options or []
	if isinstance(options, str):
		options = json.loads(options)
	unknown = [o for o in options if o not in OPTION_FIELDS]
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
	# база одразу після `bench new-site` без `migrate` їх ще не має (`deploy/` робить `migrate` — там це не потрібно)
	if not all(frappe.db.count(doctype) for doctype in ("UOM", "Supplier Order State", "Earning Deduction Kind", "Work Schedule")):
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
		"tax_system": v.tax_system, "vat_payer": v.vat_payer, "cost_method": "fifo", "single_tax_rate": v.single_tax_rate}
	if v.vat_payer:
		policy["vat_return_periodicity"] = v.vat_return_periodicity
	if fop:
		# ФОП сплачує ЄСВ за себе (пільгу з підставою вказують в обліковій політиці пізніше)
		policy.update(ssc_self_payer=1, ssc_base_kind="minimum")
	frappe.get_doc(policy).insert(ignore_permissions=True)
	if not fop:
		# ФОП регламентований бухоблік не веде: політики бухобліку немає
		frappe.get_doc({"doctype": "Ledger Policy", "organization": org.name, "period": v.accounting_start_date,
			"ledger_enabled": 1, "statement_form": "small", "result_closing_period": "year"}).insert(ignore_permissions=True)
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
	# the offer «Зробити касу/рахунок основним?» of the first cash box and account is answered here already
	frappe.clear_messages()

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
	if v.mode == "simple":
		# T-2886: простий режим вимикає опції кроку 5 (вони ігноруються)
		from beeone_app.company import fop_mode

		fop_mode.enable(org.name)
	if v.council_rate is not None:
		frappe.get_doc({"doctype": "Tax Parameter", "parameter": COUNCIL_PARAMETERS[v.tax_system], "organization": org.name,
			"valid_from": v.accounting_start_date, "value": v.council_rate, "comment": COUNCIL_COMMENT}).insert(
			ignore_permissions=True)
	frappe.db.set_default(ANSWERS_KEY, None)
	return {"organization": org.name, "warehouse": warehouse, "department": department, "cash_box": cash_box,
		"bank_account": bank_account}


def create(values) -> dict:
	"""Організація, політики, склад, підрозділ, каса, банківський рахунок і налаштування — за відповідями майстра."""
	return _create(validate(values))


# ---------------------------------------------------------------- кроки майстра ядра (хук beeone_setup_steps)


def _answers() -> dict:
	return json.loads(frappe.db.get_default(ANSWERS_KEY) or "{}")


def _remember(values: dict):
	frappe.db.set_default(ANSWERS_KEY, json.dumps({**_answers(), **values}, ensure_ascii=False, default=str))


def _code(labels: dict, label):
	"""Значення за підписом списку (Select ядра) — або саме значення."""
	return next((k for k, v in labels.items() if v == label), label)


def _defaults() -> dict:
	return {"kind": "legal_entity", "tax_system": "general", "vat_return_periodicity": "month",
		"accounting_start_date": str(get_first_day(nowdate())), "accounting_currency": "UAH",
		"mode": "simple", "warehouse": _("Основний склад"), "department": _("Основний підрозділ"), "cash_box": _("Основна каса")}


def _merged(values=None) -> dict:
	"""Відповіді попередніх кроків + поточного, у значеннях документів."""
	data = {**_defaults(), **_answers(), **(values or {})}
	data["kind"] = _code(KIND_LABELS, data.get("kind"))
	data["tax_system"] = _code(TAX_LABELS, data.get("tax_system"))
	data["vat_return_periodicity"] = _code(PERIOD_LABELS, data.get("vat_return_periodicity"))
	data["mode"] = _code(MODE_LABELS, data.get("mode"))
	return data


def load_answers() -> dict:
	"""Значення кроку: відповіді, підписи списків."""
	data = _merged()
	return {**data, "kind": KIND_LABELS.get(data["kind"]), "tax_system": TAX_LABELS.get(data["tax_system"]),
		"vat_return_periodicity": PERIOD_LABELS.get(data["vat_return_periodicity"]), "mode": MODE_LABELS.get(data["mode"]),
		**{o: cint(o in (data.get("options") or [])) for o in OPTION_FIELDS}}


# помилка перевірки → поле кроку, яке її підсвічує (за початком повідомлення)
ERROR_FIELDS = (
	("Вкажіть назву", "title"), ("ЄДРПОУ", "code"), ("РНОКПП", "code"), ("Код ЄДРПОУ", "code"), ("Вкажіть ПІБ", "proprietor_name"),
	("Невідомий вид", "kind"), ("Невідома система", "tax_system"), ("Ставка єдиного", "single_tax_rate"), ("Юридична особа не може", "tax_system"),
	("Єдиний податок 4", "tax_system"), ("Платник єдиного", "vat_payer"), ("ІПН", "vat_number"), ("Квартальна", "vat_return_periodicity"), ("Немає валюти", "accounting_currency"),
	("IBAN", "iban"), ("Ставка за рішенням", "council_rate"), ("Невідомий режим", "mode"),
)


def check_answers(values: dict) -> dict:
	"""{поле: повідомлення} помилки відповідей на цей момент; поле іншого кроку — загальна помилка кроку."""
	try:
		validate(_merged(values))
	except frappe.ValidationError as e:
		frappe.clear_last_message()
		message = str(e)
		field = next((f for start, f in ERROR_FIELDS if message.startswith(start)), "")
		return {field if field in values else "": message}
	return {}


def save_answers(values: dict):
	"""Кроки 1–4: перевірити всі відповіді на цей момент (помилка — до запису) і запам'ятати їх."""
	data = _merged(values)
	validate(data)
	_remember({k: v for k, v in data.items() if k != "options"})


def save_options(values: dict):
	"""Крок 5: створити все в одній транзакції."""
	data = _merged({k: v for k, v in values.items() if k not in OPTION_FIELDS})
	data["options"] = [o for o in OPTION_FIELDS if cint(values.get(o))]
	create(data)


def fop_signup() -> bool:
	"""Сайт ФОП (реєстрація на beeone.tech/fop/: тариф «ФОП …» у хмарі або опція сайту `beeone_fop_signup`):
	перший запуск — один крок «Ваш ФОП» замість кроків для підприємства."""
	if cint(frappe.conf.get("beeone_fop_signup")):
		return True
	try:
		from frappe.beeone import plan_limits

		return "ФОП" in (plan_limits.plan_name() or "")
	except Exception:
		return False


def setup_needed() -> bool:
	return _empty() and not fop_signup()


def fop_setup_needed() -> bool:
	return _empty() and fop_signup()


FOP_GROUPS = {"simplified_3": "3 група — 5 % від доходу", "simplified_2": "2 група — фіксований податок",
	"simplified_1": "1 група — фіксований податок"}


def _fop_data(values=None) -> dict:
	"""Відповіді кроку «Ваш ФОП» → значення майстра: ФОП без ПДВ, простий режим, гривня, типові склад/підрозділ/каса."""
	v = {**(values or {})}
	name = " ".join(str(v.get("proprietor_name") or "").split())
	return {**_defaults(), "kind": "individual_entrepreneur", "title": f"ФОП {name}".strip(), "proprietor_name": name,
		"code": v.get("code"), "tax_system": _code(FOP_GROUPS, v.get("group")) or "simplified_3", "vat_payer": 0,
		"mode": "simple", "council_rate": v.get("council_rate"), "accounting_start_date": v.get("accounting_start_date"),
		"accounting_currency": "UAH", "iban": _digits(v.get("iban")).upper() or None, "bank_title": "", "options": []}


def fop_load() -> dict:
	answers = _answers()
	return {"proprietor_name": answers.get("proprietor_name"), "code": answers.get("code"),
		"group": FOP_GROUPS["simplified_3"], "accounting_start_date": str(getdate(nowdate()).replace(month=1, day=1))}


def fop_check(values: dict) -> dict:
	try:
		validate(_fop_data(values))
	except frappe.ValidationError as e:
		frappe.clear_last_message()
		message = str(e)
		field = next((f for start, f in ERROR_FIELDS if message.startswith(start)), "")
		field = {"tax_system": "group", "title": "proprietor_name"}.get(field, field)
		return {field if field in values else "": message}
	return {}


def fop_save(values: dict):
	"""Усе одразу: ФОП, облікова політика, каса, рахунок, простий режим; пошта власника сайту — пошта ФОП."""
	created = create(_fop_data(values))
	email = frappe.db.get_value("User", frappe.session.user, "email") if frappe.session.user != "Administrator" else None
	if email and "@" in email:
		frappe.db.set_value("Organization", created["organization"], "email", email)
	return created


def fop_boot(bootinfo=None):
	"""Сайт ФОП до першого запуску: регіональний крок ядра заповнюється сам (Україна, Київ, гривня, дати 31.12.2026),
	а стільниця показує вітання ФОП з кнопкою налаштування (`beeone_fop_setup`) — щоб не загубитися в порожній базі."""
	if not fop_setup_needed() or "System Manager" not in frappe.get_roles():
		return
	if bootinfo is not None:
		bootinfo["beeone_fop_setup"] = 1
	from frappe.beeone import setup

	state = setup.get_state()
	if state["wizard_done"] or "frappe.regional" in state["completed_steps"]:
		return
	setup.save_regional({"country": "Ukraine", "time_zone": "Europe/Kyiv", "currency": "UAH"})
	frappe.db.set_single_value("System Settings", "date_format", "dd.mm.yyyy")
	frappe.db.set_default("date_format", "dd.mm.yyyy")
	setup._store(completed_steps=[*state["completed_steps"], "frappe.regional"])
	frappe.db.commit()


def fop_mode_needed() -> bool:
	"""Крок «Як вам зручніше?»: порожня база і ФОП на єдиному податку 1–3 групи без ПДВ у збережених відповідях."""
	if not _empty() or fop_signup():
		return False
	data = _merged()
	return (data.get("kind") == "individual_entrepreneur" and data.get("tax_system") in ("simplified_1", "simplified_2",
		"simplified_3") and not cint(data.get("vat_payer")))


def setup_steps() -> list[dict]:
	common = {"load": "beeone_app.company.first_run.load_answers", "needed": "beeone_app.company.first_run.setup_needed",
		"validate": "beeone_app.company.first_run.check_answers",
		"save": "beeone_app.company.first_run.save_answers"}

	def select(fieldname, label, labels, reqd=1):
		return {"fieldname": fieldname, "fieldtype": "Select", "label": label, "reqd": reqd,
			"options": "\n".join(labels.values())}

	return [
		{"id": "beeone_app.fop_start", "order": 20, "title": _("Ваш ФОП"),
			"description": _("Кілька даних — і все готово: книга доходів, податки, декларація"),
			"load": "beeone_app.company.first_run.fop_load", "needed": "beeone_app.company.first_run.fop_setup_needed",
			"validate": "beeone_app.company.first_run.fop_check", "save": "beeone_app.company.first_run.fop_save", "fields": [
				{"fieldname": "proprietor_name", "fieldtype": "Data", "label": _("Прізвище, ім'я, по батькові"), "reqd": 1},
				{"fieldname": "code", "fieldtype": "Data", "label": _("РНОКПП (ідентифікаційний код, 10 цифр)"), "reqd": 1},
				select("group", _("Група єдиного податку"), FOP_GROUPS),
				{"fieldname": "council_rate", "fieldtype": "Percent",
					"label": _("Для 1–2 групи: ставка за рішенням ради, % (порожньо — гранична)")},
				{"fieldname": "accounting_start_date", "fieldtype": "Date", "label": _("Вести облік з"), "reqd": 1},
				{"fieldname": "iban", "fieldtype": "Data", "label": _("IBAN рахунку ФОП (можна додати пізніше)")},
			]},
		{**common, "id": "beeone_app.organization", "order": 20, "title": _("Організація"),
			"description": _("ТОВ або ФОП, коди й адреса"), "fields": [
				select("kind", _("Вид"), KIND_LABELS),
				{"fieldname": "title", "fieldtype": "Data", "label": _("Назва"), "reqd": 1},
				{"fieldname": "code", "fieldtype": "Data", "label": _("ЄДРПОУ (ТОВ) або РНОКПП (ФОП)"), "reqd": 1},
				{"fieldname": "proprietor_name", "fieldtype": "Data", "label": _("ПІБ підприємця (для ФОП)")},
				{"fieldname": "legal_address", "fieldtype": "Small Text", "label": _("Юридична адреса")},
			]},
		{**common, "id": "beeone_app.taxes", "order": 30, "title": _("Оподаткування"),
			"description": _("Система оподаткування і ПДВ"), "fields": [
				select("tax_system", _("Система оподаткування"), TAX_LABELS),
				{"fieldname": "single_tax_rate", "fieldtype": "Percent",
					"label": _("Ставка єдиного податку, % (порожньо — типова для групи)")},
				{"fieldname": "vat_payer", "fieldtype": "Check", "label": _("Платник ПДВ")},
				{"fieldname": "vat_number", "fieldtype": "Data", "label": _("ІПН платника ПДВ")},
				select("vat_return_periodicity", _("Декларація з ПДВ"), PERIOD_LABELS, reqd=0),
			]},
		{**common, "id": "beeone_app.fop_mode", "order": 35, "title": _("Як вам зручніше?"),
			"description": _("Простий режим лишає в меню лише потрібне ФОП; його можна змінити пізніше"),
			"needed": "beeone_app.company.first_run.fop_mode_needed", "fields": [
				select("mode", _("Режим обліку"), MODE_LABELS),
				{"fieldname": "council_rate", "fieldtype": "Percent",
					"label": _("Ставка ЄП за рішенням ради, % (лише 1–2 групи; порожньо — гранична)")},
			]},
		{**common, "id": "beeone_app.start", "order": 40, "title": _("Початок обліку"),
			"description": _("Залишки вводяться на день перед цією датою"), "fields": [
				{"fieldname": "accounting_start_date", "fieldtype": "Date", "label": _("Дата початку обліку"), "reqd": 1},
				{"fieldname": "accounting_currency", "fieldtype": "Link", "options": "Currency",
					"label": _("Валюта обліку"), "reqd": 1},
			]},
		{**common, "id": "beeone_app.places", "order": 50, "title": _("Склад, каса, банк"),
			"description": _("IBAN — необов'язково"), "fields": [
				{"fieldname": "warehouse", "fieldtype": "Data", "label": _("Склад"), "reqd": 1},
				{"fieldname": "department", "fieldtype": "Data", "label": _("Підрозділ"), "reqd": 1},
				{"fieldname": "cash_box", "fieldtype": "Data", "label": _("Каса"), "reqd": 1},
				{"fieldname": "iban", "fieldtype": "Data", "label": _("IBAN рахунку")},
				{"fieldname": "bank_title", "fieldtype": "Data", "label": _("Назва банку")},
			]},
		{**common, "id": "beeone_app.options", "order": 60, "title": _("Можливості"),
			"description": _("Розділи, які потрібні; їх можна змінити в «Налаштуваннях обліку»"),
			"save": "beeone_app.company.first_run.save_options",
			"fields": [{"fieldname": o, "fieldtype": "Check", "label": _(label)} for o, label in OPTIONS]},
	]


# ---------------------------------------------------------------- демодані (хук beeone_demo)

# проведені документи демо — скасовуються й видаляються в цьому порядку
from beeone_app.company.demo_data import CATALOGS as EXTRA_CATALOGS

from beeone_app.company.demo_data.more import DOCUMENTS as MORE_DOCUMENTS, CATALOGS as MORE_CATALOGS

from beeone_app.company.demo_data.rare import DOCUMENTS as RARE_DOCUMENTS, CATALOGS as RARE_CATALOGS

from beeone_app.company.demo_data.commercial import DOCUMENTS as COMMERCIAL_DOCUMENTS, CATALOGS as COMMERCIAL_CATALOGS

from beeone_app.company.demo_data.extra import CATALOGS as EXTRA_CLASSIFIER_CATALOGS
from beeone_app.company.demo_data.closing import DOCUMENTS as CLOSING_DOCUMENTS
from beeone_app.company.demo_data.fop import DOCUMENTS as FOP_DOCUMENTS
from beeone_app.company.demo_data.extra_docs import DOCUMENTS as EXTRA_DOCUMENTS, ORDER_WAREHOUSE_CHAIN

# T-2848: закриття місяців скасовуються першими (спершу бухгалтерське, найновіший місяць раніше), потім їхні документи
DEMO_DOCUMENTS = FOP_DOCUMENTS + CLOSING_DOCUMENTS + EXTRA_DOCUMENTS + COMMERCIAL_DOCUMENTS + RARE_DOCUMENTS + MORE_DOCUMENTS + ["Reconciliation Act", "POS Receipt", "POS Shift", "Tax Invoice", "Incoming Tax Invoice", "Sales Invoice for Payment", "Supplier Invoice for Payment", "Task Entry", "CRM Event", "Budget", "Price Setting", "Payment Request",
	"Cash Payment", "Bank Payment", "Cash Receipt", "Bank Receipt", "Delivery Registry", "Express Waybill", "Payroll Statement", "Payroll Accrual",
	"Vacation", "Sick Leave", "Business Trip", "Vacation Schedule", "Staffing Table", "Hire Transfer Dismissal",
	*ORDER_WAREHOUSE_CHAIN, "Asset Acquisition", "Service Act", "Purchase Receipt",
	"Production Order", "Customer Order", "Supplier Order"]
# довідники демо — видаляються після документів у цьому порядку (doctype, дерево з lft; групи демо не створює)
DEMO_CATALOGS = [("Ledger Account Mapping", False), ("Delivery Recipient", False), ("Delivery Service Setting", False), ("Delivery Warehouse", False), ("Delivery City", False)] + [(d, False) for d in EXTRA_CLASSIFIER_CATALOGS] + COMMERCIAL_CATALOGS + [(d, False) for d in RARE_CATALOGS + MORE_CATALOGS] + [("Contact Info", False)] + [(d, False) for d in reversed(EXTRA_CATALOGS)] + [("Price Type", False), ("Employee", False), ("Individual", False),
	("Position", False), ("Bank Account", False), ("Counterparty Contract", False), ("Payment Terms", False), ("Counterparty", False), ("Item", False), ("UOM", False),
	("Ledger Account", False), ("Ledger Policy", False), ("Accounting Policy", False),  ("Cash Box", False),
	("Business Unit", False), ("Bank", False), ("Organization", False)]


def demo_generate(cfg, seed) -> dict:
	"""Демонстраційна організація (лише в порожній базі); усі створені записи позначаються тегом демо.

	`cfg.months` (масштаб `medium`, демо-сайт T-2780): облік починається за стільки місяців до поточного, і крім
	документів поточного місяця створюються документи всього цього періоду (`demo_site.generate_volume`)."""
	from frappe.beeone.demo import tag_records

	if not _empty():
		frappe.throw(_("Демодані завантажуються лише в порожню базу"))
	since = now_datetime()
	fop = cint((cfg or {}).get("fop"))
	values = {**FOP_DEMO, "code": _demo_tax_id(1)} if fop else dict(DEMO)
	months = cint((cfg or {}).get("months"))
	if fop:
		# 12 місяців, останній — поточний: рахунки, акти й оплати створює demo_data/fop.py
		values["accounting_start_date"] = str(get_first_day(add_months(nowdate(), -11)))
	elif months:
		values["options"] = list(OPTION_FIELDS)
		values["accounting_start_date"] = str(get_first_day(add_months(nowdate(), -months)))
	created = _create(validate(values))
	created["full_demo"] = bool(months)
	fop_result = {}
	if fop:
		from beeone_app.company.demo_data.fop import generate as generate_fop

		fop_result = generate_fop(created, seed)
		documents, volume = fop_result["documents"], []
	else:
		demo = _Demo(created)
		documents = demo.run()
		volume = []
	if months and not fop:
		from beeone_app.company.demo_site import generate_volume

		volume = generate_volume(demo, cfg, seed, values["accounting_start_date"])
		from beeone_app.company.demo_data import generate

		extra = generate(demo, seed)
		volume.extend(extra["documents"])
	for doctype in [*DEMO_DOCUMENTS, "Item Price", *(d for d, _tree in DEMO_CATALOGS)]:
		filters = {"creation": [">=", since]}
		# предвизначені елементи (база без `migrate` отримує їх тут же) — не демо
		if frappe.get_meta(doctype).has_field("predefined_id"):
			filters["predefined_id"] = ["is", "not set"]
		names = frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=0)
		if names:
			tag_records(DEMO_TAG, doctype, names)
	if fop:
		# курси валют — записи регістра: тег ставиться за іменами, створеними демо
		tag_records(DEMO_TAG, "Currency Rate", fop_result["currency_rates"])
		return {"organization": created["organization"], "fop": True, "documents": documents, "volume": volume,
			"declaration": fop_result["declaration"], "income": fop_result["income"]}
	return {"organization": created["organization"], "documents": documents, "volume": volume}


def demo_check(result) -> dict:
	if result.get("fop"):
		from beeone_app.company.demo_data.fop import check

		return check(result)
	posted = [d for d in result.get("documents") or [] if frappe.db.get_value(d["doctype"], d["name"], "docstatus") == 1]
	entries = frappe.db.count("Ledger Entry", {"organization": result.get("organization")})
	volume = result.get("volume") or []
	volume_posted = sum(frappe.db.get_value(d["doctype"], d["name"], "docstatus") == 1 for d in volume)
	return {"ok": len(posted) == len(result.get("documents") or []) == 12 and volume_posted == len(volume) and entries > 0,
		"posted": len(posted) + volume_posted, "ledger_entries": entries}


def demo_prepare():
    """T-3103: записи будь-якого власника й без тегу (рахунок чи акт Administrator, договір, який автоматично створив
    дохід відвідувача), що посилаються на демо-організацію, контрагента, договір чи рахунок, ділять долю демо:
    їм ставиться тег, і скидання скасовує й видаляє їх разом з демо в порядку залежностей. Інакше такий запис
    блокує видалення довідника (LinkExistsError) і скидання зупиняється. Недемо-записи без посилань на демо не чіпаються."""
    from frappe.beeone.demo import tag_records, tagged

    like = f"%{DEMO_TAG}%"

    def foreign(doctype, fields):
        meta = frappe.get_meta(doctype)
        names = set()
        for fieldname in fields:
            field = meta.get_field(fieldname)
            if not field or field.fieldtype != "Link" or field.options not in _DEMO_REFERENCES:
                continue
            targets = tagged(DEMO_TAG, field.options)
            if not targets:
                continue
            names.update(frappe.get_all(doctype, filters={fieldname: ["in", targets],
                "_user_tags": ["not like", like]}, pluck="name", limit_page_length=0))
            # _user_tags is NULL for records that were never tagged
            names.update(frappe.get_all(doctype, filters={fieldname: ["in", targets], "_user_tags": ["is", "not set"]},
                pluck="name", limit_page_length=0))
        if names:
            tag_records(DEMO_TAG, doctype, sorted(names))

    # договори — першими: документи можуть посилатися на договір, який щойно став демо
    foreign("Counterparty Contract", ("organization", "counterparty"))
    foreign("Bank Account", ("organization", "counterparty"))
    for doctype in dict.fromkeys(DEMO_DOCUMENTS):
        if frappe.db.exists("DocType", doctype) and not frappe.get_meta(doctype).istable:
            foreign(doctype, ("organization", "counterparty", "contract", "bank_account"))


_DEMO_REFERENCES = ("Organization", "Counterparty", "Counterparty Contract", "Bank Account")


def demo_before_cancel():
	"""Стани, які забороняють скасування, у синтетичних записах демо: імітована реєстрація ПН в ЄРПН.
	Підпису й відправлення в демо немає, тож скидаємо лише позначені записи (інші ПН не чіпаємо)."""
	from frappe.beeone.demo import tagged

	invoices = tagged(DEMO_TAG, "Tax Invoice")
	if invoices:
		frappe.db.set_value("Tax Invoice", {"name": ["in", invoices]}, {"erpn_status": "not_registered",
			"erpn_reg_number": None, "erpn_reg_date": None}, update_modified=False)
	# T-2902: оплата демо ФОП закриває рахунок: оплати скасовуються до рахунків (рахунок із проведеною оплатою не скасувати)
	invoices = tagged(DEMO_TAG, "Sales Invoice for Payment")
	if invoices:
		for name in frappe.get_all("Bank Receipt Payment Detail", filters={"parenttype": "Bank Receipt", "invoice": ["in", invoices]},
			pluck="parent", limit_page_length=0):
			receipt = frappe.get_doc("Bank Receipt", name)
			if receipt.docstatus == 1:
				receipt.flags.ignore_permissions = True
				receipt.cancel()
	# T-2902: декларація демо ФОП «прийнята» без реального подання; подану скасувати не можна, тож скидаємо лише позначені
	reports = tagged(DEMO_TAG, "Regulated Report")
	if reports:
		frappe.db.set_value("Regulated Report", {"name": ["in", reports]}, {"status": "filled", "dps_reg_number": None}, update_modified=False)


def demo_before_delete():
	"""Посилання на демо-організацію з налаштувань і її основні каса й рахунок не заважають видаленню; ціни — записи
	регістра (їх не видалити як документ), видаляються напряму."""
	from beeone_app.company.settings import clear_settings_cache
	from frappe.beeone.demo import tagged
	from beeone_app.money.bank_statement import delete_lines

	# T-2788: контрагент-посередник служби «Нова Пошта» — демо-запис; предвизначена служба лишається, посилання знімається
	nova_poshta = frappe.db.get_value("Delivery Provider", "nova_poshta", "counterparty") if frappe.db.exists("DocType", "Delivery Provider") else None
	if nova_poshta and frappe.db.exists("Counterparty", {"name": nova_poshta, "_user_tags": ["like", f"%{DEMO_TAG}%"]}):
		frappe.db.set_value("Delivery Provider", "nova_poshta", "counterparty", None, update_modified=False)

	# Пам'ять полів форм може посилатися на демобанк/склад навіть у давньому User Default.
	# Скидаємо лише посилання на записи, які належать цьому демонабору.
	catalogs = {d for d, _tree in DEMO_CATALOGS}
	fields = [f for f in frappe.get_meta("User Default").fields if f.fieldtype == "Link" and f.options in catalogs]
	for name in frappe.get_all("User Default", pluck="name", limit_page_length=0):
		defaults = frappe.get_doc("User Default", name)
		clear = {f.fieldname: None for f in fields if defaults.get(f.fieldname) and frappe.db.exists(
			f.options, {"name": defaults.get(f.fieldname), "_user_tags": ["like", f"%{DEMO_TAG}%"]})}
		if clear:
			frappe.db.set_value("User Default", name, clear, update_modified=False)
	# Предвизначений роздрібний покупець теж може отримати основний договір демо.
	# Очищення тільки посилань на позначені записи; інші значення не змінюються.
	for owner, fieldnames in (("Counterparty", ("main_contract", "main_bank_account", "responsible")),
		("Organization", ("main_cash_box", "main_bank_account", "own_counterparty", "pfu_counterparty")),
		("Business Unit", ("retail_price_type",))):
		meta = frappe.get_meta(owner)
		for fieldname in fieldnames:
			field = meta.get_field(fieldname)
			if field and field.fieldtype == "Link":
				names = tagged(DEMO_TAG, field.options)
				if names:
					frappe.db.set_value(owner, {fieldname: ["in", names]}, fieldname, None, update_modified=False)
	# T-2809: демоджерела видаляються раніше за контрагентів, а контрагент відвідувача (конвертація ліда) теж може
	# посилатися на демоджерело. Знімаються лише посилання на позначені джерела; LeadSource.on_trash не послаблюється.
	sources = tagged(DEMO_TAG, "Lead Source")
	if sources and frappe.get_meta("Counterparty").has_field("lead_source"):
		frappe.db.set_value("Counterparty", {"lead_source": ["in", sources]}, "lead_source", None, update_modified=False)
	# Історія стадій не є документом-реєстратором: прибираємо її до видалення демолідів.
	leads = tagged(DEMO_TAG, "Lead")
	if leads:
		frappe.db.delete("Lead Stage Register", {"lead": ["in", leads]})
	# Ліди відвідувачів уже видалені ядром; їхня історія може лишатися без реєстратора.
	if cint(frappe.conf.get("beeone_demo_mode")):
		employees = tagged(DEMO_TAG, "Employee")
		if employees:
			register = frappe.qb.DocType("Lead Stage Register")
			lead = frappe.qb.DocType("Lead")
			(frappe.qb.from_(register).delete().where(register.responsible.isin(employees)
				& register.lead.notin(frappe.qb.from_(lead).select(lead.name)))).run()

	# Незмінний журнал довідок скидається лише для явно позначених синтетичних записів.
	# Звичайне видалення довідок залишається забороненим контролером.
	for name in tagged(DEMO_TAG, "Employee Certificate"):
		frappe.delete_doc("Employee Certificate", name, force=1, ignore_permissions=True,
			ignore_on_trash=True, delete_permanently=True)
	# Рядки виписки видаляються штатною командою скасування завантаження.
	# Документи демо вже видалено; прибираємо лише посилання на них, а не на сторонні документи.
	for name in tagged(DEMO_TAG, "Bank Statement Line"):
		line = frappe.get_doc("Bank Statement Line", name)
		if line.document and not frappe.db.exists(line.document_type, line.document):
			line.db_set({"document_type": None, "document": None, "line_state": "new"}, update_modified=False)
	lines = tagged(DEMO_TAG, "Bank Statement Line")
	if lines:
		delete_lines(lines)
		if tagged(DEMO_TAG, "Bank Statement Line"):
			raise RuntimeError("Не вдалося видалити демонстраційні рядки виписки")
	frappe.db.delete("Item Price", {"_user_tags": ["like", f"%{DEMO_TAG}%"]})
	# Курси, введені вручну для демо, — записи регістра без реєстратора
	frappe.db.delete("Currency Rate", {"_user_tags": ["like", f"%{DEMO_TAG}%"]})
	for field in ("default_organization", "default_department", "default_warehouse", "default_sales_price_type"):
		frappe.db.set_single_value(SETTINGS, field, None)
	# посилання між довідниками демо (основні договір, рахунок, каса…) — інакше перевірка посилань не дає видалити
	for doctype, fields in (("Organization", ("main_cash_box", "main_bank_account", "own_counterparty", "pfu_counterparty")),
		("Counterparty", ("main_contract", "main_bank_account", "responsible")), ("Individual", ("counterparty",)),
		("Employee", ("department", "position"))):
		tagged = {"_user_tags": ["like", f"%{DEMO_TAG}%"]}
		if frappe.db.count(doctype, tagged):
			frappe.db.set_value(doctype, tagged, dict.fromkeys(fields), update_modified=False)
	clear_settings_cache()


def demo_provider() -> dict:
	return {"app": "beeone_app", "tag": DEMO_TAG, "root_doctype": "Organization", "databases": ["postgres"],
		# the demo of the first-run screen is «small»: a site of a sole proprietor gets the demo of a sole proprietor
		"scales": {"small": {"fop": 1} if fop_signup() else {}, "medium": {"months": 3}, "fop": {"fop": 1}}, "documents": [d for d in DEMO_DOCUMENTS if d not in ("Bank Statement Line", "Employee Certificate")], "catalogs": DEMO_CATALOGS,
		"generate": demo_generate, "check": demo_check, "before_cancel": demo_before_cancel,
		"prepare": demo_prepare, "before_delete": demo_before_delete}

def _demo_tax_id(index):
	prefix = f"90000{index:04}"
	check = sum(int(n) * w for n, w in zip(prefix, (-1, 5, 7, 9, 4, 6, 10, 5, 7))) % 11 % 10
	return prefix + str(check)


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
		self.payment_terms()
		self.suppliers = [self.counterparty(t, "with_supplier", terms, line, is_supplier=1) for t, (terms, line) in
			zip(self.SUPPLIERS, ((self.terms[2], (50000, 0, 0)), (self.terms[0], (30000, 1, 15))))]
		self.customers = [self.counterparty(t, "with_customer", terms, line, is_customer=1) for t, (terms, line) in
			zip(self.CUSTOMERS, ((self.terms[1], (100000, 1, 30)), (self.terms[0], (20000, 0, 0))))]
		price_type = frappe.get_doc({"doctype": "Price Type", "title": "Роздрібна", "currency": self.currency,
			"rounding_method": "step_0_01", "for_sale": 1}).insert(ignore_permissions=True).name
		for item in self.items:
			frappe.get_doc({"doctype": "Item Price", "item": item.name, "price_type": price_type, "price": item.sell,
				"period": f"{self.start} 00:00:00"}).insert(ignore_permissions=True)
		frappe.db.set_single_value(SETTINGS, "default_sales_price_type", price_type)
		self.employees()

	def payment_terms(self):
		"""Умови оплати демо (T-2779): 100 % через 14 днів; 30 % передоплата + 70 % через 30 днів; 30/60/90 днів."""
		variants = (
			("100 % через 14 днів", [("credit", 100, "document_date", 14)]),
			("30 % передоплата + 70 % через 30 днів", [("prepayment", 30, "order_date", 0), ("credit", 70, "shipment_date", 30)]),
			("Рівними частинами 30/60/90 днів", [("credit", 33.33, "document_date", 30), ("credit", 33.33, "document_date", 60),
				("credit", 33.34, "document_date", 90)]),
		)
		self.terms = [frappe.get_doc({"doctype": "Payment Terms", "terms_name": title, "stages": [
			{"stage_kind": kind, "payment_percent": percent, "date_base": base, "offset_days": days}
			for kind, percent, base, days in stages]}).insert(ignore_permissions=True).name for title, stages in variants]

	def counterparty(self, title, contract_kind, terms=None, line=None, **flags):
		doc = frappe.get_doc({"doctype": "Counterparty", "counterparty_name": title, "counterparty_kind": "legal_entity",
			"is_group": 0, **flags}).insert(ignore_permissions=True)
		# кредитна лінія у валюті обліку: ліміт, контроль прострочення, допустимі дні (режим — попередження)
		lines = [{"currency": self.currency, "credit_limit": line[0], "control_overdue": line[1],
			"allowed_overdue_days": line[2], "control_mode": "warning"}] if line else []
		contract = frappe.get_doc({"doctype": "Counterparty Contract", "counterparty": doc.name, "organization": self.org,
			"contract_kind": contract_kind, "contract_date": str(add_days(self.start, -30)),
			"settlement_currency": self.currency, "settlement_mode": "by_contract", "payment_terms": terms,
			"credit_lines": lines}).insert(ignore_permissions=True)
		return frappe._dict(name=doc.name, contract=contract.name)

	def employees(self):
		people = (
			("0001", "Бджолярчук", "Олена", "Петрівна", "female", "1985-04-12", "3123456789", self.c.department, 30000,
				"Директор"),
			("0002", "Медовик", "Андрій", "Іванович", "male", "1992-09-03", "2987654320", self.sales_department, 22000,
				"Менеджер з продажу"),
		)
		if self.c.get("full_demo"):
			people += tuple((f"{i:04}", last, first, "Олександрівна" if gender == "female" else "Олександрович",
				gender, "1990-05-15", _demo_tax_id(i), self.c.department, salary, position)
				for i, (last, first, gender, salary, position) in enumerate((
					("Квіткова", "Марія", "female", 26000, "Бухгалтер"),
					("Сотник", "Іван", "male", 24000, "Комірник"),
					("Липова", "Наталія", "female", 21000, "Касир"),
					("Рамченко", "Олег", "male", 25000, "Майстер виробництва"),
					("Пасічна", "Ірина", "female", 22000, "Фасувальник"),
					("Медовий", "Тарас", "male", 23000, "Водій"),
					("Нектарна", "Світлана", "female", 20000, "Продавець"),
					("Вощенко", "Дмитро", "male", 24000, "Менеджер постачання"),
					("Лісова", "Оксана", "female", 21500, "Фасувальник"),
					("Польовий", "Максим", "male", 22500, "Експедитор"),
				), start=3))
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
		cash = doctype in ("Cash Receipt", "Cash Payment")
		self.submit({"doctype": doctype, "posting_date": self.day(n), "posting_time": time, "organization": self.org,
			**({"cash_box": self.c.cash_box, "accepted_from": "Касир", "issued_to": "Представник постачальника"} if cash else {"bank_account": self.c.bank_account}),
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
