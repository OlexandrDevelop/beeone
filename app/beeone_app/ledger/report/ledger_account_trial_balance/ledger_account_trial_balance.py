# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-013, BUH-144, BUH-145, BUH-146, BUH-147: «Ledger Account Trial Balance» (ОСВ по рахунку).

BUH-013 gives the parameters, defaults and access; BUH-144 groups the account
by the ``levels`` and calculates the opening balance, turnover and closing
balance. BUH-145 adds the quantity and the currency amount columns. BUH-146 shows, under
every lowest-level group, the turnover in the correspondence with other accounts (``by_corr``). BUH-147 adds the report variants, the
drill-down data, the header, the red marks of the opposite balance and the checks against the trial balance and the stock register.
"""

import json

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, formatdate, get_first_day, get_last_day, getdate, today

from beeone_app.ledger.policy import organizations_with_ledger
from beeone_app.ledger.queries import MAX_LEVELS, REGISTER
from beeone_app.ledger.report import bands, structure
from beeone_app.ledger.report.presentation import organization_titles

REPORT = "Ledger Account Trial Balance"
ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
LEVEL_SUBACCOUNTS = "Субрахунки"
LEVEL_CURRENCY = "Валюта"

VARIANT_SUBCONTO = "За субконто"
VARIANT_COUNTERPARTIES = "Розрахунки за контрагентами"
VARIANT_STOCK = "Запаси за складами"
VARIANT_BATCHES = "Запаси за партіями"
VARIANT_CORR = "З кореспонденцією"
VARIANTS = (VARIANT_SUBCONTO, VARIANT_COUNTERPARTIES, VARIANT_STOCK, VARIANT_BATCHES, VARIANT_CORR)
# variant -> (account code prefixes it is available for, levels); None: any account
VARIANT_RULES = {
    VARIANT_COUNTERPARTIES: (("36", "37", "63", "68"), ["counterparty", "contract"]),
    VARIANT_STOCK: (("20", "22", "26", "28"), ["warehouse", "item"]),
    # as 1C: ОСВ по рахунку 281 за субконто «Номенклатура», «Партії»
    VARIANT_BATCHES: (("02", "20", "22", "26", "28"), ["item", "batch"]),
}
STOCK_REGISTER = "Stock"

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCOUNT = "Не вказано рахунок"
NO_CURRENCY = "Рахунок {0} не веде валютний облік"
NO_VARIANT = "Варіант «{0}» недоступний для рахунку {1}"
HEADER = "Оборотно-сальдова відомість по рахунку {0} за {1} – {2}"
NO_ACCESS = "Немає доступу до звіту «Оборотно-сальдова відомість по рахунку»"


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from beeone_app.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _allowed_organizations():
    """Organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see."""
    names = organizations_with_ledger(on_date or today())
    allowed = _allowed_organizations()
    return [name for name in names if allowed is None or name in allowed]


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "levels": [],
        "subconto_filters": None,
        "currency": None,
        "with_amount": 1,
        "with_quantity": 0,
        "by_corr": 0,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.get("currency") and not _keeps(filters.account, "currency_accounting"):
        frappe.throw(_(NO_CURRENCY).format(filters.account))


def _keeps(account, flag):
    """The account or one of its subaccounts keeps quantity/currency records."""
    return any(frappe.db.get_value("Ledger Account", code, flag) for code in _postable_accounts(account))


BALANCE_RESOURCES = bands.STAGE_RESOURCES


def get_report_structure(filters=None):
    """The tab «Структура»: the levels of the report (subaccounts, the subconto kinds, currency), by default those of
    the account; the resources are the balances and the turnover, Dr over Cr (also of the quantity and the currency)."""
    filters = frappe._dict(filters or {})
    account = filters.get("account")
    default = _as_list(filters.get("levels")) or (default_levels(account) if account else [LEVEL_SUBACCOUNTS])
    resources = structure.side_resources(BALANCE_RESOURCES)
    for suffix, label in (("qty", "Quantity"), ("cur", "Currency Amount")):
        resources += structure.side_resources(
            (f"{key}_{suffix}", f"{_(label)} {_(key_label)}") for key, key_label in BALANCE_RESOURCES
        )
    return structure.declare(
        [(LEVEL_SUBACCOUNTS, "Subaccounts"), *structure.subconto_dimensions(), (LEVEL_CURRENCY, "Currency"),
         structure.registrar_dimension()],
        default,
        resources,
        MAX_LEVELS + 3,
    )


def account_levels(account, levels):
    """The levels the account has: subaccounts of a group, its subconto kinds, currency of a currency account, and
    «Документ-реєстратор» (any account)."""
    kinds = {kind for code in _postable_accounts(account) for kind, _only in _account_kinds(code)}
    is_group = frappe.db.get_value("Ledger Account", account, "is_group")
    currency = _keeps(account, "currency_accounting")
    return [
        level
        for level in levels
        if level in kinds
        or (level == LEVEL_SUBACCOUNTS and is_group)
        or (level == LEVEL_CURRENCY and currency)
        or level == structure.REGISTRAR
    ]


def apply_structure(filters, settings, given):
    """The levels the user chose replace those of the variant; levels given in the filters stay."""
    if given:
        return filters
    levels = structure.chosen_levels(get_report_structure(filters), settings)
    levels = account_levels(filters.account, levels) if levels else None
    if levels:
        filters.levels = levels
    return filters


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    given = bool(_as_list(filters.get("levels")))
    if filters.get("account") and filters.get("with_quantity") in (None, ""):
        filters.with_quantity = int(_keeps(filters.account, "quantity_accounting"))
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    apply_variant(filters)
    settings = structure.settings_of(REPORT)
    apply_structure(filters, settings, given)
    structure.check_indicators(filters, int(filters.get("with_quantity") or 0), _with_currency(filters))
    columns, data = structure.stack(
        get_columns(filters), get_data(filters), get_report_structure(filters), settings, bold=False
    )
    return columns, data, get_header(filters)


def available_variants(account):
    """Variants of the report for the account: «За субконто» and «З кореспонденцією» always, the others by the account code."""
    code = str(account or "")
    return [
        variant
        for variant in VARIANTS
        if variant not in VARIANT_RULES or code.startswith(VARIANT_RULES[variant][0])
    ]


def apply_variant(filters):
    """Set the grouping, the quantity and the correspondence of the chosen variant (the main variant keeps the parameters)."""
    variant = filters.get("variant") or VARIANT_SUBCONTO
    if variant not in VARIANTS:
        frappe.throw(_(NO_VARIANT).format(variant, filters.account))
    if variant not in available_variants(filters.account):
        frappe.throw(_(NO_VARIANT).format(variant, filters.account))
    if variant == VARIANT_SUBCONTO:
        return
    if variant == VARIANT_CORR:
        filters.by_corr = 1
        return
    filters.levels = list(VARIANT_RULES[variant][1])
    if variant in (VARIANT_STOCK, VARIANT_BATCHES):
        filters.with_quantity = 1


def get_header(filters):
    """Lines above the report: the title with the account and the period, the organizations."""
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    return [
        _(HEADER).format(filters.get("account"), formatdate(filters.date_from, "dd.mm.yyyy"), formatdate(filters.date_to, "dd.mm.yyyy")),
        "{0}: {1}".format(_("Organizations"), ", ".join(organization_titles(_as_list(filters.organizations)))),
    ]


def _red_side(account):
    """The side of the balance opposite to the kind of the account: active - «cr», passive - «dr»."""
    kind = frappe.db.get_value("Ledger Account", account, "account_kind") if account else None
    return "cr" if kind == "active" else "dr" if kind == "passive" else None


def _with_currency(filters):
    return bool(filters.get("currency")) or LEVEL_CURRENCY in _as_list(filters.get("levels"))


def _by_corr(filters):
    """«Кореспонденція»: the turnover with the other accounts is an amount, it goes with «Сума»."""
    return bool(int(filters.get("by_corr") or 0)) and structure.with_amount(filters)


def get_columns(filters=None):
    """As in 1C: the bands of the balances and the turnover over «Дебет» | «Кредит» (`bands`); the quantity and the
    currency amount under the same bands as «Кількість Дт» | «Кількість Кт». «Сума» off: no amount columns and no
    correspondence (its turnover is an amount)."""
    filters = filters or {}
    columns = [{"fieldname": "group_value", "label": _("Subconto / Subaccount"), "fieldtype": "Data", "width": 320}]
    if structure.with_amount(filters):
        columns += bands.side_columns(lambda key, side: f"{key}_{side}")
    if _by_corr(filters):
        columns.insert(1, {"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 200})
    extra = []
    if int(filters.get("with_quantity") or 0):
        extra.append(("qty", "Float", 3))
    if _with_currency(filters):
        extra.append(("cur", "Currency", 2))
    for suffix, fieldtype, precision in extra:
        columns += bands.side_columns(lambda key, side, suffix=suffix: f"{key}_{suffix}_{side}", suffix, fieldtype, precision, 130)
    return columns


def _as_list(value):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("["):
            return json.loads(value)
        return [part.strip() for part in value.split(",") if part.strip()]
    return [item.get("value") if isinstance(item, dict) else item for item in (value or [])]


def _subconto_filters(raw):
    """{kind: [values]} from the JSON text or the mapping of the parameter."""
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else {}
    result = {}
    for kind, values in (raw or {}).items():
        values = [values] if isinstance(values, str) else list(values or [])
        if values:
            result[kind] = values
    return result


def _account_kinds(account):
    """Subconto of the account in slot order: [(kind, turnover_only)]."""
    rows = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        fields=["subconto_kind", "turnover_only"],
        order_by="idx",
    )
    return [(row.subconto_kind, bool(row.turnover_only)) for row in rows][:MAX_LEVELS]


def _postable_accounts(account):
    """The account itself, or its subaccounts down to the leaves when it is a group."""
    result, queue = [], [account]
    while queue:
        code = queue.pop(0)
        children = frappe.get_all("Ledger Account", filters={"parent_account": code}, pluck="name", order_by="name")
        if children:
            queue.extend(children)
        else:
            result.append(code)
    return result


def default_levels(account):
    levels = []
    if frappe.db.get_value("Ledger Account", account, "is_group"):
        levels.append(LEVEL_SUBACCOUNTS)
    return levels + [kind for kind, _only in _account_kinds(account)]


def _groups(account, levels, kind_filters):
    """One aq.Group per postable account (the slots differ by account) and whether its balance is readable."""
    subconto_levels = [level for level in levels if level not in NOT_SUBCONTO]
    groups = []
    for code in _postable_accounts(account):
        kinds = [kind for kind, _only in _account_kinds(code)]
        only = {kind for kind, turnover_only in _account_kinds(code) if turnover_only}
        if any(kind not in kinds for kind in kind_filters):
            continue
        slots = [kinds.index(kind) if kind in kinds else None for kind in subconto_levels]
        flt_slots = [(kinds.index(kind), values) for kind, values in kind_filters.items()]
        slow = bool(only & (set(subconto_levels) | set(kind_filters)))
        # a dynamic subconto (a settlement document) is grouped with its DocType: documents of different kinds with
        # the same number are separate rows (T-2563)
        typed = [slot for slot, kind in zip(slots, subconto_levels) if slot is not None and _is_dynamic(kind)]
        groups.append((aq.Group([code], level_slots=slots, filters=flt_slots, slow=slow, typed=typed), slow))
    return groups


def _is_dynamic(kind):
    return bool(frappe.get_cached_value("Subconto Kind", kind, "is_dynamic")) if kind else False


def _plain(value):
    """The name of a level value (without the DocType of a typed one)."""
    return aq.split_typed(value)[1] if value else value


def _presenter():
    """present(kind, value): a document «… від …», a catalog by its title (`beeone_app.ledger.report.presentation`)."""
    from beeone_app.ledger.report.presentation import Presenter

    return Presenter()


def _split(net, precision=2):
    net = flt(net, precision)
    return (net, 0.0) if net > 0 else (0.0, -net)


MEASURES = (("", 2), ("_qty", 3), ("_cur", 2))  # column suffix, precision; in the order of the vectors
# the subconto kinds of a settlement document: an empty value is «<без документа>»
DOCUMENT_KINDS = ("settlement_document",)

# the levels that are not a subconto kind
NOT_SUBCONTO = (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY, structure.REGISTRAR)


def get_data(filters):
    account = filters.account
    # «Документ-реєстратор» is the innermost level (structure.registrar_last)
    levels = structure.registrar_last(_as_list(filters.levels) or default_levels(account))
    by_registrar = structure.REGISTRAR in levels
    kind_filters = _subconto_filters(filters.subconto_filters)
    organizations = _as_list(filters.organizations)
    currency = filters.currency or None
    with_quantity = bool(int(filters.get("with_quantity") or 0))
    with_currency = _with_currency(filters)
    by_currency = LEVEL_CURRENCY in levels
    by_corr = _by_corr(filters)
    # the indicators a row needs a value of to be shown: all of them, or those shown when «Сума» is off
    measures = (
        range(len(MEASURES))
        if structure.with_amount(filters)
        else [m for m, on in ((1, with_quantity), (2, with_currency)) if on]
    )
    subconto_levels = [level for level in levels if level not in NOT_SUBCONTO]
    n_levels = len(subconto_levels)
    begin, end = getdate(filters.date_from), add_days(getdate(filters.date_to), 1)
    # amounts of different currencies are not added: above the «Валюта» level the currency columns stay empty
    currency_depth = levels.index(LEVEL_CURRENCY) + 1 if by_currency and not currency else 0

    # cells: lowest-level key -> {"turnover": 6 sums, "opening": 3 nets, "closing": 3 nets, "balance": bool}
    cells = {}
    sources = {}  # lowest-level key -> {(account code, subconto values)} the key is read from (for the correspondence)

    def cell(key):
        return cells.setdefault(key, {"turnover": [0.0] * 6, "opening": [0.0] * 3, "closing": [0.0] * 3, "balance": False})

    def key_of(account_code, values, cur, reg=""):
        values, out = iter(values), []
        for level in levels:
            if level == LEVEL_SUBACCOUNTS:
                out.append(account_code)
            elif level == LEVEL_CURRENCY:
                out.append(cur)
            elif level == structure.REGISTRAR:
                out.append(reg)  # "": the balance before the period
            else:
                out.append(next(values))
        return tuple(out)

    moments = {}
    for group, slow in _groups(account, levels, kind_filters):
        args = dict(organizations=organizations, currency=currency, by_currency=by_currency, n_levels=n_levels)
        if by_registrar:
            # the turnovers by the documents: the entries of the period with their registrar
            turnover, found = structure.registrar_turnover([group], begin, end, **args)
            moments.update({k: v for k, v in found.items() if k not in moments or v < moments[k]})
            turnover = {(code, values, cur, reg): vec for (code, values, cur, reg), vec in turnover.items()}
        else:
            turnover = {(code, values, cur, ""): vec for (code, values, cur), vec in aq.acc_turnover(REGISTER, begin, end, [group], **args).items()}
        for (code, values, cur, reg), vec in turnover.items():
            key = key_of(code, values, cur, reg)
            sources.setdefault(key, set()).add((code, tuple(values)))
            item = cell(key)
            item["balance"] = item["balance"] or (by_registrar and not slow)
            row = item["turnover"]
            for i in range(6):
                row[i] += vec[i]
        if slow:
            continue
        for at, part in ((add_days(begin, -1), "opening"), (getdate(filters.date_to), "closing")):
            for (code, values, cur), res in aq.acc_balance(REGISTER, at, [group], **args).items():
                row = cell(key_of(code, values, cur))
                for i, name in enumerate(("amount", "quantity", "currency_amount")):
                    row[part][i] += res[name]
                row["balance"] = True

    present = _presenter()
    kinds_of_levels = [None if level in NOT_SUBCONTO else level for level in levels]
    for depth, kind in enumerate(kinds_of_levels):
        if kind:  # the titles of a level in one batch
            present.prefetch(kind, {key[depth] for key in cells if len(key) > depth})
    reg_titles = structure.registrar_titles({key[-1] for key in cells}) if by_registrar else {}
    reg_order = structure.registrar_order(moments)

    def shown(depth, value):
        if levels[depth] == structure.REGISTRAR:
            return reg_titles.get(value, value)
        return value if levels[depth] in (LEVEL_SUBACCOUNTS, LEVEL_CURRENCY) else present(kinds_of_levels[depth], value)

    def order(depth, value):
        if levels[depth] == structure.REGISTRAR:
            return reg_order(value)
        if levels[depth] == LEVEL_SUBACCOUNTS:
            return value
        return (shown(depth, value) or "").lower()

    # nodes: prefix -> {"sums": per measure [turnover dr, cr, opening dr, cr, closing dr, cr], "balance": bool}
    nodes = {}
    for key, item in cells.items():
        sums = []
        for m, (_suffix, precision) in enumerate(MEASURES):
            o_dr, o_cr = _split(item["opening"][m], precision)
            c_dr, c_cr = _split(item["closing"][m], precision)
            sums.append([item["turnover"][2 * m], item["turnover"][2 * m + 1], o_dr, o_cr, c_dr, c_cr])
        if not any(flt(v, MEASURES[m][1]) for m in measures for v in sums[m]):
            continue
        for depth in range(1, len(key) + 1):
            node = nodes.setdefault(key[:depth], {"sums": [[0.0] * 6 for _m in MEASURES], "balance": False})
            for m in range(3):
                for i, value in enumerate(sums[m]):
                    node["sums"][m][i] += value
            node["balance"] = node["balance"] or item["balance"]

    data = []

    def walk(prefix):
        children = sorted(
            (k for k in nodes if len(k) == len(prefix) + 1 and k[: len(prefix)] == prefix),
            key=lambda k: order(len(prefix), k[-1]),
        )
        lowest = len(prefix) + 1 == len(levels)
        if prefix and lowest and len(children) == 1 and not children[0][-1] and kinds_of_levels[len(prefix)]:
            # the only value of the lowest subconto is empty (a contract settled as a whole has no settlement
            # document): no row of its own, the row of the group is the lowest one (as in 1C)
            child, parent = children[0], data[-1]  # walk(prefix) runs right after the row of the prefix
            own = {key: parent.get(key) for key in ("object_kind", "object_value")}
            _annotate(parent, child)
            parent.update(own)
            if by_corr and not by_registrar:
                data.extend(corr_rows(child, len(prefix)))
            return
        for child in children:
            node = nodes[child]
            row = {"group_value": shown(len(child) - 1, child[-1]) or _empty_title(len(child) - 1), "indent": len(child) - 1}
            if levels[len(child) - 1] == structure.REGISTRAR:
                row.update(group_dimension=structure.REGISTRAR, registrar=child[-1])
            for m, (suffix, precision) in enumerate(MEASURES):
                if (m == 1 and not with_quantity) or (m == 2 and (not with_currency or len(child) < currency_depth)):
                    continue
                t_dr, t_cr, o_dr, o_cr, c_dr, c_cr = node["sums"][m]
                blank = lambda v: flt(v, precision) if node["balance"] else None  # noqa: E731
                row.update(
                    {
                        f"opening{suffix}_dr": blank(o_dr),
                        f"opening{suffix}_cr": blank(o_cr),
                        f"turnover{suffix}_dr": flt(t_dr, precision),
                        f"turnover{suffix}_cr": flt(t_cr, precision),
                        f"closing{suffix}_dr": blank(c_dr),
                        f"closing{suffix}_cr": blank(c_cr),
                    }
                )
            _annotate(row, child)
            data.append(row)
            if len(child) < len(levels):
                walk(child)
            elif by_corr and not by_registrar:  # the correspondence is of the groups, not of the documents
                data.extend(corr_rows(child, len(child)))

    def _empty_title(depth):
        """The row of an empty subconto value among filled ones: «<без документа>», «<не заповнено>»."""
        kind = kinds_of_levels[depth]
        if not kind:
            return ""
        return _("<без документа>") if kind in DOCUMENT_KINDS else _("<не заповнено>")

    def _annotate(row, key):
        """Red side, object link and the drill-down data of the card (the lowest level) of a row."""
        depth = len(key) - 1
        code = next((v for level, v in zip(levels, key) if level == LEVEL_SUBACCOUNTS), account)
        row["red_side"] = _red_side(code)
        kind = kinds_of_levels[depth]
        if kind:
            row["object_kind"] = kind
            row["object_value"] = key[-1]  # typed for a dynamic kind: drill_object reads its DocType
        # the drill-down menu of any row: the account and the subconto values of the row's path
        row["menu_account"] = code
        row["menu_subconto"] = {
            level_kind: _plain(key[i]) for i, level_kind in enumerate(kinds_of_levels[: len(key)]) if level_kind and key[i]
        }
        row["menu_currency"] = next((v for level, v in zip(levels, key) if level == LEVEL_CURRENCY), None) or currency
        if len(key) == len(levels):
            row["drill_account"] = code
            row["drill_subconto"] = row["menu_subconto"]
            row["drill_currency"] = row["menu_currency"]

    def corr_rows(key, indent):
        """Turnover of the group in the correspondence with other accounts: Dr of the account against the Cr of the corr., and back."""
        totals = {}
        cur = next((v for level, v in zip(levels, key) if level == LEVEL_CURRENCY), None)
        for code, values in sorted(sources.get(key, ())):
            kinds = [kind for kind, _only in _account_kinds(code)]
            slot_filters = [(kinds.index(kind), [_plain(value)]) for kind, value in zip(subconto_levels, values)]
            slot_filters += [(kinds.index(kind), vals) for kind, vals in kind_filters.items()]
            group = aq.Group([code], filters=slot_filters)
            result = aq.acc_corr_turnover(
                REGISTER, begin, end, [group], organizations=organizations, currency=cur if by_currency else currency
            )
            for (_own, corr), vec in result.items():
                total = totals.setdefault(corr, [0.0, 0.0])
                total[0] += vec[0]
                total[1] += vec[1]
        rows = []
        for corr in sorted(totals):
            dr, cr = flt(totals[corr][0]), flt(totals[corr][1])
            if not dr and not cr:
                continue
            title = frappe.db.get_value("Ledger Account", corr, "account_name") if corr else None
            rows.append(
                {
                    "group_value": "",
                    "corr_account": f"{corr} {title}" if title else corr,
                    "corr_code": corr,
                    "drill_account": sorted(sources.get(key, ()))[0][0] if len(sources.get(key, ())) == 1 else account,
                    "turnover_dr": dr,
                    "turnover_cr": cr,
                    "indent": indent,
                }
            )
        return rows

    if levels:
        walk(())
    if by_registrar:
        data = structure.finish_registrars(data, MEASURES, "group_value")
    return data


@frappe.whitelist()
def drill_corr(filters, account, corr_account, side="dr"):
    """Filters of «Ledger Journal» for a correspondence row: ``side`` is the side of ``account`` (dr: Dr account / Cr corr.)."""
    check_access()
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    own, other = (account, corr_account) if side == "dr" else (corr_account, account)
    return {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organizations": _as_list(filters.organizations),
        "account_dr": own,
        "account_cr": other,
    }


@frappe.whitelist()
def drill_card(filters, drill_account, drill_subconto=None, drill_currency=None):
    """Filters of «Ledger Account Card» for a lowest-level row: the account, the period and every subconto value of the row."""
    check_access()
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    values = json.loads(drill_subconto) if isinstance(drill_subconto, str) else (drill_subconto or {})
    selected = _subconto_filters(filters.get("subconto_filters"))
    selected.update({kind: [value] for kind, value in values.items()})
    return {
        "date_from": str(getdate(filters.date_from)),
        "date_to": str(getdate(filters.date_to)),
        "organization": (_as_list(filters.organizations) or [None])[0],
        "account": drill_account,
        "subconto_filters": json.dumps(selected, ensure_ascii=False),
        "currency": drill_currency or filters.get("currency") or None,
    }


@frappe.whitelist()
def drill_menu(filters, account, subconto=None, currency=None):
    """The menu of a row as in 1C: [{report, label, filters}] — the card, the analysis and the turnover of the account
    with the period, the organization and the subconto values of the row."""
    card = drill_card(filters, account, subconto, currency)
    many = {
        "date_from": card["date_from"],
        "date_to": card["date_to"],
        "organizations": _as_list(frappe._dict(json.loads(filters) if isinstance(filters, str) else filters).organizations)
        or [card["organization"]],
        "account": account,
        "subconto_filters": card["subconto_filters"],
        "currency": card["currency"],
    }
    return [
        {"report": "Ledger Account Card", "label": _("Картка рахунку {0}").format(account), "filters": {**card, "side": "both"}},
        {"report": "Ledger Account Analysis", "label": _("Аналіз рахунку {0}").format(account), "filters": many},
        {"report": "Ledger Account Turnover", "label": _("Обороти рахунку {0} по місяцях").format(account),
            "filters": {**many, "period_step": "Місяць"}},
        {"report": "Ledger Account Turnover", "label": _("Обороти рахунку {0} по днях").format(account),
            "filters": {**many, "period_step": "День"}},
    ]


@frappe.whitelist()
def drill_object(kind, value):
    """The card of a subconto value: its DocType and name."""
    check_access()
    typed_doctype, value = aq.split_typed(value)
    doctype = typed_doctype or frappe.db.get_value("Subconto Kind", kind, "reference_doctype")
    if not doctype or not frappe.has_permission(doctype, "read", value):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    return {"doctype": doctype, "name": value}


def _balance_of(rows, side_dr, side_cr):
    return flt(sum(flt(r.get(side_dr)) - flt(r.get(side_cr)) for r in rows), 2)


@frappe.whitelist()
def check_correctness(filters):
    """Checks of the report: the expanded closing balance and the turnovers against the trial balance,
    every row (closing = opening + Dr - Cr) and the quantity of the stock accounts against the stock register."""
    from beeone_app.ledger.report.ledger_trial_balance import ledger_trial_balance as osv

    check_access()
    filters = frappe._dict(json.loads(filters) if isinstance(filters, str) else filters)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    apply_variant(filters)
    filters.by_corr = 0
    filters.with_amount = 1  # the checks compare the amounts
    levels = _as_list(filters.levels) or default_levels(filters.account)
    if {"warehouse", "item"} <= set(levels):
        filters.with_quantity = 1
    data = get_data(filters)
    lowest = [row for row in data if row.get("drill_account")]
    top = [row for row in data if not row.get("indent")]

    osv_rows = osv.data(
        frappe._dict(
            date_from=filters.date_from, date_to=filters.date_to, organizations=_as_list(filters.organizations),
            detail_level="Рахунки", expanded_balance=0, off_balance=0, by_currency=0, with_quantity=0,
            accounts=[filters.account], hide_empty=0, department=None,
        )
    )
    osv_row = next((row for row in osv_rows if not row.get("indent") and not row.get("bold")), {})
    result = {
        "closing": _balance_of(lowest, "closing_dr", "closing_cr"),
        "osv_closing": flt(flt(osv_row.get("closing_dr")) - flt(osv_row.get("closing_cr")), 2),
        "turnover_dr": flt(sum(flt(r.get("turnover_dr")) for r in top), 2),
        "turnover_cr": flt(sum(flt(r.get("turnover_cr")) for r in top), 2),
        "osv_turnover_dr": flt(osv_row.get("turnover_dr"), 2),
        "osv_turnover_cr": flt(osv_row.get("turnover_cr"), 2),
    }
    result["bad_rows"] = [
        row["group_value"]
        for row in data
        if row.get("closing_dr") is not None
        and abs(
            (flt(row["closing_dr"]) - flt(row["closing_cr"]))
            - (flt(row["opening_dr"]) - flt(row["opening_cr"]) + flt(row["turnover_dr"]) - flt(row["turnover_cr"]))
        )
        > 0.005
    ]
    if {"warehouse", "item"} <= set(levels) and levels.index("warehouse") < levels.index("item"):
        result["stock_differences"] = _stock_differences(filters, levels, lowest)
    return result


def _stock_differences(filters, levels, lowest):
    """Warehouse-item pairs where the quantity of the report differs from the stock register on the closing date."""
    organizations = _as_list(filters.organizations)
    where = ["posting_date <= %s"]
    values = [getdate(filters.date_to)]
    if organizations:
        where.append("organization IN ({0})".format(", ".join(["%s"] * len(organizations))))
        values += organizations
    register = {}
    for warehouse, item, qty in _stock_rows(where, values):
        register[(warehouse, item)] = flt(qty, 3)
    ledger = {}
    for row in lowest:
        if row.get("closing_qty_dr") is not None:
            sub = row["drill_subconto"]
            ledger[(sub.get("warehouse"), sub.get("item"))] = flt(flt(row["closing_qty_dr"]) - flt(row["closing_qty_cr"]), 3)
    return [
        {"warehouse": key[0], "item": key[1], "report": ledger.get(key, 0.0), "register": register.get(key, 0.0)}
        for key in sorted(set(ledger) | set(register), key=lambda k: (k[0] or "", k[1] or ""))
        if abs(ledger.get(key, 0.0) - register.get(key, 0.0)) > 0.0005
    ]


def _stock_rows(where, values):
    from beeone_app.inventory.stock_queries import _sum_by

    return _sum_by(STOCK_REGISTER, ["warehouse", "item"], where, values)
