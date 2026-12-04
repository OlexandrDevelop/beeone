"""Документи УТП без управлінського обліку: рухи лише в регістрах ПДВ і бухобліку.

В УТП документ з «Отражать в управленческом учете» = Ложь (так ведуться документи серії БМ, бухгалтерські копії
управлінських УО) і платіжне доручення без позначки «Оплачено» не пишуть ТоварыНаСкладах, ВзаиморасчетыСКонтрагентами,
ДенежныеСредства, Продажи, ЗаказыПокупателей тощо — лише регістри ПДВ (ОжидаемыйИПодтвержденныйНДС…, ПродажиНалоговыйУчет) і бухгалтерські проводки; книгу доходів і витрат і розрахунки з бюджетом вони не пишуть. У HiveFirm один
набір регістрів; документ із позначкою «Відображати в управлінському обліку» (`reflect_in_management`) = 0 пише лише
проводки й регістри ПДВ (docs/бухоблік/проводки-документів.md, А1б). Тому такий документ переноситься проведеним з
`reflect_in_management` = 0, що ставиться ще до проведення (`flag`); його проводки 1С, ПДВ, податкові накладні й
повернення на його підставі лишаються, і перепроведення управлінських рухів не повертає.

Замовлення покупця (`Документ.ЗаказПокупателя` → Customer Order) позначок обліку не має: замовлення пише лише управлінські
рухи. Позначку 1С `ОтражатьВУправленческомУчете` замовлення 1С ігнорує і сама (рухи ЗаказыПокупателей і
РасчетыСКонтрагентами є і в замовлень серії БМ), тож завантажувач теж її ігнорує: замовлення переноситься й проводиться з
усіма рухами (`IGNORED`, А1б п. 5).
"""

import frappe

BANK_TYPES = ("Документ.ПлатежноеПоручениеВходящее", "Документ.ПлатежноеПоручениеИсходящее")
# документи 1С, позначку управлінського обліку яких 1С не враховує: завжди з управлінськими рухами
IGNORED = ("Документ.ЗаказПокупателя",)


def flag(r):
	"""«Відображати в управлінському обліку» документа HiveFirm за документом 1С: ОтражатьВУправленческомУчете, а для
	платіжного доручення ще й «Оплачено». Замовлення покупця (`IGNORED`) — завжди 1."""
	if r.get("_type") in IGNORED:
		return 1
	if r.get("ОтражатьВУправленческомУчете") is False:
		return 0
	if r.get("_type") in BANK_TYPES and r.get("Оплачено") is False:
		return 0
	return 1


def off(r):
	"""Документ 1С проведено без управлінського обліку."""
	return bool(r.get("Проведен")) and not flag(r)


def keep(register):
	"""Регістри, які документ без управлінського обліку пише і в УТП: ПДВ і бухгалтерські проводки."""
	from beeone_app.core.document import kept_without_management

	return kept_without_management(register)


def has_flag(doctype):
	"""DocType зберігає «Відображати в управлінському обліку»."""
	from beeone_app.core.document import MANAGEMENT_FLAG

	return frappe.get_meta(doctype).has_field(MANAGEMENT_FLAG)


def count(register, doc):
	"""Рядки руху документа в регістрі; поля реєстратора й таблиця — з метаданих регістру (у «Книзі податкового обліку»
	й «Розрахунках з бюджетом» реєстратор — source_document / source_document_type)."""
	from frappe.beeone.registers import meta as reg_meta

	reg = reg_meta.get_register(register)
	if not reg or not reg.registrar_field:
		return 0
	filters = {reg.registrar_field: doc.name}
	if reg.registrar_type_field:
		filters[reg.registrar_type_field] = doc.doctype
	return frappe.db.count(reg.register_doctype or register, filters)


def strip(doc):
	"""Знімає рухи управлінських регістрів проведеного документа; повертає кількість знятих рядків. Потрібне документу з
	позначкою, перепроведеному з управлінськими рухами до її появи (`fix_management`)."""
	from frappe.beeone.registers import meta as reg_meta
	from frappe.beeone.registers import posting
	from frappe.beeone.registers.record_set import RecordSet, register_write

	if doc.docstatus != 1:
		return 0
	moment = posting.document_moment(doc)
	n = 0
	with register_write():
		for register in reg_meta.movement_registers(doc.doctype):
			if keep(register):
				continue
			rows = count(register, doc)
			if rows:
				RecordSet(register, doc.doctype, doc.name, moment).replace([])
				n += rows
	return n


def off_documents(ctx):
	"""{(doctype, name)} документів HiveFirm, перенесених з документів 1С без управлінського обліку."""
	from beeone_app.migration.utp.documents import MAPPERS

	refs = set()
	for onec_type in MAPPERS:
		for r in ctx.pkg.records(onec_type):
			if off(r):
				refs.add((onec_type, r["Ссылка"]["ref"]))
	# один документ 1С може дати кілька документів HiveFirm: ключ відповідності — guid із суфіксом «:n»
	return {target for (t, ref), target in ctx.map.data.items() if (t, ref.split(":", 1)[0]) in refs}
