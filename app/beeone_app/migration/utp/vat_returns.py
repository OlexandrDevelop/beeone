"""Одноразово: подані з 1С декларації з ПДВ → регламентовані звіти HiveFirm «Прийнято» (рішення користувача 2026-11-24).

bench --site <site> execute beeone_app.migration.utp.vat_returns.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"

Дані звіту 1С (`РегламентированныйОтчет`, ДекларацияНДС) — сховище значень (base64, текстова структура 1С); з аркуша
декларації беруться клітинки `R<рядок>G<графа>`: R11GA/GB — база й ПДВ за ставкою 20 %, R90GB — усього зобов'язань,
R101GA/GB — податковий кредит, R160GB — від'ємне значення попереднього періоду, R170GB — кредит з ним, R180GB — до сплати,
R190GB — від'ємне значення, R210GB — переноситься на наступний період. Звіт HiveFirm не проводиться (розрахунки з бюджетом
з 1С не переносяться), стан «Прийнято»: з нього наступна декларація бере перенесене від'ємне значення, робоче місце
показує період поданим. Повторний запуск нічого не дублює (utp_map).
"""

import base64
import re

import frappe

from beeone_app.migration.utp.base import Context

SOURCE = "РегламентированныйОтчетДекларацияНДС"
TYPE = "Документ.РегламентированныйОтчет"
CELLS = {
    "1": "R11GA", "6.1": "R11GB", "10.1": "R90GB", "13": "R101GB", "16": "R101GB", "19": "R160GB", "16.1": "R170GB",
    "17": "R180GB", "18": "R190GB", "20": "R180GB", "22": "R210GB",
}


def cells(storage):
    raw = base64.b64decode(storage)
    text = raw[raw.find(b"\xef\xbb\xbf") + 3:].decode("utf-8", "replace")
    start, end = text.find('"ПолеТабличногоДокументаДекларацияПоНДС"'), text.find('"ПолеТабличногоДокументаПриложение1"')
    sheet = text[start:end if end > start else None]
    return {k: float(v) for k, v in re.findall(r'\{"S","(R\d+G[A-Z0-9]+)"\},\s*\{"N",([-\d.]+)\}', sheet)}


def run(path="/home/frappe/utp-dump", dry=True):
    from beeone_app.tax_reporting.report.vat_return import vat_return

    ctx = Context(path)
    made, skipped = [], 0
    for r in ctx.pkg.records(TYPE):
        if r.get("ИсточникОтчета") != SOURCE or r.get("ПометкаУдаления"):
            continue
        src = {"type": TYPE, "ref": r["Ссылка"]["ref"]}
        if ctx.map.get(src, "Regulated Report"):
            skipped += 1
            continue
        org = ctx.ref(r.get("Организация"), "Organization")
        start = r["ДатаНачала"][:10]
        values = cells((r.get("ДанныеОтчета") or {}).get("storage") or "")
        rows = []
        for section, codes in vat_return.SECTION_LINES:
            for code in codes:
                rows.append({"section": section, "row_code": code, "row_title": frappe._(vat_return.LINE_TITLES[code]),
                             "value": values.get(CELLS.get(code, ""), 0.0), "source": "Декларація, подана з 1С"})
        doc = frappe.get_doc({
            "doctype": "Regulated Report", "organization": org, "report_kind": "vat_return", "periodicity": "month",
            "period_from": start, "report_type": "original", "posting_date": r["Дата"][:10], "status": "accepted",
            "amount_to_pay": values.get("R180GB", 0.0), "amount_refund": 0,
            "comment": f"Декларацію подано з 1С (перенесено {frappe.utils.nowdate()}): рядки аркуша декларації 1С",
            "rows": rows,
        })
        made.append((start, values.get("R90GB"), values.get("R170GB"), values.get("R180GB"), values.get("R210GB")))
        if not dry:
            doc.flags.ignore_permissions = True
            doc.insert()
            ctx.map.set(src, "Regulated Report", doc.name)
    if not dry:
        frappe.db.commit()
    print({"made" if not dry else "to_make": len(made), "skipped": skipped, "periods": made[-4:]}, flush=True)
    return made
