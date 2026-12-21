"""Довідники УТП → BeeOne. Порядок функцій у LOADERS — порядок залежностей."""

import frappe
from frappe.utils import cstr

from beeone_app.migration.utp.base import date, empty, enum, num, safe_code, text, upsert

CURRENCY_BY_CODE = {"980": "UAH", "840": "USD", "978": "EUR", "985": "PLN", "826": "GBP", "643": "RUB"}

VAT_RATES = {
	# значення СтавкиНДС → (vat_code, назва, вид, ставка)
	"НДС20": ("001", "20%", "taxable", 20),
	"НДС14": ("014", "14%", "taxable", 14),
	"НДС7": ("007", "7%", "taxable", 7),
	"НДС0": ("000", "0%", "taxable", 0),
	"БезНДС": ("901", "Без ПДВ", "exempt", 0),
	"НеНДС": ("902", "Не об'єкт ПДВ", "not_object", 0),
}

CONTRACT_KIND = {
	"СПокупателем": "with_customer",
	"СПоставщиком": "with_supplier",
	"СКомиссионером": "with_commission_agent",
	"СКомитентом": "with_consignor",
}


def short_code(ctx, r, doctype, prefix, width=9):
	"""Код до `width` символів: префікс + код 1С без провідних нулів; для вже завантаженого — його код."""
	existing = ctx.map.get(r["Ссылка"], doctype)
	if existing:
		return existing
	digits = safe_code(r["Код"]).lstrip("0") or "0"
	code = prefix + digits.zfill(width - len(prefix))
	if len(code) > width or frappe.db.exists(doctype, code):
		filler = "9" if not prefix else "X"
		i = 1
		while frappe.db.exists(doctype, prefix + filler + str(i).zfill(width - len(prefix) - 1)):
			i += 1
		code = prefix + filler + str(i).zfill(width - len(prefix) - 1)
	return code


def unique_title(ctx, r, doctype, parent_field):
	title = text(r["Наименование"], 140) or ("(без назви " + safe_code(r["Код"]) + ")")
	parent = ctx.ref(r.get("Родитель"), doctype)
	mine = ctx.map.get(r["Ссылка"], doctype)
	if frappe.db.exists(doctype, {"title": title, parent_field: parent, "name": ["!=", mine or ""]}):
		title = f"{title} ({safe_code(r['Код'])})"
	return title


def each(ctx, full_name, fn, groups_first=True):
	recs = ctx.pkg.all(full_name)
	if ctx.changed is not None:
		# обмін з 1С: лише записи пакета змін
		recs = [r for r in recs if (full_name, r["Ссылка"]["ref"]) in ctx.changed]
	if groups_first:
		recs = sorted(recs, key=lambda r: (not r.get("ЭтоГруппа"), depth(ctx, full_name, r)))
	for r in recs:
		try:
			fn(r)
			ctx.count(full_name)
		except Exception as e:
			frappe.db.rollback()
			if ctx.as_is and not isinstance(e, NotLoaded) and _as_is(ctx, fn, r, e):
				ctx.count(full_name)
				continue
			ctx.log("catalog", f"{full_name} {r.get('Код')} {r.get('Наименование')}", e)
		else:
			frappe.db.commit()


class NotLoaded(ValueError):
	"""Немає власника запису в BeeOne — «як є» записати нікуди."""


def _as_is(ctx, fn, r, err):
	"""Повтор запису довідника «як є» з приміткою про ваду; True — записано."""
	ctx.as_is_problem = cstr(err).strip()[:300] or type(err).__name__
	try:
		fn(r)
		frappe.db.commit()
		return True
	except Exception:
		frappe.db.rollback()
		return False
	finally:
		ctx.as_is_problem = None


def depth(ctx, full_name, r):
	d, p, seen = 0, r.get("Родитель"), set()
	byref = ctx.pkg.by_ref(full_name)
	while p and not empty(p) and p["ref"] not in seen:
		seen.add(p["ref"])
		d += 1
		p = (byref.get(p["ref"]) or {}).get("Родитель")
	return d


# ---------- контактна інформація ----------

def contact_index(ctx):
	if hasattr(ctx, "_contacts"):
		return ctx._contacts
	kinds = {r["Ссылка"]["ref"]: r["Наименование"] for r in ctx.pkg.all("Справочник.ВидыКонтактнойИнформации")}
	idx = {}
	for r in ctx.pkg.records("РегистрСведений.КонтактнаяИнформация"):
		idx.setdefault(r["Объект"]["ref"], []).append((enum(r["Тип"]), kinds.get((r.get("Вид") or {}).get("ref"), ""), r))
	ctx._contacts = idx
	return idx


def contacts_of(ctx, ref):
	return contact_index(ctx).get(ref["ref"], [])


def first_contact(ctx, ref, typ, word=None):
	for t, kind, r in contacts_of(ctx, ref):
		if t == typ and (not word or word in kind):
			return text(r.get("Представление"))
	return None


