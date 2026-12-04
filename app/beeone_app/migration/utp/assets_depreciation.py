"""Одноразово: параметри амортизації й накопичений знос майна як у 1С (перед першим закриттям місяця в HiveFirm).

Перенесення «Ввод в эксплуатацию ОС» (`stock_fifo.commission_assets`) узяло метод зі «Справочник.ОсновныеСредства»
(«Лінійний», 60 міс.) замість методу документа 1С: малоцінні активи (рахунок 1121) у 1С зношено на 100 % самим
документом введення (Дт 9х Кт 1321), а «Стан майна» HiveFirm не мав ані цього зносу, ані щомісячної амортизації
закриттів місяця 1С (Дт 92/93 Кт 131). Перше закриття HiveFirm нарахувало б їх удруге.

1. Метод і строк — з документа введення 1С (`_100` → «100 % у першому місяці», «Прямолинейный» → лінійний), група
   майна — за рахунком обліку (1121 → «Малоцінні»: знос на 132), стаття витрат — за «Способами отражения расходов по
   амортизации» (збут → стаття з рахунком 93, адмін → «Амортизація», рахунок 92). Пишуться «Основні засоби», рядки
   прийняття до обліку й «Параметри амортизації».
2. Знос 1С — документами «Нарахування амортизації» за місяцями 1С (рядок = проводка Кт 131 / 1321 по активу).
   Проводки бухобліку вже є (закриття місяця 1С і документи введення), тому рядки 1С пишуть лише «Стан майна»,
   «Доходи і витрати» й управлінські проводки. Місяць після останнього закриття 1С (100 % малоцінного активу, введеного у
   вересні 2026) отримує ще й рядки інших активів, як їх порахувало б закриття (з проводками НА-1): документ на місяць
   один.

   bench --site <site> execute beeone_app.migration.utp.assets_depreciation.run --kwargs "{'path': '/home/frappe/utp-dump', 'dry': 1}"
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import get_last_day, getdate

from beeone_app.migration.utp.base import Context

COMMISSIONING = "Документ.ВводВЭксплуатациюОС"
WAYS = "РегистрСведений.СпособыОтраженияРасходовПоАмортизацииОСБухгалтерскийУчет"
WAY_CATALOG = "Справочник.СпособыОтраженияРасходовПоАмортизации"
METHODS = {"_100": "once_100", "_50_50": "once_50_50", "Прямолинейный": "straight_line", "Линейный": "straight_line"}
LOW_VALUE_ACCOUNT = "1121"
DEPRECIATION_ACCOUNTS = ("131", "1321")
# the way of 1С → the ledger account of the expense
WAY_ACCOUNTS = {"збут": "93", "адмін": "92"}
SALES_ITEM_TITLE = "Амортизація (збут)"
COMMENT = "З 1С: амортизація до першого закриття місяця в HiveFirm"


def _value(v):
    return v.get("value") if isinstance(v, dict) else v


def _depreciation_item():
    return frappe.db.get_value("Income Expense Item", {"predefined_id": "depreciation"}, "name")


def _sales_item(dry):
    """The item «Амортизація (збут)» of the same kind and class as «Амортизація», its expense goes to 93 (a Ledger
    Account Mapping on the item)."""
    base = frappe.get_doc("Income Expense Item", _depreciation_item())
    name = frappe.db.get_value("Income Expense Item", {"title": SALES_ITEM_TITLE}, "name")
    if not name:
        doc = frappe.get_doc({
            "doctype": "Income Expense Item", "title": SALES_ITEM_TITLE, "parent_item": base.parent_item,
            "item_kind": base.item_kind, "expense_class": base.expense_class,
            "distribution_method": base.distribution_method, "management_account": base.management_account,
            "expense_element": base.expense_element,
        })
        doc.flags.ignore_permissions = True
        doc.insert()
        name = doc.name
    if not frappe.db.exists("Ledger Account Mapping", {"account_purpose": "income_expense", "object": name}):
        frappe.get_doc({
            "doctype": "Ledger Account Mapping", "account_purpose": "income_expense",
            "object_type": "Income Expense Item", "object": name, "account": WAY_ACCOUNTS["збут"],
            "expense_element": "depreciation",
        }).insert(ignore_permissions=True)
    return name


def _ways(ctx) -> dict:
    """{asset: 'збут' | 'адмін'} — the latest way of 1С."""
    names = {r["Ссылка"]["ref"]: r.get("Наименование") for r in ctx.pkg.records(WAY_CATALOG)}
    found = {}
    for r in sorted(ctx.pkg.records(WAYS), key=lambda r: r.get("Период") or ""):
        asset = ctx.ref(r.get("ОсновноеСредство"), "Fixed Asset")
        way = (r.get("СпособыОтраженияРасходовПоАмортизации") or {}).get("ref")
        if asset and way in names:
            found[asset] = (names[way] or "").strip()
    return found


def _parameters(ctx) -> dict:
    """{asset: (method, life months)} of the posted commissioning documents of 1С."""
    found = {}
    for r in ctx.pkg.records(COMMISSIONING):
        if not r.get("Проведен") or r.get("ПометкаУдаления"):
            continue
        method = METHODS.get(_value(r.get("СпособНачисленияАмортизацииБУ")))
        life = int(r.get("СрокПолезногоИспользованияБУ") or 0) or None
        for row in r.get("ОС") or []:
            asset = ctx.ref(row.get("ОсновноеСредство"), "Fixed Asset")
            if asset and method:
                found[asset] = (method, life)
    return found


def _low_value_assets(organization) -> set:
    return {
        r[0] for r in frappe.db.sql(
            """select subconto_dr_1 from `tabLedger Entry` where organization = %s and registrar_type = 'Asset Acquisition'
            and account_dr = %s""",
            (organization, LOW_VALUE_ACCOUNT),
        )
    }


def fix_parameters(ctx, organization, dry) -> list:
    changes = []
    params, ways, low = _parameters(ctx), _ways(ctx), _low_value_assets(organization)
    sales_item = _sales_item(dry) if "збут" in ways.values() else None
    general = _depreciation_item()
    for asset in sorted(set(params) | set(ways)):
        method, life = params.get(asset, (None, None))
        item = sales_item if ways.get(asset) == "збут" else general
        values = {}
        if method:
            values["depreciation_method"] = method
            values["useful_life_months"] = life if method not in ("once_100", "once_50_50") else 0
        fixed = {**values, **({"asset_group": "low_value"} if asset in low else {})}
        current = frappe.db.get_value("Fixed Asset", asset, list(fixed), as_dict=True) if fixed else {}
        if fixed and any(current.get(k) != v for k, v in fixed.items()):
            changes.append((asset, "Fixed Asset", dict(current), fixed))
            frappe.db.set_value("Fixed Asset", asset, fixed, update_modified=False)
        for name in frappe.get_all("Asset Depreciation Params", filters={"organization": organization, "asset": asset}, pluck="name"):
            frappe.db.set_value("Asset Depreciation Params", name, {**values, "income_expense_item": item}, update_modified=False)
        for name in frappe.get_all("Asset Acquisition Item", filters={"asset": asset}, pluck="name"):
            frappe.db.set_value("Asset Acquisition Item", name, {**values, "income_expense_item": item}, update_modified=False)
    return changes


def _history(organization) -> dict:
    """{month: {asset: amount}} of the depreciation entries of 1С (Кт 131 / 1321 by asset)."""
    found = defaultdict(lambda: defaultdict(Decimal))
    for asset, posting_date, amount in frappe.db.sql(
        """select subconto_cr_1, posting_date, amount from `tabLedger Entry`
        where organization = %s and account_cr in %s and registrar_type != 'Depreciation'""",
        (organization, DEPRECIATION_ACCOUNTS),
    ):
        found[getdate(posting_date).replace(day=1)][asset] += Decimal(str(amount))
    return found


def _closed_until(organization):
    """The last month closed in the ledger before the run (the closings of 1С): later months are closed by HiveFirm."""
    month = frappe.db.sql(
        """select max(period) from `tabLedger Period Closing` where organization = %s and docstatus = 1""", organization
    )[0][0]
    return getdate(month) if month else None


def _credit_asset(entry):
    for key, value in entry.items():
        if "cr" in key and isinstance(value, dict):
            for item in value.values():
                return item[1] if isinstance(item, tuple) else item
    return None


def load_history(organization, dry) -> list:
    """A document per month of 1С. A month after the last closing of 1С (the 100 % of a low-value asset commissioned in a
    month HiveFirm closes) gets also the rows of the other assets, as the closing would calculate them: one document per
    month; the rows of 1С write no entry, the calculated ones write НА-1."""
    from beeone_app.assets.doctype.depreciation import depreciation as module
    from beeone_app.ledger.postings import engine

    closed_until = _closed_until(organization)
    own = engine.ledger_entries
    onec = set()
    # the entries of 1С are on the closings and the commissioning documents of 1С: no second entry
    engine.ledger_entries = lambda doc: (
        [entry for entry in own(doc) if _credit_asset(entry) not in onec] if doc.doctype == module.DOCTYPE else own(doc)
    )
    frappe.flags.in_migration_utp = True
    done = []
    try:
        for month, amounts in sorted(_history(organization).items()):
            if frappe.db.exists(module.DOCTYPE, {"organization": organization, "period_month": month, "docstatus": 1}):
                done.append((str(month), "є"))
                continue
            end = get_last_day(month)
            rows = []
            onec.clear()
            onec.update(amounts)
            for asset, amount in sorted(amounts.items()):
                params = module.parameters(organization, asset, month)
                cost, _ = module.asset_balance(organization, asset, frappe.utils.add_days(end, 1))
                _, accumulated = module.asset_balance(organization, asset, month)
                rows.append({
                    "asset": asset, "department": params.get("department"),
                    "depreciation_method": params.get("depreciation_method"), "cost": float(cost),
                    "accumulated_before": float(accumulated), "residual_before": float(cost - accumulated),
                    "amount": float(amount), "income_expense_item": params.get("income_expense_item"),
                    "business_line": params.get("business_line"),
                })
            calculated = 0.0
            if closed_until and month > closed_until:
                for asset in module.candidate_assets(organization, month):
                    values = None if asset in amounts else module.asset_row(organization, asset, month)
                    if values and values["amount"]:
                        rows.append(values)
                        calculated += values["amount"]
            doc = frappe.get_doc({
                "doctype": module.DOCTYPE, "organization": organization, "period_month": month, "posting_date": end,
                "posting_time": "23:59:00", "comment": COMMENT, "assets": rows,
            })
            doc.flags.ignore_permissions = True
            doc.insert()
            doc.submit()
            done.append((str(month), doc.name, float(sum(amounts.values())), calculated))
    finally:
        engine.ledger_entries = own
        frappe.flags.in_migration_utp = False
    return done


def run(path="/home/frappe/utp-dump", organization="000000001", dry=True):
    ctx = Context(path)
    changes = fix_parameters(ctx, organization, dry)
    history = load_history(organization, dry)
    if dry:
        frappe.db.rollback()
    else:
        frappe.db.commit()
    result = {"parameters": changes, "history": history, "dry": bool(dry)}
    print(result)
    return result
