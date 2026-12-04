# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The form of a Regulated Report on the screen (tab «Декларація» of the document): the head of the payer and the
period, the sections with their lines, the appendices as tables with totals and the checks — one look for every kind,
in the colours of the theme (light and dark)."""

import json

import frappe
from frappe import _
from frappe.utils import escape_html, flt, formatdate

SECTION_TITLES = {
    "I": "Розділ I. Податкові зобов'язання",
    "II": "Розділ II. Податковий кредит",
    "III": "Розділ III. Розрахунки з бюджетом",
    "declaration": "Показники",
    "adjustments": "Коригування фінансового результату",
    # tax_reporting/forms (2026-11-24)
    "Ф1": "Ф1. Баланс (Звіт про фінансовий стан), тис. грн: на початок і на кінець періоду",
    "Ф2": "Ф2. Звіт про фінансові результати (Звіт про сукупний дохід), тис. грн",
    "Ф3-I": "I. Рух коштів у результаті операційної діяльності", "Ф3-II": "II. Рух коштів у результаті інвестиційної діяльності",
    "Ф3-III": "III. Рух коштів у результаті фінансової діяльності", "Ф3-Р": "Разом",
    "Ф4": "Власний капітал — разом за всіма видами (розподіл за видами — у таблиці нижче)",
    "Ф5-I": "I. Нематеріальні активи", "Ф5-II": "II. Основні засоби", "Ф5-VIII": "VIII. Запаси",
    "Ф5-IX": "IX. Дебіторська заборгованість",
    # forms/fin_consolidated, forms/fin_segments (T-2577)
    "Ф1-к": "Ф1-к. Консолідований баланс, тис. грн: на початок і на кінець періоду",
    "Ф2-к": "Ф2-к. Консолідований звіт про фінансові результати, тис. грн",
    "Ф3-к": "Ф3-к. Консолідований звіт про рух грошових коштів, тис. грн",
    "Ф4-к": "Ф4-к. Консолідований звіт про власний капітал — разом, тис. грн",
    "Ф6": "Ф6. Інформація за сегментами (напрями діяльності), тис. грн",
}
STATUS = {
    "draft": ("Чернетка", "muted"), "filled": ("Заповнено", "warn"), "checked": ("Перевірено", "ok"),
    "signed": ("Підписано", "ok"), "sent": ("Надіслано", "info"), "accepted": ("Прийнято", "ok"),
    "rejected": ("Відхилено", "err"), "outdated": ("Застарілий", "warn"),
}
TYPES = {"original": "Звітна", "new_original": "Звітна нова", "correcting": "Уточнююча"}
CHECK_CLASS = {"Пройдено": "ok", "Попередження": "warn", "Помилка": "err"}
# appendix data keys -> column titles (D1/D5 of the VAT return; the other tables keep the generator's field names)
DATA_LABELS = {
    "section": "Розділ", "counterparty": "Контрагент", "tin": "ІПН", "non_payer": "Неплатник",
    "invoice_number": "Номер ПН", "invoice_date": "Дата ПН", "base": "База, грн", "vat": "ПДВ, грн",
    "adjustment": "Коригування", "full_name": "ПІБ", "row_no": "№", "accrued": "Нараховано", "paid": "Виплачено",
    "pit_accrued": "ПДФО нарах.", "pit_withheld": "ПДФО утрим.", "military_levy_accrued": "ВЗ нарах.",
    "military_levy_withheld": "ВЗ утрим.", "income_code": "Ознака доходу", "entry_date": "Дата", "amount": "Сума",
    "vat_amount": "ПДВ", "description": "Зміст", "source_document": "Документ", "line_no": "№",
    # Ф4, the hire notice, 1-ціни (пром) (tax_reporting/forms)
    "row": "Рядок", "title": "Показник", "registered": "Зареєстрований", "revaluation": "Дооцінки",
    "additional": "Додатковий", "reserve": "Резервний", "retained": "Нерозподілений прибуток", "unpaid": "Неоплачений",
    "withdrawn": "Вилучений", "total": "Разом", "order_date": "Дата наказу", "work_start": "Початок роботи",
    "employment": "Вид зайнятості", "position": "Посада", "product": "Продукція", "uom": "Од.",
    "price": "Ціна, грн", "price_previous": "Ціна попер. місяця", "index": "Індекс, %",
}
SECTION_VALUES = {"supply": "Постачання", "purchase": "Придбання"}
# the order of the columns of an appendix (the keys not named here follow in the order of the generator)
KEY_ORDER = ("row_no", "row", "title", "section", "counterparty", "full_name", "tin", "invoice_number", "invoice_date", "entry_date",
             "description", "income_code", "base", "vat", "amount", "vat_amount", "accrued", "paid")
APPENDIX_TITLES = {
    "D1": "Додаток Д1. Розшифровка податкових зобов'язань і податкового кредиту в розрізі контрагентів",
    "D5": "Додаток Д5. Розшифровка коригувань",
    "КД": "Книга обліку доходів", "КДВ": "Книга обліку доходів і витрат", "РРО": "Звіт РРО за Z-звітами",
    "ЄСВ": "Відомості про нарахування ЄСВ", "4ДФ": "Додаток 4ДФ. ПДФО і військовий збір за фізичними особами",
    "Ф4": "Звіт про власний капітал (тис. грн)", "ПП": "Працівники, прийняті на роботу",
    "ЦП": "Ціни на власну продукцію",
}
HIDDEN_KEYS = {"non_payer", "adjustment", "indent"}

CSS = """
.rr-view{--rr-line:var(--bo-border,var(--border-color));--rr-sub:var(--bo-text-2,var(--text-muted));
 color:var(--bo-text,var(--text-color));font-size:13px}