def contact_rows(ctx, ref, owner_type, owner):
	rows = []
	for i, (t, kind, r) in enumerate(contacts_of(ctx, ref), 1):
		k = kind.lower()
		if t == "Адрес":
			typ = "address"
			kd = "legal_address" if "юрид" in k else "delivery_address" if "доставк" in k else "postal_address" if "почтов" in k else "actual_address"
		elif t == "Телефон":
			typ = "phone"
			kd = "fax" if "факс" in k else "mobile_phone" if "мобил" in k else "work_phone"
		elif t == "АдресЭлектроннойПочты":
			typ, kd = "email", "email"
		elif t == "ВебСтраница":
			typ, kd = "web", "website"
		else:
			typ, kd = "other", "other"
		rows.append({
			"owner_type": owner_type, "owner": owner, "line_no": i, "kind": kd, "type": typ,
			"presentation": text(r.get("Представление"), 140), "comment": text(r.get("Комментарий"), 140),
		})
	return rows


def save_contacts(ctx, ref, owner_type, owner):
	if ctx.skip_children:
		return  # обмін з 1С: запис змінено в BeeOne — контакти теж не чіпаємо
	frappe.db.delete("Contact Info", {"owner_type": owner_type, "owner": owner})
	for row in contact_rows(ctx, ref, owner_type, owner):
		frappe.get_doc({"doctype": "Contact Info", **row}).insert(ignore_permissions=True)


# ---------- довідники ----------

def currencies(ctx):
	for r in ctx.pkg.all("Справочник.Валюты"):
		code = safe_code(r["Код"])
		cur = CURRENCY_BY_CODE.get(code)
		if not cur or not frappe.db.exists("Currency", cur):
			ctx.log("catalog", f"Валюта {code} {r['Наименование']}", "немає відповідної валюти")
			continue
		frappe.db.set_value("Currency", cur, "enabled", 1)
		ctx.map.set(r["Ссылка"], "Currency", cur)
	frappe.db.commit()


def vat_rate(ctx, value):
	"""Ім'я VAT Rate для значення перерахування СтавкиНДС (створює, якщо немає)."""
	v = enum(value) if isinstance(value, dict) else value
	if not v:
		return None
	cache = ctx.__dict__.setdefault("_vat", {})
	if v in cache:
		return cache[v]
	code, title, kind, rate = VAT_RATES.get(v, (v, v, "taxable", 0))
	name = frappe.db.get_value("VAT Rate", {"vat_kind": kind, "rate": rate}, "name") if kind == "taxable" else \
		frappe.db.get_value("VAT Rate", {"vat_kind": kind}, "name")
	if not name:
		doc = frappe.get_doc({"doctype": "VAT Rate", "vat_code": code, "vat_name": title, "vat_kind": kind, "rate": rate})
		doc.insert(ignore_permissions=True)
		name = doc.name
	cache[v] = name
	return name


def banks(ctx):
	def one(r):
		mfo = safe_code(r["Код"])
		vals = {"mfo": mfo, "title": text(r["Наименование"], 140), "edrpou": safe_code(r.get("КодПоЕДРПОУ")),
			"city": text(r.get("Город"), 140), "address": text(r.get("Адрес")), "phone": text(r.get("Телефоны"), 140),
			"is_active": 1, "deletion_mark": 0}
		if not ctx.map.get(r["Ссылка"]) and frappe.db.exists("Bank", mfo):
			ctx.map.set(r["Ссылка"], "Bank", mfo)
			if ctx.as_is_problem:
				return  # дубль банку класифікатора в 1С: реквізити класифікатора не переписуються
		upsert(ctx, r["Ссылка"], "Bank", vals, name=mfo)
	each(ctx, "Справочник.Банки", one, groups_first=False)


def organizations(ctx):
	codes = {}
	for r in ctx.pkg.records("РегистрСведений.КодыОрганизации"):
		codes[r["Организация"]["ref"]] = r  # останній за періодом
	vat = {r["Организация"]["ref"]: r.get("ПлательщикНДС") for r in ctx.pkg.records("РегистрСведений.СтатусыПлательщиковЕдиногоНалога")}

	def one(r):
		c = codes.get(r["Ссылка"]["ref"], {})
		is_fop = enum(r.get("ЮрФизЛицо")) == "ФизЛицо"
		address = first_contact(ctx, r["Ссылка"], "Адрес") or "—"
		person = ctx.get(r.get("ИндивидуальныйПредприниматель")) or {}
		vals = {
			"title": text(r["Наименование"], 140), "full_name": text(r.get("НаименованиеПолное") or r["Наименование"], 140),
			"proprietor_name": text(person.get("Наименование"), 140) if is_fop else None,
			"activity_start_date": date(c.get("Период")) or "2025-01-01" if is_fop else None,
			"legal_entity_kind": "individual_entrepreneur" if is_fop else "legal_entity",
			"code": safe_code(r["Код"]), "edrpou": None if is_fop else safe_code(c.get("КодПоЕДРПОУ")),
			"rnokpp": (safe_code(person.get("КодПоДРФО")) or safe_code(c.get("КодПоЕДРПОУ"))) if is_fop else None,
			"vat_number": safe_code(c.get("ИНН")) if len(safe_code(c.get("ИНН"))) == 12 else None,
			"legal_address": address, "phone": first_contact(ctx, r["Ссылка"], "Телефон"),
			"document_prefix": text(r.get("Префикс"), 10), "comment": text(r.get("Комментарий")),
		}
		name = upsert(ctx, r["Ссылка"], "Organization", vals, name=vals["code"])
		save_contacts(ctx, r["Ссылка"], "organization", name)
	each(ctx, "Справочник.Организации", one, groups_first=False)


