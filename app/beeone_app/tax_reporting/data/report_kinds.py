# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Report Kinds (ZVT-031).

Single source of truth:
- docs/звітність/види-звітів.md › «Предвизначені елементи», «Початкове заповнення (2026)», «Коди форм XML»
- docs/звітність/статистична-звітність.md › «Призначення»

The values are the supplied data of the catalog: `ensure_predefined` adds a missing kind and fills an empty
`recipient` of an existing one, it never overwrites what the user changed (form codes, deadlines, titles...).
The main form code of a kind is the legal-entity (`J`) variant; the appendices (table «Додатки» of a kind), the `F`
variants of the form codes, the financial statement form sets and the tax invoice codes are the data of ZVT-032
(docs/звітність/xml-формати.md › «Коди форм»). The XML generator holds no codes: it takes them from here.
"""

from beeone_app.tax_reporting.enums import DEFAULT_REPORT_RECIPIENT, RECIPIENT_FORM_PREFIXES

GEN = "beeone_app.tax_reporting.report."
FORMS = "beeone_app.tax_reporting.forms."

PREDEFINED: list[dict] = [
    {
        "code": "stat_wage_debt",
        "title": "3-борг (місячна) — звіт про заборгованість із оплати праці (Держстат)",
        "is_submitted": 1, "recipient": "Держстат", "form_code": "S02", "form_sub": "201", "form_version": "04",
        "xsd_name": "S0220104.xsd", "periodicity": "month", "deadline_days": 3, "payment_days": None,
        "generator": FORMS + "stat_wage_debt", "signer_role": "Керівник",
    },
    {
        "code": "stat_investments", "title": "2-інвестиції (квартальна) — капітальні інвестиції (Держстат)",
        "is_submitted": 1, "recipient": "Держстат", "form_code": "S10", "form_sub": "002", "form_version": "19",
        "xsd_name": "S1000219.xsd", "periodicity": "quarter", "deadline_days": 20, "payment_days": None,
        "generator": FORMS + "stat_investments", "signer_role": "Керівник",
    },
    {
        "code": "stat_wholesale", "title": "1-опт (квартальна) — оптовий товарооборот (Держстат)",
        "is_submitted": 1, "recipient": "Держстат", "form_code": "S06", "form_sub": "013", "form_version": "18",
        "xsd_name": "S0601318.xsd", "periodicity": "quarter", "deadline_days": 22, "payment_days": None,
        "generator": FORMS + "stat_wholesale", "signer_role": "Керівник",
    },
    {
        "code": "stat_retail_stock", "title": "3-торг (квартальна) — роздрібна торгівля (Держстат)",
        "is_submitted": 1, "recipient": "Держстат", "form_code": "S06", "form_sub": "003", "form_version": "21",
        "xsd_name": "S0600321.xsd", "periodicity": "quarter", "deadline_days": 25, "payment_days": None,
        "generator": FORMS + "stat_retail_stock", "signer_role": "Керівник",
    },
    {
        "code": "stat_services_trade", "title": "9-ЗЕЗ (квартальна) — послуги зовнішньоекономічної діяльності (Держстат)",
        "is_submitted": 1, "recipient": "Держстат", "form_code": "S05", "form_sub": "009", "form_version": "13",
        "xsd_name": "S0500913.xsd", "periodicity": "quarter", "deadline_days": 40, "payment_days": None,
        "generator": FORMS + "stat_services_trade", "signer_role": "Керівник",
    },
    {
        "code": "stat_ict", "title": "1-ІКТ (річна) — використання інформаційно-комунікаційних технологій (Держстат)",
        "is_submitted": 1, "recipient": "Держстат", "form_code": "S13", "form_sub": "001", "form_version": "13",
        "xsd_name": "S1300113.xsd", "periodicity": "year", "deadline_days": 90, "payment_days": None,
        "generator": FORMS + "stat_ict", "signer_role": "Керівник",
    },
    {
        "code": "vat_return",
        "title": "Податкова декларація з податку на додану вартість (з додатками)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J02", "form_sub": "001", "form_version": "26", "xsd_name": "J0200126.xsd",
        "periodicity": "month", "deadline_days": 20, "payment_days": 10,
        "generator": GEN + "vat_return", "signer_role": "Керівник",
    },
    {
        "code": "profit_return",
        "title": "Податкова декларація з податку на прибуток підприємства",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J01", "form_sub": "001", "form_version": "29", "xsd_name": "J0100129.xsd",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": 10,
        "generator": GEN + "profit_tax_return", "signer_role": "Керівник",
    },
    {
        "code": "ep_fop",
        "title": "Податкова декларація платника єдиного податку — фізичної особи — підприємця (1–3 групи)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "F01", "form_sub": "033", "form_version": "09", "xsd_name": "F0103309.xsd",
        "periodicity": "year", "deadline_days": 60, "payment_days": None,
        "generator": GEN + "ep_fop_return", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "ep_llc",
        "title": "Податкова декларація платника єдиного податку — юридичної особи (3 група)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J01", "form_sub": "035", "form_version": "09", "xsd_name": "J0103509.xsd",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": 10,
        "generator": GEN + "ep_llc_return", "signer_role": "Керівник",
    },
    {
        "code": "property_income_return",
        "title": "Податкова декларація про майновий стан і доходи (ФОП на загальній системі)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "F01", "form_sub": "002", "form_version": "15", "xsd_name": "F0100215.xsd",
        "periodicity": "year", "deadline_days": 121, "payment_days": 10,
        "generator": GEN + "property_income_return", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "tax_calc_pit",
        "title": "Податковий розрахунок сум доходу, нарахованого (виплаченого) на користь платників податку, "
        "та сум утриманого з них податку (ПДФО, військовий збір)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J05", "form_sub": "001", "form_version": "10", "xsd_name": "J0500110.xsd",
        "periodicity": "month", "deadline_days": 20, "payment_days": 0,
        "generator": GEN + "unified_tax_calculation", "signer_role": "Керівник",
    },
    {
        "code": "ssc_report",
        "title": "Звіт щодо сум нарахованого єдиного внеску на загальнообов'язкове державне соціальне страхування "
        "(Додаток 1 (Д1) до податкового розрахунку)",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J05", "form_sub": "101", "form_version": "10", "xsd_name": "J0510110.xsd",
        "periodicity": "month", "deadline_days": 20, "payment_days": None,
        "generator": GEN + "unified_tax_calculation", "signer_role": "Керівник",
    },
    {
        "code": "fin_statement",
        "title": "Фінансова звітність (Ф1 «Баланс», Ф2 «Звіт про фінансові результати»)",
        "is_submitted": 1, "recipient": "ДПС",
        # the full form (Ф1 J0900108 + Ф2 J0900207); small / micro — FIN_STATEMENT_FORMS
        "form_code": "J09", "form_sub": "001", "form_version": "08", "xsd_name": "J0900108.xsd",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": FORMS + "fin_statement", "signer_role": "Керівник",
    },
    {
        "code": "retail_report",
        "title": "Звіт РРО (внутрішній, не подається)",
        "is_submitted": 0, "recipient": "ДПС",
        "periodicity": "custom",
        "generator": GEN + "retail_fiscal_report", "signer_role": "Керівник",
    },
    {
        "code": "book_income",
        "title": "Книга обліку доходів (внутрішня, не подається)",
        "is_submitted": 0, "recipient": "ДПС",
        "periodicity": "custom",
        "generator": GEN + "income_book", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "book_income_expense",
        "title": "Книга обліку доходів і витрат (внутрішня, не подається)",
        "is_submitted": 0, "recipient": "ДПС",
        "periodicity": "custom",
        "generator": GEN + "income_expense_book", "signer_role": "Керівник чи ФОП",
    },
    {
        "code": "stat_enterprise_short",
        # the «коротка» form is not approved any more: № 1-підприємництво (річна), наказ Держстату від 20.06.2025 № 96
        # (шаблон електронної форми S0400123 зі звіту за 2024 рік), не пізніше 28 лютого; S04 001 — 1-підприємництво
        # (S01 002 is Ф2 of the financial statements for Держстат)
        "title": "1-підприємництво (річна) — структурне обстеження підприємства (Держстат)",
        "is_submitted": 1, "recipient": "Держстат",
        "form_code": "S04", "form_sub": "001", "form_version": "23", "xsd_name": "S0400123.xsd",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": "beeone_app.tax_reporting.statistics.enterprise_short", "signer_role": "Керівник",
    },
    {
        "code": "stat_labour",
        "title": "1-ПВ (квартальна) — звіт з праці (Держстат)",
        "is_submitted": 1, "recipient": "Держстат",
        # S03 011 — 1-ПВ (квартальна), v.21 from 2025 (наказ Держстату від 15.04.2024 № 117); S03 001 is 7-тнв
        "form_code": "S03", "form_sub": "011", "form_version": "21", "xsd_name": "S0301121.xsd",
        "periodicity": "quarter", "deadline_days": 8, "payment_days": None,
        "generator": "beeone_app.tax_reporting.statistics.labour", "signer_role": "Керівник",
    },
    # the reports of the user's 1С that HiveFirm did not have (2026-11-24, tax_reporting/forms, catalog.py)
    {
        "code": "fin_cash_flow",
        "title": "Звіт про рух грошових коштів (за прямим методом), форма № 3",
        "is_submitted": 1, "recipient": "ДПС",
        # J09 009 — the direct method (J09 016 the indirect one); there is no J09 003
        "form_code": "J09", "form_sub": "009", "form_version": "04", "xsd_name": "J0900904.xsd",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": FORMS + "cash_flow", "signer_role": "Керівник",
    },
    {
        "code": "fin_equity",
        "title": "Звіт про власний капітал, форма № 4",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J09", "form_sub": "010", "form_version": "05", "xsd_name": "J0901005.xsd",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": FORMS + "equity", "signer_role": "Керівник",
    },
    {
        "code": "fin_notes",
        "title": "Примітки до річної фінансової звітності, форма № 5",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J09", "form_sub": "013", "form_version": "01", "xsd_name": "J0901301.xsd",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": FORMS + "notes", "signer_role": "Керівник",
    },
    {
        "code": "excise_return",
        "title": "Декларація акцизного податку",
        "is_submitted": 1, "recipient": "ДПС",
        # J03001 of ДПС is the communal tax calculation; the excise declaration is J02095 (v13 from 07.2025)
        "form_code": "J02", "form_sub": "095", "form_version": "13", "xsd_name": "J0209513.xsd",
        "periodicity": "month", "deadline_days": 20, "payment_days": 10,
        "generator": FORMS + "excise_return", "signer_role": "Керівник",
    },
    {"code": "land_tax", "title": "Податкова декларація з плати за землю", "is_submitted": 1, "recipient": "ДПС", "form_code": "J06", "form_sub": "020", "form_version": "08", "xsd_name": "J0602008.xsd", "periodicity": "year", "deadline_days": 51, "payment_days": None, "generator": FORMS + "land_tax", "signer_role": "Керівник"},
    {"code": "real_estate_tax", "title": "Податкова декларація з податку на нерухоме майно", "is_submitted": 1, "recipient": "ДПС", "form_code": "J03", "form_sub": "021", "form_version": "08", "xsd_name": "J0302108.xsd", "periodicity": "year", "deadline_days": 51, "payment_days": None, "generator": FORMS + "real_estate_tax", "signer_role": "Керівник"},
    {"code": "transport_tax", "title": "Податкова декларація з транспортного податку", "is_submitted": 1, "recipient": "ДПС", "form_code": "J03", "form_sub": "036", "form_version": "04", "xsd_name": "J0303604.xsd", "periodicity": "year", "deadline_days": 51, "payment_days": None, "generator": FORMS + "transport_tax", "signer_role": "Керівник"},
    {
        "code": "objects_20opp", "title": "Повідомлення за формою № 20-ОПП",
        "is_submitted": 1, "recipient": "ДПС", "form_code": "J13", "form_sub": "120", "form_version": "06",
        "xsd_name": "J1312006.xsd", "periodicity": "custom", "deadline_days": 0, "payment_days": None,
        "generator": FORMS + "objects_20opp", "signer_role": "Керівник",
    },
    {
        "code": "tax_benefits", "title": "Звіт про суми податкових пільг",
        "is_submitted": 1, "recipient": "ДПС", "form_code": "J02", "form_sub": "014", "form_version": "06",
        "xsd_name": "J0201406.xsd", "periodicity": "quarter", "deadline_days": 40, "payment_days": None,
        "generator": FORMS + "tax_benefits", "signer_role": "Керівник",
    },
    {
        "code": "hire_notice",
        "title": "Повідомлення про прийняття працівника на роботу",
        "is_submitted": 1, "recipient": "ДПС",
        # J30 010 (постанова КМУ № 413 у редакції № 184 від 21.02.2025, from 01.05.2025); J13126 is another notice
        "form_code": "J30", "form_sub": "010", "form_version": "05", "xsd_name": "J3001005.xsd",
        # filed before the work starts (not after a period)
        "periodicity": "custom", "deadline_days": 0, "payment_days": None,
        "generator": FORMS + "hire_notice", "signer_role": "Керівник",
    },
    {
        "code": "stat_disabled",
        # not a form of ДПС (no code in СКЗ 1.34.0.0): filed to the Фонд through its own cabinet
        "title": "10-ПОІ — звіт про зайнятість і працевлаштування осіб з інвалідністю",
        "is_submitted": 1, "recipient": "Фонд соцзахисту осіб з інвалідністю",
        "form_code": "", "form_sub": "", "form_version": "", "xsd_name": "",
        "periodicity": "year", "deadline_days": 59, "payment_days": None,
        "generator": FORMS + "disabled_10poi", "signer_role": "Керівник",
    },
    {
        "code": "tck_hire_notice",
        "title": "Повідомлення ТЦК та СП про прийнятих і звільнених військовозобов'язаних",
        "is_submitted": 1, "recipient": "ТЦК та СП", "form_code": "", "form_sub": "", "form_version": "", "xsd_name": "",
        "periodicity": "custom", "deadline_days": 7, "payment_days": None,
        "generator": FORMS + "tck_notice", "signer_role": "Керівник",
    },
    {
        "code": "military_headcount",
        "title": "Звіт про чисельність працюючих і заброньованих військовозобов'язаних",
        "is_submitted": 1, "recipient": "ТЦК та СП", "form_code": "", "form_sub": "", "form_version": "", "xsd_name": "",
        "periodicity": "year", "deadline_days": 15, "payment_days": None,
        "generator": FORMS + "tck_notice", "signer_role": "Керівник",
    },
    {
        "code": "stat_vacancies",
        # not a form of ДПС (no code in СКЗ 1.34.0.0): filed to the employment centre
        "title": "3-ПН — інформація про попит на робочу силу (вакансії)",
        "is_submitted": 1, "recipient": "Центр зайнятості",
        "form_code": "", "form_sub": "", "form_version": "", "xsd_name": "",
        "periodicity": "custom", "deadline_days": 0, "payment_days": None,
        "generator": FORMS + "vacancies_3pn", "signer_role": "Керівник",
    },
    {
        "code": "stat_services",
        # filed through ДПС as S26 010 (S2601007 from 2025, наказ Держстату від 08.04.2024 № 97); no XML yet
        "title": "1-послуги (квартальна) — обсяг реалізованих послуг (Держстат)",
        "is_submitted": 1, "recipient": "Держстат",
        "form_code": "", "form_sub": "", "form_version": "", "xsd_name": "",
        "periodicity": "quarter", "deadline_days": 40, "payment_days": None,
        "generator": FORMS + "services_1", "signer_role": "Керівник",
    },
    {
        "code": "stat_prices_industry",
        # filed through ДПС as S04 012 (S0401212 from 2025, наказ Держстату від 28.03.2024 № 66); no XML yet
        "title": "1-ціни (пром) — ціни виробників промислової продукції (Держстат)",
        "is_submitted": 1, "recipient": "Держстат",
        "form_code": "", "form_sub": "", "form_version": "", "xsd_name": "",
        # не пізніше 4-го числа місяця, наступного за звітним (наказ Держстату від 28.03.2024 № 66)
        "periodicity": "month", "deadline_days": 4, "payment_days": None,
        "generator": FORMS + "prices_industry", "signer_role": "Керівник",
    },
    {
        "code": "vat_payer_table",
        "title": "Таблиця даних платника ПДВ",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J13", "form_sub": "123", "form_version": "04", "xsd_name": "J1312304.xsd",
        "periodicity": "custom", "deadline_days": 0, "payment_days": None,
        "generator": FORMS + "vat_payer_table", "signer_role": "Керівник",
    },
    {
        "code": "vat_stop_explanation",
        "title": "Повідомлення про подання пояснень щодо зупиненої ПН/РК",
        "is_submitted": 1, "recipient": "ДПС",
        "form_code": "J13", "form_sub": "126", "form_version": "03", "xsd_name": "J1312603.xsd",
        "periodicity": "custom", "deadline_days": 0, "payment_days": None,
        "generator": FORMS + "vat_stop_explanation", "signer_role": "Керівник",
    },
    {
        "code": "controlled_transactions", "title": "Звіт про контрольовані операції",
        "is_submitted": 1, "recipient": "ДПС", "form_code": "J01", "form_sub": "047", "form_version": "07",
        "xsd_name": "J0104707.xsd", "periodicity": "year", "deadline_days": 274, "payment_days": None,
        "generator": FORMS + "controlled_transactions", "signer_role": "Керівник",
    },
    {
        "code": "mgk_notice", "title": "Повідомлення про участь у міжнародній групі компаній",
        "is_submitted": 1, "recipient": "ДПС", "form_code": "J18", "form_sub": "001", "form_version": "03",
        "xsd_name": "J1800103.xsd", "periodicity": "year", "deadline_days": 273, "payment_days": None,
        "generator": FORMS + "mgk_notice", "signer_role": "Керівник",
    },
    {
        "code": "cfc_report", "title": "Звіт про контрольовані іноземні компанії",
        "is_submitted": 1, "recipient": "ДПС", "form_code": "J01", "form_sub": "087", "form_version": "01",
        "xsd_name": "J0108701.xsd", "periodicity": "year", "deadline_days": 121, "payment_days": None,
        "generator": FORMS + "cfc_report", "signer_role": "Керівник",
    },
    {"code": "eco_tax", "title": "Податкова декларація з екологічного податку", "is_submitted": 1,
     "recipient": "ДПС", "form_code": "J03", "form_sub": "020", "form_version": "06", "xsd_name": "J0302006.xsd",
     "periodicity": "quarter", "deadline_days": 40, "payment_days": 10, "generator": FORMS + "eco_tax", "signer_role": "Керівник"},
    {"code": "rent_tax", "title": "Податкова декларація з рентної плати", "is_submitted": 1,
     "recipient": "ДПС", "form_code": "J08", "form_sub": "001", "form_version": "08", "xsd_name": "J0800108.xsd",
     "periodicity": "quarter", "deadline_days": 40, "payment_days": 10, "generator": FORMS + "rent_tax", "signer_role": "Керівник"},
    {"code": "tourist_tax", "title": "Податкова декларація з туристичного збору", "is_submitted": 1,
     "recipient": "ДПС", "form_code": "J03", "form_sub": "035", "form_version": "07", "xsd_name": "J0303507.xsd",
     "periodicity": "quarter", "deadline_days": 40, "payment_days": 10, "generator": FORMS + "tourist_tax", "signer_role": "Керівник"},
    # the consolidated statements of a group (T-2577): Ф1-к is the main document, Ф2-к…Ф4-к its appendices
    {"code": "fin_consolidated", "title": "Консолідована фінансова звітність (Ф1-к, Ф2-к, Ф3-к, Ф4-к)", "is_submitted": 1,
     "recipient": "ДПС", "form_code": "J09", "form_sub": "017", "form_version": "03", "xsd_name": "J0901703.xsd",
     "periodicity": "year", "deadline_days": 120, "payment_days": None, "generator": FORMS + "fin_consolidated",
     "signer_role": "Керівник"},
    # Ф6 — the appendix to the notes (П(С)БО 29), S01 060 filed through ДПС with the annual statements; the recipient
    # of an S-form is «Держстат» as of the other S-forms (Report Kind.validate_recipient: ДПС takes J/F codes only)
    {"code": "fin_segments", "title": "Додаток до приміток до річної фінансової звітності «Інформація за сегментами», форма № 6",
     "is_submitted": 1, "recipient": "Держстат", "form_code": "S01", "form_sub": "060", "form_version": "07",
     "xsd_name": "S0106007.xsd", "periodicity": "year", "deadline_days": 59, "payment_days": None,
     "generator": FORMS + "fin_segments", "signer_role": "Керівник"},
]

# a generator supplied before is replaced by the current one when the user did not change it
SUPERSEDED_GENERATORS: dict[str, tuple[str, ...]] = {
    # Ф1 only -> Ф1 and Ф2 in one report (2026-11-24)
    "fin_statement": ("beeone_app.ledger.report.balance_sheet_f1",),
}

# a periodicity supplied before (e.g. quarterly tax_calc_pit/ssc_report -> monthly for legal entities)
SUPERSEDED_PERIODICITY: dict[str, str] = {
    "tax_calc_pit": "quarter",
    "ssc_report": "quarter",
}


def _app(code, title, sub, xsd, condition=""):
    return {"appendix_code": code, "appendix_title": title, "appendix_sub": sub, "appendix_xsd": xsd,
            "appendix_condition": condition}


# ТЧ «Додатки» of the predefined kinds (docs › «Коди форм XML»); the `J` variant, see `form_variant`
APPENDICES: dict[str, list[dict]] = {
    "real_estate_tax": [_app("Д2", "Додаток 2 (нежитлова нерухомість)", "122", "J0312208.xsd")],
    "vat_return": [
        _app("Д1", "Додаток Д1 (ПН/РК, не зареєстровані в ЄРПН, і податковий кредит за постачальниками)", "005",
             "J0200526.xsd"),
        _app("Д2", "Додаток Д2 (довідка про від'ємне значення, що зараховується до кредиту наступного періоду)", "152",
             "J0215226.xsd"),
        _app("Д3", "Додаток Д3 (заява про повернення суми бюджетного відшкодування)", "998", "J0299826.xsd",
             "R2002G > 0"),
        _app("Д5", "Додаток Д5 (розрахунок частки використання в оподатковуваних операціях)", "157", "J0215726.xsd"),
    ],
    "profit_return": [
        _app("РІ", "Додаток РІ (різниці)", "118", "J0111829.xsd"),
        _app("ПЗ", "Додаток ПЗ (зменшення податку)", "113", "J0111329.xsd"),
    ],
    "tax_calc_pit": [
        _app("4ДФ", "Додаток 4ДФ (ПДФО, ВЗ за фізичними особами)", "104", "J0510410.xsd"),
    ],
    "ssc_report": [],
    "controlled_transactions": [_app("КО", "Відомості про особу, яка бере участь у контрольованих операціях", "471", "J0147107.xsd")],
    "mgk_notice": [],
    "cfc_report": [],
    "eco_tax": [_app("Д1", "Д1 — викиди в атмосферне повітря", "201", "J0320106.xsd"),
                 _app("Д2", "Д2 — скиди у водні об'єкти", "202", "J0320206.xsd"),
                 _app("Д3", "Д3 — розміщення відходів", "203", "J0320306.xsd")],
    "rent_tax": [_app("Д1", "Д1 — користування надрами", "101", "J0810108.xsd"),
                  _app("Д5", "Д5 — спеціальне використання води", "105", "J0810508.xsd")],
    "tourist_tax": [_app("Д", "Д — розрахунок туристичного збору", "135", "J0313507.xsd")],
    "fin_consolidated": [_app("Ф2-к", "Консолідований звіт про фінансові результати (Звіт про сукупний дохід)", "018",
                              "J0901801.xsd"),
                         _app("Ф3-к", "Консолідований звіт про рух грошових коштів (за прямим методом)", "019",
                              "J0901902.xsd"),
                         _app("Ф4-к", "Консолідований звіт про власний капітал", "021", "J0902102.xsd")],
}

# form codes of the tax invoice and the adjustment calculation (no report kind: the tax invoice generator reads them)
TAX_INVOICE_FORMS: dict[str, dict] = {
    "tax_invoice": {"form_code": "J12", "form_sub": "010", "form_version": "16", "xsd_name": "J1201016.xsd"},
    "adjustment_calculation": {"form_code": "J12", "form_sub": "012", "form_version": "16", "xsd_name": "J1201216.xsd"},
}

# financial statement form sets: the form of the accounting parameters resource -> the Ф1/Ф2 pair (Ф3 — full only)
FIN_STATEMENT_FORMS: dict[str, list[dict]] = {
    "full": [
        {"statement": "Ф1", "form_sub": "001", "form_version": "08", "xsd_name": "J0900108.xsd"},
        {"statement": "Ф2", "form_sub": "002", "form_version": "07", "xsd_name": "J0900207.xsd"},
        {"statement": "Ф3", "form_sub": "009", "form_version": "04", "xsd_name": "J0900904.xsd"},
    ],
    # Ф1-м + Ф2-м (Ф1-мс + Ф2-мс) are one document of ДПС
    "small": [
        {"statement": "Ф1-м, Ф2-м", "form_sub": "011", "form_version": "07", "xsd_name": "J0901107.xsd"},
    ],
    "micro": [
        {"statement": "Ф1-мс, Ф2-мс", "form_sub": "012", "form_version": "05", "xsd_name": "J0901205.xsd"},
    ],
}

# kinds whose form code has the `F` variant for an individual entrepreneur (the `J` one for a legal entity)
PERSON_VARIANT_KINDS = {"tax_calc_pit", "ssc_report"}

BY_CODE: dict[str, dict] = {row["code"]: row for row in PREDEFINED}

# titles supplied before T-2284: an unchanged one is replaced by the current title, an edited one is kept
SUPERSEDED_TITLES: dict[str, tuple[str, ...]] = {
    "stat_enterprise_short": ("1-підприємництво (коротка) — звіт про основні показники діяльності підприємства (Держстат)",),
    "ssc_report": (
        "Звіт щодо сум нарахованого єдиного внеску на загальнообов'язкове державне соціальне страхування "
        "(Додаток 4)",
    ),
}


def periodicity_for(kind_code, organization=None):
    """(periodicity, deadline_days) of `kind_code` for `organization` (FOP files tax_calc_pit / ssc_report quarterly)."""
    row = BY_CODE.get(kind_code) or {}
    code = kind_code
    periodicity, deadline_days = row.get("periodicity"), row.get("deadline_days")
    try:
        import frappe

        saved = frappe.db.get_value(
            "Report Kind", {"code": kind_code}, ["code", "periodicity", "deadline_days"], as_dict=True
        ) or frappe.db.get_value(
            "Report Kind", kind_code, ["code", "periodicity", "deadline_days"], as_dict=True
        )
        if saved:
            code = saved.get("code") or code
            periodicity = saved.get("periodicity") or periodicity
            if saved.get("deadline_days") is not None:
                deadline_days = saved.get("deadline_days")
        if organization and code in PERSON_VARIANT_KINDS:
            legal = frappe.db.get_value("Organization", organization, "legal_entity_kind")
            if legal and legal != "legal_entity":
                return "quarter", 40
    except Exception:
        pass
    return periodicity or "month", deadline_days


def form_variant(value, is_individual):
    """A form code / schema name in the variant of the person: `J…` legal entity, `F…` individual."""
    value = value or ""
    if value[:1] in ("J", "F"):
        return ("F" if is_individual else "J") + value[1:]
    return value


def form_profile(kind_code, is_individual=False, form_kind=None):
    """The (C_DOC, C_DOC_SUB, C_DOC_VER, xsd_name) list of the forms a kind submits — the main form, then the
    appendices; for `fin_statement` the Ф1/Ф2 pair of `form_kind` (full, small, micro; Ф3 — full only).
    Taken from the Report Kind of the site when it exists, from the supplied data otherwise."""
    row = dict(BY_CODE.get(kind_code) or {})
    appendices = [dict(a) for a in APPENDICES.get(kind_code, [])]
    try:
        import frappe

        if frappe.db.exists("Report Kind", {"code": kind_code}):
            doc = frappe.get_doc("Report Kind", {"code": kind_code})
            row = {k: doc.get(k) for k in ("form_code", "form_sub", "form_version", "xsd_name")}
            appendices = [a.as_dict() for a in doc.get("appendices") or []]
    except Exception:  # no site (unit use): the supplied data
        pass
    individual = is_individual and (kind_code in PERSON_VARIANT_KINDS or row.get("form_code", "")[:1] == "F")
    code, version = form_variant(row.get("form_code"), individual), row.get("form_version")
    if kind_code == "fin_statement":
        forms = FIN_STATEMENT_FORMS.get(form_kind or "full", FIN_STATEMENT_FORMS["full"])
        return [(code, f["form_sub"], f.get("form_version") or version, f["xsd_name"]) for f in forms]
    result = [(code, row.get("form_sub"), version, form_variant(row.get("xsd_name"), individual))]
    for a in appendices:
        result.append((form_variant(code, individual), a.get("appendix_sub"), version,
                       form_variant(a.get("appendix_xsd"), individual)))
    return result


def predefined_recipient(code):
    """The supplied `recipient` of a predefined kind, None for a kind added by the user."""
    row = BY_CODE.get(code)
    return row["recipient"] if row else None


def recipient_for_form(form_code):
    """The recipient a form code belongs to by its prefix (`S` — Держстат), the default one otherwise."""
    prefix = (form_code or "").strip()[:1].upper()
    for recipient, prefixes in RECIPIENT_FORM_PREFIXES.items():
        if prefix in prefixes:
            return recipient
    return DEFAULT_REPORT_RECIPIENT


def ensure_predefined():
    """Add the missing predefined kinds and fill the empty `recipient`; returns the number of changes (0 on a rerun)."""
    import frappe

    if not frappe.db.table_exists("Report Kind"):
        return 0
    changes = 0
    columns = set(frappe.db.get_table_columns("Report Kind"))
    if "recipient" in columns:
        for name, code, form_code in frappe.db.sql(
            """SELECT name, code, form_code FROM "tabReport Kind" WHERE COALESCE(recipient, '') = ''"""
        ):
            recipient = predefined_recipient(code) or recipient_for_form(form_code)
            frappe.db.set_value("Report Kind", name, "recipient", recipient, update_modified=False)
            changes += 1

    for code, superseded in SUPERSEDED_TITLES.items():
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        if name and frappe.db.get_value("Report Kind", name, "title") in superseded:
            frappe.db.set_value("Report Kind", name, "title", BY_CODE[code]["title"], update_modified=False)
            changes += 1

    for code, superseded in SUPERSEDED_GENERATORS.items():
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        if name and frappe.db.get_value("Report Kind", name, "generator") in superseded:
            frappe.db.set_value("Report Kind", name, "generator", BY_CODE[code]["generator"], update_modified=False)
            changes += 1

    for code, superseded in SUPERSEDED_PERIODICITY.items():
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        old = (superseded,) if isinstance(superseded, str) else superseded
        if name and frappe.db.get_value("Report Kind", name, "periodicity") in old:
            frappe.db.set_value("Report Kind", name, {
                "periodicity": BY_CODE[code]["periodicity"],
                "deadline_days": BY_CODE[code]["deadline_days"],
            }, update_modified=False)
            changes += 1

    for row in PREDEFINED:
        if frappe.db.exists("Report Kind", {"code": row["code"]}):
            continue
        doc = frappe.get_doc({"doctype": "Report Kind", "is_active": 1, "deletion_mark": 0, **row,
                              "appendices": [dict(a) for a in APPENDICES.get(row["code"], [])]})
        doc.insert(ignore_permissions=True)
        changes += 1
    return changes + ensure_appendices()


def ensure_appendices():
    """Add the missing supplied appendices (by `appendix_code`) to the kinds of the site; a row the user changed or
    added is kept. Returns the number of added rows (0 on a rerun)."""
    import frappe

    if not frappe.db.table_exists("Report Kind Appendix"):
        return 0
    added = 0
    for code, rows in APPENDICES.items():
        name = frappe.db.get_value("Report Kind", {"code": code}, "name")
        if not name:
            continue
        doc = frappe.get_doc("Report Kind", name)
        have = {(a.appendix_code or "").strip() for a in doc.get("appendices") or []}
        for row in rows:
            if row["appendix_code"] not in have:
                doc.append("appendices", dict(row))
                added += 1
        if len(doc.appendices) and added:
            doc.flags.ignore_permissions = True
            doc.save()
    return added
