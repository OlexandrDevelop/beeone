"""Кадри й майно: фізичні особи, посади, працівники, основні засоби (довідники).

Кадрові й зарплатні документи та документи ОЗ поки не переносяться: зарплата УТП рахувалась за правилами 2025 року
у регістрах розрахунку, HiveFirm рахує інакше — нарахування буде перенесено окремим кроком сумами 1С.
"""

import frappe

from hivefirm.migration.utp.base import date, empty, enum, num, safe_code, text, upsert
from hivefirm.migration.utp.catalogs import each, short_code


def _gender(person, fio):
	g = enum(person.get("Пол"))
	if g == "Мужской":
		return "male"
	if g == "Женский":
		return "female"
	middle = (fio.get("middle") or "").lower()
	return "female" if middle.endswith(("вна", "ична")) else "male"


def individuals(ctx):
	fio = {}
	for r in ctx.pkg.records("РегистрСведений.ФИОФизЛиц"):
		fio[r["ФизЛицо"]["ref"]] = {"last": text(r.get("Фамилия")), "first": text(r.get("Имя")), "middle": text(r.get("Отчество"))}

	def one(r):
		f = fio.get(r["Ссылка"]["ref"])
		if not f:
			parts = text(r["Наименование"]).split()
			f = {"last": parts[0] if parts else "—", "first": parts[1] if len(parts) > 1 else "—",
				"middle": " ".join(parts[2:])}
		tax_id = safe_code(r.get("КодПоДРФО")) or None
		same = frappe.db.get_value("Individual", {"tax_id": tax_id}, "name") if tax_id else None
		if same and not ctx.map.get(r["Ссылка"]):
			ctx.map.set(r["Ссылка"], "Individual", same)  # дубль фізособи в 1С (той самий РНОКПП)
			return
		birth = date(r.get("ДатаРождения"))
		notes = []
		if not birth or birth > "2012-01-01":
			notes.append(f"Дата народження в 1С: {birth or 'не заповнена'}")
			birth = "1900-01-01"
		if not tax_id:
			notes.append("РНОКПП у 1С не заповнено")
		vals = {"last_name": f["last"] or "—", "first_name": f["first"] or "—", "middle_name": f["middle"] or None,
			"full_name": text(r["Наименование"], 140), "birth_date": birth, "gender": _gender(r, f),
			"tax_id": tax_id, "tax_id_refusal": int(not tax_id), "deletion_mark": 0, "comment": "; ".join(notes) or None}
		upsert(ctx, r["Ссылка"], "Individual", vals)
	each(ctx, "Справочник.ФизическиеЛица", one, groups_first=False)


def positions(ctx):
	def one(r):
		upsert(ctx, r["Ссылка"], "Position", {"code": short_code(ctx, r, "Position", ""), "title": text(r["Наименование"], 140),
			"kp_code": text(r.get("КодКП"), 20) or None, "deletion_mark": 0}, name=None)
	each(ctx, "Справочник.Должности", one, groups_first=False)


def employees(ctx):
	history = {}
	for r in ctx.pkg.records("РегистрСведений.РаботникиОрганизаций"):
		history.setdefault(r["Сотрудник"]["ref"], []).append(r)

	def one(r):
		rows = sorted(history.get(r["Ссылка"]["ref"], []), key=lambda x: x["Период"])
		hired = next((x for x in rows if enum(x.get("ПричинаИзмененияСостояния")) == "ПриемНаРаботу"), None)
		fired = next((x for x in reversed(rows) if enum(x.get("ПричинаИзмененияСостояния")) == "Увольнение"), None)
		last = next((x for x in reversed(rows) if not empty(x.get("Должность"))), {})
		vals = {"employee_number": safe_code(r["Код"])[-9:], "title": text(r["Наименование"], 140),
			"individual": ctx.ref(r.get("Физлицо"), "Individual"), "organization": ctx.ref(r.get("Организация"), "Organization"),
			"employment_type": "part_time" if enum(r.get("ВидЗанятости")) == "Совместительство" else
				("civil_contract" if enum(r.get("ВидДоговора")) != "ТрудовойДоговор" else "main"),
			"department": ctx.ref(last.get("ПодразделениеОрганизации"), "Business Unit"),
			"position": ctx.ref(last.get("Должность"), "Position"),
			"hire_date": date((hired or {}).get("Период")), "dismissal_date": date((fired or {}).get("Период")),
			"state": "dismissed" if fired else ("working" if hired else "not_hired"), "payout_method": "cash", "deletion_mark": 0}
		upsert(ctx, r["Ссылка"], "Employee", vals)
	each(ctx, "Справочник.СотрудникиОрганизаций", one, groups_first=False)


def fixed_assets(ctx):
	initial = {r["ОсновноеСредство"]["ref"]: r for r in ctx.pkg.records("РегистрСведений.ПервоначальныеСведенияОС")}
	params = {r["ОсновноеСредство"]["ref"]: r for r in ctx.pkg.records("РегистрСведений.ПараметрыАмортизацииОС")}

	def one(r):
		if r.get("Предопределенный"):
			return
		i, p = initial.get(r["Ссылка"]["ref"], {}), params.get(r["Ссылка"]["ref"], {})
		title = text(r["Наименование"], 120)
		if frappe.db.exists("Fixed Asset", {"title": title, "name": ["!=", ctx.map.get(r["Ссылка"]) or ""]}):
			title = f"{title} ({safe_code(r['Код'])})"  # однакові назви кількох одиниць ОЗ у 1С
		vals = {"code": short_code(ctx, r, "Fixed Asset", "ОЗ"), "title": title,
			"is_group": int(bool(r.get("ЭтоГруппа"))), "parent_asset": ctx.ref(r.get("Родитель"), "Fixed Asset"),
			"full_name": text(r.get("НаименованиеПолное"), 140), "inventory_number": text(r.get("ИнвентарныйНомер"), 140) or None,
			"serial_number": text(r.get("ЗаводскойНомер"), 140) or None, "manufacturer": text(r.get("Изготовитель"), 140) or None,
			"deletion_mark": 0}
		if not r.get("ЭтоГруппа"):
			vals.update({"asset_group": "machinery", "depreciation_method": "straight_line",
				"useful_life_months": int(num(p.get("СрокПолезногоИспользования")) or num(p.get("СрокИспользованияДляВычисленияАмортизации"))) or 60,
				"asset_state": "in_use" if i else "not_accepted",
				"comment": f"Первісна вартість у 1С: {num(i.get('ПервоначальнаяСтоимость')):.2f} грн, введено {date(i.get('Период'))}" if i else None})
		upsert(ctx, r["Ссылка"], "Fixed Asset", vals, name=vals["code"])
	each(ctx, "Справочник.ОсновныеСредства", one)


LOADERS = [individuals, positions, employees, fixed_assets]