def business_units(ctx):
	def warehouse(r):
		vals = {"code": short_code(ctx, r, "Business Unit", "С"), "title": text(r["Наименование"], 140), "is_group": int(bool(r.get("ЭтоГруппа"))),
			"parent_business_unit": ctx.ref(r.get("Родитель"), "Business Unit"),
			"deletion_mark": 0}
		if not r.get("ЭтоГруппа"):
			vals["unit_type"] = "warehouse"  # роздріб у BeeOne вимкнено; склади УТП ведуться як оптові
		if not ctx.map.get(r["Ссылка"], "Business Unit"):
			# T-2731: новий склад 1С, а склад з тією самою назвою в групі вже створили в BeeOne — це він (назва в групі
			# унікальна, інакше запис не вдався б)
			same = frappe.db.get_value("Business Unit", {"title": vals["title"], "is_group": vals["is_group"],
				"parent_business_unit": vals["parent_business_unit"] or ["is", "not set"]}, "name")
			mapped = same and frappe.db.sql("select 1 from utp_map where doctype='Business Unit' and docname=%s", same)
			if same and not mapped:
				ctx.map.set(r["Ссылка"], "Business Unit", same)
		mine = ctx.map.get(r["Ссылка"], "Business Unit")
		twin = frappe.db.get_value("Business Unit", {"title": vals["title"], "name": ["!=", mine or ""],
			"parent_business_unit": vals["parent_business_unit"] or ["is", "not set"]}, "is_group")
		if twin is not None and not vals["is_group"]:
			# у 1С група й склад з однією назвою в тій самій групі («Потреби складу»), у BeeOne назва в групі унікальна
			vals["title"] = text(vals["title"] + " (склад)", 140)
		upsert(ctx, r["Ссылка"], "Business Unit", vals, name=vals["code"])
	each(ctx, "Справочник.Склады", warehouse)

	def department(prefix):
		def one(r):
			vals = {"code": short_code(ctx, r, "Business Unit", prefix), "title": text(r["Наименование"], 140),
				"is_group": int(bool(r.get("ЭтоГруппа"))), "parent_business_unit": ctx.ref(r.get("Родитель"), "Business Unit"),
				"deletion_mark": 0}
			if not r.get("ЭтоГруппа"):
				vals["unit_type"] = "department"
			if ctx.as_is_problem and not ctx.map.get(r["Ссылка"], "Business Unit"):
				# підрозділ і підрозділ організації 1С з однією назвою — у BeeOne одна структурна одиниця
				same = frappe.db.get_value("Business Unit", {"title": vals["title"],
					"parent_business_unit": vals["parent_business_unit"] or ["is", "not set"]}, "name")
				if same:
					ctx.map.set(r["Ссылка"], "Business Unit", same)
					return
			upsert(ctx, r["Ссылка"], "Business Unit", vals, name=vals["code"])
		return one
	each(ctx, "Справочник.Подразделения", department("П"))
	each(ctx, "Справочник.ПодразделенияОрганизаций", department("ПО"))


def counterparties(ctx):
	def one(r):
		kind = enum(r.get("ЮрФизЛицо"))
		edrpou = safe_code(r.get("КодПоЕДРПОУ"))
		vals = {
			"code": safe_code(r["Код"]), "counterparty_name": text(r["Наименование"], 140),
			"is_group": int(bool(r.get("ЭтоГруппа"))), "parent_counterparty": ctx.ref(r.get("Родитель"), "Counterparty"),
			"deletion_mark": 0, "comment": text(r.get("Комментарий")),
		}
		if not r.get("ЭтоГруппа"):
			vals.update({
				"full_name": text(r.get("НаименованиеПолное") or r["Наименование"], 140),
				"counterparty_kind": "sole_proprietor" if len(edrpou) == 10 else ("legal_entity" if kind == "ЮрЛицо" else "individual"),
				"edrpou": edrpou or None, "itn": safe_code(r.get("ИНН")) or None,
				"is_customer": int(bool(r.get("Покупатель"))), "is_supplier": int(bool(r.get("Поставщик"))),
				"is_other_party": int(not r.get("Покупатель") and not r.get("Поставщик")),
				"main_phone": first_contact(ctx, r["Ссылка"], "Телефон"),
				"main_email": first_contact(ctx, r["Ссылка"], "АдресЭлектроннойПочты"),
				"legal_address": text(first_contact(ctx, r["Ссылка"], "Адрес", "Юрид"), 140) or None,
			})
		if not r.get("ЭтоГруппа"):
			from beeone_app.counterparties.codes import check_codes

			bad = check_codes(frappe._dict(vals))
			if bad:
				vals["comment"] = "\n".join(filter(None, [vals["comment"], "Коди з 1С: ЄДРПОУ " + (edrpou or "—") + ", ІПН " + (vals["itn"] or "—")]))
				for f in ("edrpou", "itn"):
					if vals[f] and check_codes(frappe._dict({"counterparty_kind": vals["counterparty_kind"], f: vals[f]})):
						vals[f] = None
		name = upsert(ctx, r["Ссылка"], "Counterparty", vals, name=vals["code"])
		if not r.get("ЭтоГруппа"):
			save_contacts(ctx, r["Ссылка"], "counterparty", name)
	each(ctx, "Справочник.Контрагенты", one)