.rr-view h2{font-size:18px;font-weight:600;margin:4px 0 2px}
.rr-view .rr-sub{color:var(--rr-sub);margin-bottom:14px}
.rr-view .rr-head{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px 24px;padding:12px 14px;
 border:1px solid var(--rr-line);border-radius:10px;background:var(--bo-surface,var(--card-bg));margin-bottom:16px}
.rr-view .rr-head div span{display:block;color:var(--rr-sub);font-size:11px;text-transform:uppercase;letter-spacing:.03em}
.rr-view .rr-kpis{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px}
.rr-view .rr-kpi{flex:1 1 180px;padding:10px 14px;border:1px solid var(--rr-line);border-radius:10px}
.rr-view .rr-kpi span{display:block;color:var(--rr-sub);font-size:11px}
.rr-view .rr-kpi b{font-size:18px;font-variant-numeric:tabular-nums}
.rr-view h4{font-size:14px;font-weight:600;margin:18px 0 6px}
.rr-view table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
.rr-view th{text-align:left;font-weight:500;color:var(--rr-sub);border-bottom:1px solid var(--rr-line);padding:5px 8px;
 white-space:nowrap}
.rr-view td{border-bottom:1px solid var(--bo-row-line,var(--rr-line));padding:5px 8px;vertical-align:top}
.rr-view td.num,.rr-view th.num{text-align:right;white-space:nowrap}
.rr-view td.code{width:64px;color:var(--rr-sub)}
.rr-view tr.manual td{background:color-mix(in srgb,#f59e0b 12%,transparent)}
.rr-view tr.total td{font-weight:600;border-top:1px solid var(--rr-line)}
.rr-view .neg{color:#dc2626}
.rr-view .chip{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:500}
.rr-view .chip.ok{background:color-mix(in srgb,#16a34a 15%,transparent);color:#15803d}
.rr-view .chip.warn{background:color-mix(in srgb,#f59e0b 18%,transparent);color:#b45309}
.rr-view .chip.err{background:color-mix(in srgb,#dc2626 15%,transparent);color:#dc2626}
.rr-view .chip.info{background:color-mix(in srgb,#2563eb 15%,transparent);color:#2563eb}
.rr-view .chip.muted{background:color-mix(in srgb,#64748b 15%,transparent);color:var(--rr-sub)}
.rr-view .rr-empty{padding:28px;text-align:center;color:var(--rr-sub);border:1px dashed var(--rr-line);border-radius:10px}
.rr-view .rr-scroll{max-height:420px;overflow:auto}
.bo-win[data-bw~="lt720"] .rr-view table{display:block;overflow-x:auto;white-space:nowrap}
.bo-win[data-bw~="lt720"] .rr-view .rr-head{grid-template-columns:1fr 1fr}
.bo-win[data-bw~="lt720"] .rr-view .rr-kpi b{font-size:16px}
"""


def _money(value):
    value = flt(value, 2)
    text = f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")
    return f'<span class="neg">−{text}</span>' if value < 0 else text


def _cell(value, key=None):
    if isinstance(value, bool) or key in ("non_payer", "adjustment"):
        return "так" if value else ""
    if isinstance(value, (int, float)) and key not in ("row_no", "line_no", "tin"):
        return _money(value)
    if key == "section":
        return escape_html(SECTION_VALUES.get(value, str(value)))
    if isinstance(value, str) and len(value) == 10 and value[4:5] == "-" and value[7:8] == "-":
        return f'<span style="white-space:nowrap">{value[8:10]}.{value[5:7]}.{value[:4]}</span>'
    return escape_html(str(value))


def _title(doctype, name, cache):
    if not name:
        return ""
    if (doctype, name) not in cache:
        from frappe.desk.search import get_link_title

        cache[(doctype, name)] = get_link_title(doctype, name) or name
    return cache[(doctype, name)]


def _head(doc, kind):
    org = frappe.db.get_value("Organization", doc.organization, ["title", "edrpou", "rnokpp", "vat_number"],
                              as_dict=True) or {}
    status, tone = STATUS.get(doc.status or "draft", (doc.status, "muted"))
    period = ""
    if doc.period_from and doc.period_to:
        period = f"{formatdate(doc.period_from, 'dd.MM.yyyy')} — {formatdate(doc.period_to, 'dd.MM.yyyy')}"
    cells = [
        ("Платник", org.get("title") or doc.organization),
        ("Код ЄДРПОУ / РНОКПП", org.get("edrpou") or org.get("rnokpp") or "—"),
        ("ІПН", org.get("vat_number") or "—"),
        ("Звітний період", period or "—"),
        ("Тип", TYPES.get(doc.report_type, doc.report_type or "—")),
        ("Код органу ДПС", doc.tax_office_code or "—"),
        ("Граничний строк подання", formatdate(doc.filing_deadline, "dd.MM.yyyy") if doc.filing_deadline else "—"),
        ("Граничний строк сплати", formatdate(doc.payment_deadline, "dd.MM.yyyy") if doc.payment_deadline else "—"),
    ]
    out = [f"<h2>{escape_html(kind.title or kind.name)}</h2>",
           f'<div class="rr-sub"><span class="chip {tone}">{escape_html(status)}</span>'
           + (f" · форма {escape_html(kind.form_code or '')}{escape_html(kind.form_sub or '')}, версія {escape_html(doc.form_version or '')}"
              if kind.get("form_code") else "") + "</div>",
           '<div class="rr-head">' + "".join(f"<div><span>{escape_html(k)}</span>{escape_html(str(v))}</div>" for k, v in cells)
           + "</div>"]
    errors = sum(1 for c in doc.checks if c.result == "Помилка")
    warnings = sum(1 for c in doc.checks if c.result == "Попередження")
    out.append('<div class="rr-kpis">'
               f'<div class="rr-kpi"><span>До сплати</span><b>{_money(doc.amount_to_pay)}</b></div>'
               f'<div class="rr-kpi"><span>До повернення / зменшення</span><b>{_money(doc.amount_refund)}</b></div>'
               f'<div class="rr-kpi"><span>Перевірки</span><b>'
               + (f'<span class="chip err">помилок {errors}</span> ' if errors else "")
               + (f'<span class="chip warn">попереджень {warnings}</span>' if warnings else "")
               + ('<span class="chip ok">усе гаразд</span>' if doc.checks and not errors and not warnings else "")
               + ("—" if not doc.checks else "") + "</b></div></div>")
    return "".join(out)


def _opening(row):
    formula = row.formula or ""
    return flt(formula.split("=", 1)[1]) if formula.startswith("opening=") else None


def _sections(doc):
    out, current = [], None
    # the start and the end of the period: per section (Ф1 has them, Ф2 of the same report does not)
    two_in = {r.section or "" for r in doc.rows if _opening(r) is not None}
    for row in doc.rows:
        section = row.section or ""
        two = section in two_in
        if section != current:
            if current is not None:
                out.append("</tbody></table>")
            current = section
            title = SECTION_TITLES.get(section, section)
            if title:
                out.append(f"<h4>{escape_html(title)}</h4>")
            # the financial statements are in thousands; the staff and statistical forms have their own units in the titles
            unit = ("Сума, тис. грн" if section.startswith("Ф") else
                    "Значення" if (doc.report_kind or "").startswith(("stat_", "hire_")) else "Сума, грн")
            amount_head = ('<th class="num">На початок</th><th class="num">На кінець</th>' if two
                           else f'<th class="num">{unit}</th>')
            out.append(f'<table><thead><tr><th>Рядок</th><th>Показник</th>{amount_head}</tr></thead><tbody>')
        value = escape_html(row.text_value) if row.text_value else _money(row.value)
        if not row.text_value and unit == "Значення" and flt(row.value) == int(flt(row.value)):
            value = f"{int(flt(row.value)):,}".replace(",", " ")  # persons, places
        mark = ' <span class="chip warn">змінено вручну</span>' if row.is_manual else ""
        out.append(f'<tr class="{"manual" if row.is_manual else ""}"><td class="code">{escape_html(row.row_code)}</td>'
                   f"<td>{escape_html(_(row.row_title or ''))}{mark}</td>"
                   + (f'<td class="num">{_money(_opening(row) or 0)}</td>' if two else "")
                   + f'<td class="num">{value}</td></tr>')
    if current is not None:
        out.append("</tbody></table>")
    return "".join(out)


def _appendices(doc):
    cache, out = {}, []
    rows_by_code = {}
    for row in doc.appendix_rows:
        rows_by_code.setdefault(row.appendix_code, []).append(row)
    for appendix in doc.appendices:
        rows = rows_by_code.get(appendix.appendix_code) or []
        if not rows:
            continue
        data = [json.loads(r.data or "{}") for r in rows]
        keys = []
        for item in data:
            keys += [k for k in item if k not in keys and k not in HIDDEN_KEYS]
        keys.sort(key=lambda k: KEY_ORDER.index(k) if k in KEY_ORDER else len(KEY_ORDER))
        numeric = {k for k in keys if all(isinstance(d.get(k), (int, float)) or d.get(k) in (None, "") for d in data)
                   and any(isinstance(d.get(k), (int, float)) for d in data) and k not in ("row_no", "line_no", "tin")}
        title = appendix.appendix_title if appendix.appendix_title not in (None, "", appendix.appendix_code) else \
            APPENDIX_TITLES.get(appendix.appendix_code, appendix.appendix_code)
        out.append(f"<h4>{escape_html(title)} "
                   f'<span class="chip muted">{len(rows)} рядк.</span></h4><div class="rr-scroll"><table><thead><tr><th>№</th>')
        out += [f'<th class="{"num" if k in numeric else ""}">{escape_html(DATA_LABELS.get(k, k))}</th>' for k in keys]
        out.append("<th>Документ</th></tr></thead><tbody>")
        totals = dict.fromkeys(numeric, 0.0)
        for row, item in zip(rows, data):
            if "counterparty" in item:
                item["counterparty"] = _title("Counterparty", item["counterparty"], cache)
            cells = []
            for k in keys:
                value = item.get(k)
                if k in numeric:
                    totals[k] += flt(value)
                cells.append(f'<td class="{"num" if k in numeric else ""}">{_cell(value, k) if value not in (None, "") else ""}</td>')
            source = ""
            if row.source_document_type and row.source_document:
                source = escape_html(_title(row.source_document_type, row.source_document, cache))
            out.append(f"<tr><td>{row.line_no}</td>{''.join(cells)}<td>{source}</td></tr>")
        out.append('<tr class="total"><td>Разом</td>'
                   + "".join(f'<td class="num">{_money(totals[k])}</td>' if k in numeric else "<td></td>" for k in keys)
                   + "<td></td></tr></tbody></table></div>")
    return "".join(out)


def _checks(doc):
    if not doc.checks:
        return ""
    out = ['<h4>Перевірки</h4><table><thead><tr><th>Код</th><th>Перевірка</th><th>Результат</th><th>Повідомлення</th>'
           "</tr></thead><tbody>"]
    for check in doc.checks:
        tone = CHECK_CLASS.get(check.result, "muted")
        out.append(f'<tr><td class="code">{escape_html(check.check_code or "")}</td><td>{escape_html(check.check_text or "")}</td>'
                   f'<td><span class="chip {tone}">{escape_html(check.result or "")}</span></td>'
                   f"<td>{escape_html(check.message or '')}</td></tr>")
    out.append("</tbody></table>")
    return "".join(out)


def render(doc):
    """The HTML of the form of the report (the tab «Декларація»)."""
    kind = frappe.get_cached_doc("Report Kind", doc.report_kind) if doc.get("report_kind") else frappe._dict()
    body = [f"<style>{CSS}</style>", '<div class="rr-view">']
    if not doc.get("report_kind"):
        body.append('<div class="rr-empty">Виберіть вид звіту й період і натисніть «Заповнити все»</div>')
    else:
        body.append(_head(doc, kind))
        if not doc.rows and not doc.appendix_rows:
            body.append('<div class="rr-empty">Звіт ще не заповнено: натисніть «Заповнити все»</div>')
        body += [_sections(doc), _appendices(doc), _checks(doc)]
    body.append("</div>")
    return "".join(body)
