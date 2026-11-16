# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Керівник"}

BUTTONS = ["Зберегти", "Скасувати зміни", "Закрити"]

# Sections and elements in the order of the "Перелік" table of docs/компанія/константи.md.
PAGE_LAYOUT = [
    {
        "label": 'Загальні',
        "elements": [
            {"fieldname": 'use_multiple_organizations', "label": 'Облік за кількома організаціями', "kind": 'check'},
            {"fieldname": 'use_multi_currency', "label": 'Облік у валютах', "kind": 'check'},
            {"fieldname": 'use_contracts', "label": 'Облік за договорами', "kind": 'check'},
            {"fieldname": 'use_additional_attributes', "label": 'Додаткові реквізити і відомості', "kind": 'check'},
            {"fieldname": 'restrict_counterparty_access', "label": 'Обмежувати доступ до контрагентів', "kind": 'check'},
            {"fieldname": 'allow_posted_edit', "label": 'Дозволити редагування проведених документів', "kind": 'check'},
            {"fieldname": 'accounting_currency', "label": 'Валюта обліку', "kind": 'link'},
            {"fieldname": 'accounting_start_date', "label": 'Дата початку ведення обліку', "kind": 'date'},
            {"fieldname": 'default_organization', "label": 'Основна організація', "kind": 'link'},
            {"fieldname": 'default_department', "label": 'Основний підрозділ', "kind": 'link'},
            {"fieldname": 'default_warehouse', "label": 'Основний склад', "kind": 'link'},
        ],
    },
    {
        "label": 'Номенклатура і склад',
        "elements": [
            {"fieldname": 'use_item_variants', "label": 'Характеристики номенклатури', "kind": 'check'},
            {"fieldname": 'use_batches', "label": 'Партії номенклатури', "kind": 'check'},
            {"fieldname": 'use_multiple_uom', "label": 'Кілька одиниць виміру', "kind": 'check'},
            {"fieldname": 'use_bundles', "label": 'Набори (комплекти)', "kind": 'check'},
            {"fieldname": 'use_storage_bins', "label": 'Комірки складів', "kind": 'check'},
            {"fieldname": 'use_serial_numbers', "label": 'Серійні номери', "kind": 'check'},
            {"fieldname": 'use_order_scheme', "label": 'Ордерна схема складів', "kind": 'check'},
            {"fieldname": 'use_reservation', "label": 'Резервування запасів', "kind": 'check'},
            {"fieldname": 'auto_reserve', "label": 'Резервувати автоматично', "kind": 'check'},
            {"fieldname": 'allow_negative_stock', "label": "Дозволяти проведення з від'ємними залишками запасів", "kind": 'check'},
            {"fieldname": 'use_commission_out', "label": 'Передача запасів на комісію', "kind": 'check'},
            {"fieldname": 'use_commission_in', "label": 'Прийом запасів на комісію', "kind": 'check'},
        ],
    },
    {
        "label": 'Ціни, знижки і ПДВ',
        "elements": [
            {"fieldname": 'use_discounts', "label": 'Знижки і націнки', "kind": 'check'},
            {"fieldname": 'use_automatic_discounts', "label": 'Автоматичні знижки', "kind": 'check'},
            {"fieldname": 'use_discount_cards', "label": 'Дисконтні картки', "kind": 'check'},
            {"fieldname": 'default_sales_price_type', "label": 'Основний вид цін продажу', "kind": 'link'},
            {"fieldname": 'default_purchase_price_type', "label": 'Основний вид цін закупівлі', "kind": 'link'},
            {"fieldname": 'default_vat_rate', "label": 'Основна ставка ПДВ', "kind": 'link'},
        ],
    },
    {
        "label": 'Продажі, закупівлі, виробництво, сервіс, CRM',
        "elements": [
            {"fieldname": 'plan_payment_in_orders', "label": 'Планувати оплату в замовленнях', "kind": 'check'},
            {"fieldname": 'use_work_orders', "label": 'Замовлення-наряди (роботи і сервіс)', "kind": 'check'},
            {"fieldname": 'use_time_tracking', "label": 'Облік робочого часу', "kind": 'check'},
            {"fieldname": 'use_piecework', "label": 'Відрядні наряди', "kind": 'check'},
            {"fieldname": 'use_production', "label": 'Виробництво', "kind": 'check'},
            {"fieldname": 'use_crm', "label": 'CRM і маркетинг', "kind": 'check'},
            {"fieldname": 'use_mailings', "label": 'Розсилки', "kind": 'check'},
            {"fieldname": 'use_segments', "label": 'Сегменти контрагентів', "kind": 'check'},
            {"fieldname": 'new_customer_order_state', "label": 'Стан нового замовлення покупця', "kind": 'link'},
            {"fieldname": 'new_supplier_order_state', "label": 'Стан нового замовлення постачальнику', "kind": 'link'},
        ],
    },
    {
        "label": 'Гроші і роздріб',
        "elements": [
            {"fieldname": 'use_payment_requests', "label": 'Заявки на витрачання коштів', "kind": 'check'},
            {"fieldname": 'use_acquiring', "label": 'Оплата платіжними картками (еквайринг)', "kind": 'check'},
            {"fieldname": 'use_advance_holders', "label": 'Підзвітні особи', "kind": 'check'},
            {"fieldname": 'use_bank_exchange', "label": 'Обмін з банком', "kind": 'check'},
            {"fieldname": 'use_retail', "label": 'Роздрібна торгівля (РРО/ПРРО)', "kind": 'check'},
            {"fieldname": 'cash_flow_item_customer_receipts', "label": 'Стаття надходжень від покупців', "kind": 'link'},
            {"fieldname": 'cash_flow_item_supplier_payments', "label": 'Стаття виплат постачальникам', "kind": 'link'},
        ],
    },
    {
        "label": 'Зарплата, майно, фінанси, ПДВ, бюджетування',
        "elements": [
            {"fieldname": 'use_payroll', "label": 'Зарплата і персонал', "kind": 'check'},
            {"fieldname": 'use_fixed_assets', "label": 'Необоротні активи (майно)', "kind": 'check'},
            {"fieldname": 'use_cash_basis_reporting', "label": 'Доходи і витрати касовим методом', "kind": 'check'},
            {"fieldname": 'use_budgeting', "label": 'Бюджетування', "kind": 'check'},
            {"fieldname": 'use_vat_accounting', "label": 'Регламентований облік ПДВ', "kind": 'check'},
            {"fieldname": 'default_business_line', "label": 'Основний напрям діяльності', "kind": 'link'},
        ],
    },
    {
        "label": 'Контролі та межі значень',
        "elements": [
            {"fieldname": 'rate_min_date', "label": 'Найраніша дата курсу', "kind": 'date'},
            {"fieldname": 'rate_max_days_ahead', "label": 'Курс наперед, днів', "kind": 'int'},
            {"fieldname": 'rate_deviation_percent', "label": 'Допустиме відхилення курсу, %', "kind": 'float'},
            {"fieldname": 'cash_settlement_limit', "label": 'Ліміт готівкових розрахунків', "kind": 'currency'},
            {"fieldname": 'dashboard_cache_minutes', "label": 'Кеш показників монітора, хв', "kind": 'int'},
            {"fieldname": 'credit_limit_control', "label": 'Контроль ліміту заборгованості', "kind": 'select'},
            {"fieldname": 'block_expired_batch_sale', "label": 'Забороняти продаж прострочених партій', "kind": 'check'},
            {"fieldname": 'default_slot_minutes', "label": 'Тривалість нового запису в планувальнику, хв', "kind": 'int'},
            {"fieldname": 'production_default_days', "label": 'Типовий строк виконання замовлення на виробництво, днів', "kind": 'int'},
        ],
    },
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    sections = [
        {"label": s["label"], "elements": [dict(e) for e in s["elements"]]} for s in PAGE_LAYOUT
    ]
    return {
        "sections": sections,
        "buttons": list(BUTTONS),
        "search": {"label": "Пошук за назвою опції", "fieldname": "search"},
    }