def bank_accounts(ctx):
	def one(r):
		owner = ctx.map.target(r.get("Владелец"))
		if not owner:
			raise NotLoaded("власник не завантажений")
		bank = ctx.ref(r.get("Банк"), "Bank")
		if not bank and not ctx.as_is_problem:
			raise ValueError("банк рахунку в 1С не заповнено або його немає серед банків")
		iban = safe_code(r.get("НомерСчета")).upper()
		if not (iban.startswith("UA") and len(iban) == 29) and not ctx.as_is_problem:
			raise ValueError(f"номер рахунку „{iban}“ не IBAN")
		vals = {
			"code": short_code(ctx, r, "Bank Account", "Р"), "owner_type": "organization" if owner[0] == "Organization" else "counterparty",
			"owner_doctype": owner[0], "owner": owner[1], "iban": iban,
			"bank": bank, "currency": ctx.ref(r.get("ВалютаДенежныхСредств"), "Currency") or "UAH",
			"title": text(r["Наименование"], 140), "deletion_mark": 0,
			"is_closed": 0,
		}
		upsert(ctx, r["Ссылка"], "Bank Account", vals, name=vals["code"])
	each(ctx, "Справочник.БанковскиеСчета", one, groups_first=False)


def cash_boxes(ctx):
	def one(r):
		vals = {"code": short_code(ctx, r, "Cash Box", "К"), "title": text(r["Наименование"], 140),
			"organization": ctx.ref(r.get("Владелец"), "Organization"),
			"currency": ctx.ref(r.get("ВалютаДенежныхСредств"), "Currency") or "UAH",
			"deletion_mark": 0}
		upsert(ctx, r["Ссылка"], "Cash Box", vals, name=vals["code"])
	each(ctx, "Справочник.Кассы", one, groups_first=False)


def organization_links(ctx):
	for r in ctx.pkg.all("Справочник.Организации"):
		name = ctx.ref(r["Ссылка"], "Organization")
		if name:
			frappe.db.set_value("Organization", name, {
				"main_bank_account": ctx.ref(r.get("ОсновнойБанковскийСчет"), "Bank Account"),
				"main_cash_box": ctx.ref(r.get("ОсновнаяКасса"), "Cash Box"),
			})
	frappe.db.commit()


def accounting_policies(ctx):
	"""Облікова політика: схема оподаткування УТП (прибуток / ЄП) + платник ПДВ + ФІФО; ФОП без записів — ЄП 3 група."""
	schemes = {r["Ссылка"]["ref"]: r for r in ctx.pkg.all("Справочник.СхемыНалогообложения")}
	vat = {}
	for r in ctx.pkg.records("РегистрСведений.СтатусыПлательщиковЕдиногоНалога"):
		vat[(r["Организация"]["ref"], r["Период"][:10])] = bool(r.get("ПлательщикНДС"))
	rows = {}
	for r in ctx.pkg.records("РегистрСведений.УчетнаяПолитикаНалоговыйУчет"):
		sch = schemes.get((r.get("СхемаНалогообложения") or {}).get("ref"), {})
		rows[(r["Организация"]["ref"], r["Период"][:10])] = ("simplified_3" if sch.get("ЕдиныйНалог") else "general", bool(sch.get("НДС")))
	for (org_ref, day), payer in vat.items():
		rows.setdefault((org_ref, day), ("general", payer))
	for r in ctx.pkg.all("Справочник.Организации"):
		if not any(k[0] == r["Ссылка"]["ref"] for k in rows):
			rows[(r["Ссылка"]["ref"], "2025-01-01")] = ("simplified_3", False)
	# організація при створенні отримує «першу» політику з поточного місяця (company.policy.ensure_first_policy); вона
	# пізніша за записи 1С і перекривала б їх (2026-11: ВІМАКС ПРО «не платник ПДВ», ФОП на загальній системі) — прибрати
	for org_ref in {k[0] for k in rows}:
		org = ctx.map.get({"type": "Справочник.Организации", "ref": org_ref}, "Organization")
		if org:
			for name in frappe.get_all("Accounting Policy", filters={"organization": org, "comment": ["is", "not set"]}, pluck="name"):
				frappe.delete_doc("Accounting Policy", name, ignore_permissions=True, force=True)
	for (org_ref, day), (system, payer) in sorted(rows.items()):
		org = ctx.map.get({"type": "Справочник.Организации", "ref": org_ref}, "Organization")
		if not org or frappe.db.exists("Accounting Policy", {"organization": org, "valid_from": day}):
			continue
		try:
			frappe.get_doc({"doctype": "Accounting Policy", "organization": org, "valid_from": day, "tax_system": system,
				"single_tax_rate": 5 if system == "simplified_3" else None, "vat_payer": int(payer), "cost_method": "fifo",
				"vat_return_periodicity": "month" if payer else None,
				"ssc_self_payer": int(system != "general"), "ssc_base_kind": "minimum" if system != "general" else None,
				"comment": "Перенесено з 1С УТП"}).insert(ignore_permissions=True)
			frappe.db.commit()
		except Exception as e:
			frappe.db.rollback()
			ctx.log("catalog", f"Облікова політика {org} {day}", e)


def price_types(ctx):
	rounding = {"Окр0_01": "step_0_01", "Окр0_05": "step_0_05", "Окр0_1": "step_0_10", "Окр0_5": "step_0_50", "Окр1": "step_1",
		"Окр5": "step_5", "Окр10": "step_10", "Окр50": "step_50", "Окр100": "step_100"}
	recs = sorted(ctx.pkg.all("Справочник.ТипыЦенНоменклатуры"), key=lambda r: not empty(r.get("БазовыйТипЦен")))

	def one(r):
		dynamic = enum(r.get("СпособРасчетаЦены")) == "ПоПроцентнойНаценкеНаБазовыйТип" and not empty(r.get("БазовыйТипЦен"))
		vals = {"code": safe_code(r["Код"]), "title": text(r["Наименование"], 140),
			"currency": ctx.ref(r.get("ВалютаЦены"), "Currency") or "UAH", "amount_includes_vat": int(bool(r.get("ЦенаВключаетНДС"))),
			"for_sale": int(dynamic or "закуп" not in r["Наименование"].lower()), "for_purchase": int("закуп" in r["Наименование"].lower()),
			"is_dynamic": int(dynamic), "base_price_type": ctx.ref(r.get("БазовыйТипЦен"), "Price Type") if dynamic else None,
			"markup_percent": num(r.get("ПроцентСкидкиНаценки")) if dynamic else 0,
			"rounding_method": rounding.get(enum(r.get("ПорядокОкругления")), "step_0_01"),
			"disabled": 0}
		upsert(ctx, r["Ссылка"], "Price Type", vals)
	for r in recs:
		try:
			one(r)
			ctx.count("Справочник.ТипыЦенНоменклатуры")
			frappe.db.commit()
		except Exception as e:
			frappe.db.rollback()
			ctx.log("catalog", f"ТипЦен {r['Наименование']}", e)


def counterparty_price_types(ctx):
	def one(r):
		cp = ctx.ref(r.get("Владелец"), "Counterparty")
		if not cp:
			raise ValueError("власник порожній або не завантажений")
		if not frappe.db.get_value("Counterparty", cp, "is_supplier"):
			frappe.db.set_value("Counterparty", cp, {"is_supplier": 1, "is_other_party": 0})
		vals = {"code": safe_code(r["Код"]), "title": text(r["Наименование"], 140),
			"counterparty": cp,
			"currency": ctx.ref(r.get("ВалютаЦены"), "Currency") or "UAH",
			"amount_includes_vat": int(bool(r.get("ЦенаВключаетНДС"))), "disabled": 0}
		upsert(ctx, r["Ссылка"], "Counterparty Price Type", vals)
	each(ctx, "Справочник.ТипыЦенНоменклатурыКонтрагентов", one, groups_first=False)


def contracts(ctx):
	def one(r):
		kind = CONTRACT_KIND.get(enum(r.get("ВидДоговора")), "other")
		by_docs = r.get("ВестиПоДокументамРасчетовСКонтрагентом")
		if not ctx.ref(r.get("Владелец"), "Counterparty"):
			raise NotLoaded("контрагент-власник не завантажений")
		vals = {
			"contract_name": text(r["Наименование"], 140), "counterparty": ctx.ref(r.get("Владелец"), "Counterparty"),
			"organization": ctx.ref(r.get("Организация"), "Organization"), "contract_kind": kind,
			"contract_number": text(r.get("Номер"), 140), "contract_date": date(r.get("Дата")) or "2025-01-01",
			"valid_until": date(r.get("СрокДействия")), "settlement_currency": ctx.ref(r.get("ВалютаВзаиморасчетов"), "Currency") or "UAH",
			"settlement_mode": "by_documents" if by_docs else "by_contract",
			"vat_by_orders": int(enum(r.get("ВедениеВзаиморасчетов")) == "ПоЗаказам"),
			"payment_term_days": int(num(r.get("ЧислоДнейОтсрочки"))) or None,
			"credit_limit": num(r.get("ДопустимаяСуммаЗадолженности")),
			"price_type": sale_price_type(ctx, r.get("ТипЦен")) if kind == "with_customer" else None,
			"comment": text(r.get("Комментарий")),
			"deletion_mark": 0,
		}
		if not vals["organization"]:
			vals["organization"] = frappe.db.get_value("Organization", {}, "name")
		upsert(ctx, r["Ссылка"], "Counterparty Contract", vals)
	each(ctx, "Справочник.ДоговорыКонтрагентов", one, groups_first=False)


def sale_price_type(ctx, v):
	name = ctx.ref(v, "Price Type")
	return name if name and frappe.db.get_value("Price Type", name, "for_sale") else None


def counterparty_links(ctx):
	for r in ctx.pkg.all("Справочник.Контрагенты"):
		name = ctx.ref(r["Ссылка"], "Counterparty")
		if name and not r.get("ЭтоГруппа"):
			frappe.db.set_value("Counterparty", name, {
				"main_contract": ctx.ref(r.get("ОсновнойДоговорКонтрагента"), "Counterparty Contract"),
				"main_bank_account": ctx.ref(r.get("ОсновнойБанковскийСчет"), "Bank Account"),
			}, update_modified=False)
	frappe.db.commit()


def contact_persons(ctx):
	roles = {r["Ссылка"]["ref"]: r["Наименование"].lower() for r in ctx.pkg.all("Справочник.РолиКонтактныхЛиц")}

	def one(r):
		owner = ctx.ref(r.get("Владелец"), "Counterparty")
		if owner and frappe.db.get_value("Counterparty", owner, "is_group"):
			raise ValueError("власник — група контрагентів")
		role = roles.get((r.get("РольКонтактногоЛица") or {}).get("ref"), "") + " " + text(r.get("Должность")).lower()
		vals = {"contact_name": text(r["Наименование"], 140), "counterparty": ctx.ref(r.get("Владелец"), "Counterparty"),
			"position": text(r.get("Должность"), 140),
			"contact_role": "director" if "директор" in role or "керівник" in role else "chief_accountant" if "бухгалт" in role else "other",
			"deletion_mark": 0}
		name = upsert(ctx, r["Ссылка"], "Contact Person", vals)
		save_contacts(ctx, r["Ссылка"], "contact_person", name)
	each(ctx, "Справочник.КонтактныеЛицаКонтрагентов", one, groups_first=False)


def uoms(ctx):
	def one(r):
		code = safe_code(r["Код"])
		existing = frappe.db.get_value("UOM", {"code": code}, "name") if code else None
		if existing:
			ctx.map.set(r["Ссылка"], "UOM", existing)
			return
		title = text(r.get("НаименованиеПолное") or r["Наименование"], 140)
		if frappe.db.exists("UOM", title):
			ctx.map.set(r["Ссылка"], "UOM", title)
			return
		same = frappe.db.sql("select name from \"tabUOM\" where lower(uom_name)=lower(%s) or lower(symbol)=lower(%s)", (title, text(r["Наименование"])))
		if same:
			ctx.map.set(r["Ссылка"], "UOM", same[0][0])
			return
		upsert(ctx, r["Ссылка"], "UOM", {"code": code if len(code) <= 3 else None, "uom_name": title, "symbol": text(r["Наименование"], 140)}, name=title)
	each(ctx, "Справочник.КлассификаторЕдиницИзмерения", one, groups_first=False)


def item_categories(ctx):
	def one(r):
		upsert(ctx, r["Ссылка"], "Item Category", {"category_code": safe_code(r["Код"]), "category_name": text(r["Наименование"], 140)})
	each(ctx, "Справочник.НоменклатурныеГруппы", one, groups_first=False)


def customs_codes(ctx):
	def one(r):
		code = safe_code(r["Код"]) or text(r["Наименование"], 20)
		same = frappe.db.get_value("Customs Code", {"customs_code": code}, "name")
		if same and not ctx.map.get(r["Ссылка"]):
			ctx.map.set(r["Ссылка"], "Customs Code", same)
			return
		vals = {"customs_code": code, "customs_name": text(r.get("НаименованиеПолное") or r["Наименование"], 140),
			"is_group": int(bool(r.get("ЭтоГруппа")) or len(code) < 10)}
		upsert(ctx, r["Ссылка"], "Customs Code", vals)
	each(ctx, "Справочник.КлассификаторУКТВЭД", one)


def items(ctx):
	def one(r):
		vals = {"item_name": text(r["Наименование"], 140), "item_code": safe_code(r["Код"]),
			"is_group": int(bool(r.get("ЭтоГруппа"))), "parent_item": ctx.ref(r.get("Родитель"), "Item"),
			"disabled": 0, "comment": text(r.get("Комментарий"))}
		if not r.get("ЭтоГруппа"):
			vals.update({
				"full_name": text(r.get("НаименованиеПолное")), "sku": text(r.get("Артикул"), 140),
				"item_type": "service" if r.get("Услуга") else ("bundle" if r.get("Набор") else "stock"),
				"category": ctx.ref(r.get("НоменклатурнаяГруппа"), "Item Category"),
				"stock_uom": ctx.ref(r.get("БазоваяЕдиницаИзмерения"), "UOM") or "штука",
				"vat_rate": vat_rate(ctx, r.get("СтавкаНДС") if not empty(r.get("СтавкаНДС")) else "НДС20"),
				"weight": num(r.get("ВесовойКоэффициентВхождения")) or None,
				"description": text(r.get("ДополнительноеОписаниеНоменклатуры")),
				"replenishment_method": "purchase", "write_off_method": "fifo",
			})
		upsert(ctx, r["Ссылка"], "Item", vals)
	each(ctx, "Справочник.Номенклатура", one)


def item_uoms(ctx):
	def one(r):
		item = ctx.ref(r.get("Владелец"), "Item")
		if not item:
			# одиниця номенклатурної групи 1С: у BeeOne одиниці бувають лише в номенклатури
			raise NotLoaded("власник — не номенклатура (номенклатурна група) або номенклатуру не завантажено")
		uom = ctx.ref(r.get("ЕдиницаПоКлассификатору"), "UOM") or frappe.db.get_value("Item", item, "stock_uom")
		if uom == frappe.db.get_value("Item", item, "stock_uom") and abs(num(r.get("Коэффициент")) - 1) < 1e-9:
			ctx.map.set(r["Ссылка"], "UOM", uom)  # базова одиниця: у BeeOne це сама UOM, а не Item UOM
			return
		vals = {"uom_code": safe_code(r["Код"]), "item": item, "uom": uom, "conversion_factor": num(r.get("Коэффициент")) or 1,
			"uom_name": text(r["Наименование"], 140), "weight": num(r.get("Вес")) or None, "volume": num(r.get("Объем")) or None,
			"disabled": 0}
		upsert(ctx, r["Ссылка"], "Item UOM", vals)
	each(ctx, "Справочник.ЕдиницыИзмерения", one, groups_first=False)


def item_packing(ctx, unit_ref, item):
	"""Упаковка (Item UOM) номенклатури для одиниці 1С (ЕдиницыИзмерения); None, коли одиниця — базова одиниця
	номенклатури (у BeeOne це сама UOM), порожня або чужа (належить іншій номенклатурі)."""
	if empty(unit_ref):
		return None
	hit = ctx.map.target(unit_ref)
	if not hit or hit[0] != "Item UOM":
		return None
	if frappe.db.get_value("Item UOM", hit[1], "item") != item:
		return None
	return hit[1]


def item_units(ctx):
	"""УТП: ЕдиницаХраненияОстатков → `document_uom`, ЕдиницаДляОтчетов → `report_uom`, ЕдиницаИзмеренияМест →
	`places_uom` (T-3061, T-3062). Йде після `item_uoms`; одиниця, що збігається з базовою, лишає поле порожнім."""
	def one(r):
		if r.get("ЭтоГруппа"):
			return
		item = ctx.ref(r["Ссылка"], "Item")
		if not item:
			return
		frappe.db.set_value("Item", item, {
			"document_uom": item_packing(ctx, r.get("ЕдиницаХраненияОстатков"), item),
			"report_uom": item_packing(ctx, r.get("ЕдиницаДляОтчетов"), item),
			"places_uom": item_packing(ctx, r.get("ЕдиницаИзмеренияМест"), item),
		}, update_modified=False)
	each(ctx, "Справочник.Номенклатура", one, groups_first=False)


def cash_flow_items(ctx):
	def one(r):
		vals = {"code": short_code(ctx, r, "Cash Flow Item", ""), "title": unique_title(ctx, r, "Cash Flow Item", "parent_item"), "is_group": int(bool(r.get("ЭтоГруппа"))),
			"parent_item": ctx.ref(r.get("Родитель"), "Cash Flow Item"), "deletion_mark": 0}
		upsert(ctx, r["Ссылка"], "Cash Flow Item", vals, name=vals["code"])
	each(ctx, "Справочник.СтатьиДвиженияДенежныхСредств", one)


def income_expense_items(ctx):
	def loader(kind, prefix):
		def one(r):
			vals = {"code": short_code(ctx, r, "Income Expense Item", ""), "title": text(r["Наименование"], 140), "is_group": int(bool(r.get("ЭтоГруппа"))),
				"parent_item": ctx.ref(r.get("Родитель"), "Income Expense Item"), "item_kind": kind,
				"management_account": "60" if kind == "income" else "70",
				"deletion_mark": 0}
			if kind == "expense" and not r.get("ЭтоГруппа"):
				vals["expense_class"] = "other"
			upsert(ctx, r["Ссылка"], "Income Expense Item", vals, name=vals["code"])
		return one
	each(ctx, "Справочник.СтатьиЗатрат", loader("expense", "В"))
	each(ctx, "Справочник.СтатьиДоходов", loader("income", "Д"))


def counterparty_item_prices(ctx):
	frappe.db.delete("Counterparty Item Price", {"registrar": ["like", "utp:%"]})
	n = 0
	for r in ctx.pkg.records("РегистрСведений.ЦеныНоменклатурыКонтрагентов"):
		item = ctx.ref(r.get("Номенклатура"), "Item")
		cpt = ctx.ref(r.get("ТипЦен"), "Counterparty Price Type")
		if not item or not cpt:
			continue
		uom = ctx.get(r.get("ЕдиницаИзмерения"))
		frappe.get_doc({"doctype": "Counterparty Item Price", "period": date(r["Период"]), "counterparty_price_type": cpt,
			"counterparty": frappe.db.get_value("Counterparty Price Type", cpt, "counterparty"), "item": item,
			"price": num(r.get("Цена")), "uom": ctx.ref((uom or {}).get("ЕдиницаПоКлассификатору"), "UOM"),
			"conversion_factor": num((uom or {}).get("Коэффициент")) or 1,
			"registrar": "utp:" + (r.get("Регистратор") or {}).get("ref", "")[:30]}).insert(ignore_permissions=True)
		n += 1
	ctx.count("РегистрСведений.ЦеныНоменклатурыКонтрагентов", n)
	frappe.db.commit()


def drivers(ctx):
	def one(r):
		upsert(ctx, r["Ссылка"], "Driver", {"title": text(r["Наименование"], 100) or safe_code(r["Код"]),
			"license_number": text(r.get("НомерПосвідчення"), 20), "deletion_mark": 0})
	each(ctx, "Справочник.Водії", one, groups_first=False)


def vehicles(ctx):
	def one(r):
		upsert(ctx, r["Ссылка"], "Vehicle", {
			"title": text(r["Наименование"], 100) or safe_code(r["Код"]),
			"vehicle_number": text(r.get("АвтомобильНомер"), 20), "vehicle_model": text(r.get("Автомобиль"), 100),
			"vehicle_vin": text(r.get("АвтомобильVinКод"), 30), "vehicle_length": num(r.get("АвтомобильДлина")),
			"vehicle_width": num(r.get("АвтомобильШирина")), "vehicle_height": num(r.get("АвтомобильВысота")),
			"vehicle_weight": num(r.get("АвтомобильВес")), "trailer_number": text(r.get("ПрицепНомер"), 20),
			"trailer_model": text(r.get("Прицеп"), 100), "trailer_vin": text(r.get("ПрицепVinКод"), 30),
			"trailer_length": num(r.get("ПрицепДлина")), "trailer_width": num(r.get("ПрицепШирина")),
			"trailer_height": num(r.get("ПрицепВысота")), "trailer_weight": num(r.get("ПрицепВес")),
			"driver": ctx.ref(r.get("Водитель"), "Driver"), "carrier": ctx.ref(r.get("Перевозчик"), "Counterparty"),
			"parking_place": text(r.get("МестоХраненияАвтомобиля"), 140), "deletion_mark": 0})
	each(ctx, "Справочник.Автомобілі", one, groups_first=False)


def deletion_marks(ctx):
	"""Позначки вилучення 1С ставляться в кінці: до того на позначені елементи посилаються документи."""
	fields = {"Counterparty": "deletion_mark", "Counterparty Contract": "deletion_mark", "Bank Account": "deletion_mark",
		"Cash Box": "deletion_mark", "Business Unit": "deletion_mark", "Item": "disabled", "Item UOM": "disabled",
		"Cash Flow Item": "deletion_mark", "Income Expense Item": "deletion_mark", "Contact Person": "deletion_mark",
		"Price Type": "disabled", "Counterparty Price Type": "disabled", "Bank": "deletion_mark",
		"Vehicle": "deletion_mark", "Driver": "deletion_mark"}
	n = 0
	for full_name in ctx.pkg.__dict__.get("_marked_sources", CATALOGS_WITH_MARKS):
		for r in ctx.pkg.all(full_name):
			if not r.get("ПометкаУдаления"):
				continue
			hit = ctx.map.target(r["Ссылка"])
			if hit and hit[0] in fields:
				frappe.db.set_value(hit[0], hit[1], fields[hit[0]], 1, update_modified=False)
				n += 1
	ctx.count("deletion_marks", n)
	from beeone_app.company import settings

	settings._save_values({"cash_settlement_limit": 50000})
	frappe.db.commit()


CATALOGS_WITH_MARKS = ["Справочник.Контрагенты", "Справочник.ДоговорыКонтрагентов", "Справочник.БанковскиеСчета",
	"Справочник.Кассы", "Справочник.Склады", "Справочник.Номенклатура", "Справочник.ЕдиницыИзмерения",
	"Справочник.СтатьиДвиженияДенежныхСредств", "Справочник.СтатьиЗатрат", "Справочник.СтатьиДоходов",
	"Справочник.КонтактныеЛицаКонтрагентов", "Справочник.ТипыЦенНоменклатуры", "Справочник.ТипыЦенНоменклатурыКонтрагентов",
	"Справочник.Банки", "Справочник.Автомобілі", "Справочник.Водії"]


LOADERS = [
	currencies, banks, organizations, accounting_policies, business_units, counterparties, bank_accounts, cash_boxes, organization_links,
	price_types, counterparty_price_types, contracts, counterparty_links, contact_persons,
	uoms, item_categories, customs_codes, items, item_uoms, item_units, cash_flow_items, income_expense_items,
	counterparty_item_prices, drivers, vehicles,
]
