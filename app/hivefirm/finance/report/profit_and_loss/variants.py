"""Report variants of Profit And Loss (FIN-366):
- «За напрямами»: business_line → group → item (default)
- «За статтями»: group → item (no outer grouping)
- «За підрозділами»: department → group → item; empty department → «Без підрозділу»
- «Динаміка за місяцями»: group → item × month (month columns, total «Всього»)
"""

import frappe
from frappe import _
from frappe.utils import flt

from hivefirm.finance.report.profit_and_loss.calc import calculate_periods, period_parts

BY_BUSINESS_LINES = "За напрямами"
BY_ITEMS = "За статтями"
BY_DEPARTMENTS = "За підрозділами"
DYNAMICS_BY_MONTHS = "Динаміка за місяцями"
VARIANTS = (BY_BUSINESS_LINES, BY_ITEMS, BY_DEPARTMENTS, DYNAMICS_BY_MONTHS)
DEFAULT_VARIANT = BY_BUSINESS_LINES

NO_DEPARTMENT = "Без підрозділу"
FINANCIAL_RESULT = "Фінансовий результат"
AMOUNT_PRECISION = 2
PERCENT_PRECISION = 1


def resolve_outer_group(filters):
    """Determine the outer grouping: 'business_line', 'department', or None."""
    explicit = filters.get("outer_group") or filters.get("group_by")
    if explicit:
        explicit = str(explicit).strip().lower()
        if explicit in ("department", "підрозділ", "business unit"):
            return "department"
        if explicit in ("business_line", "напрям", "напрям діяльності"):
            return "business_line"
        if explicit in ("none", "items", "статті", "без групування", "без зовнішнього групування", ""):
            return None

    variant = filters.get("variant") or DEFAULT_VARIANT
    if variant == BY_BUSINESS_LINES:
        return "business_line"
    elif variant == BY_DEPARTMENTS:
        return "department"
    elif variant in (BY_ITEMS, DYNAMICS_BY_MONTHS):
        return None
    return "business_line"


def apply(filters):
    """Preset and normalize `filters` (a frappe._dict) by chosen variant and saved settings."""
    variant_name = filters.get("report_variant") or filters.get("saved_variant")
    if variant_name:
        try:
            from frappe.beeone import report_variants

            loaded = report_variants.get_variant("Profit And Loss", title=variant_name)
            if loaded and loaded.get("settings"):
                settings = loaded["settings"]
                for k, v in (settings.get("filters") or {}).items():
                    filters.setdefault(k, v)
                if settings.get("group_by"):
                    filters.setdefault("group_by", settings["group_by"])
        except Exception:
            pass

    variant = filters.get("variant") or DEFAULT_VARIANT
    if variant == DYNAMICS_BY_MONTHS:
        filters.periodicity = "month"

    validate_filters(filters)
    return filters


def validate_filters(filters):
    """Reject invalid combinations for variants."""
    variant = filters.get("variant") or DEFAULT_VARIANT
    source = filters.get("source")
    outer = resolve_outer_group(filters)
    if source == FINANCIAL_RESULT:
        if variant == BY_DEPARTMENTS or outer == "department":
            frappe.throw(_("Фінансовий результат не містить підрозділів"))


def save_variant(title, settings, user=None, is_default=False, is_shared=False):
    """Save user variant via platform `report_variants`."""
    from frappe.beeone import report_variants

    return report_variants.save_variant(
        "Profit And Loss", title, settings, user=user, is_default=is_default, is_shared=is_shared
    )


def get_variant(title=None, name=None, user=None):
    """Get saved user variant via platform `report_variants`."""
    from frappe.beeone import report_variants

    return report_variants.get_variant("Profit And Loss", title=title, name=name, user=user)


def get_columns(filters):
    """Columns for the chosen variant."""
    variant = filters.get("variant")
    if variant == DYNAMICS_BY_MONTHS:
        columns = [{"fieldname": "row_label", "label": _("Стаття"), "fieldtype": "Data", "width": 260}]
        for key, label, _from, _to in period_parts(filters):
            columns.append(
                {"fieldname": f"period_{key}", "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130}
            )
        columns.append(
            {"fieldname": "total", "label": _("Всього"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140}
        )
        return columns

    columns = [{"fieldname": "row_label", "label": _("Стаття"), "fieldtype": "Data", "width": 260}]
    for key, label, _from, _to in period_parts(filters):
        columns += [
            {"fieldname": f"period_{key}", "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130},
            {"fieldname": f"share_{key}", "label": f"{label}, %", "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 100},
            {"fieldname": f"margin_{key}", "label": f"{label}, {_('рентабельність')} %", "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 100},
        ]
    columns += [
        {"fieldname": "total", "label": _("Всього"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "amount", "label": _("Сума"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "share", "label": _("% від доходів"), "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 120},
        {"fieldname": "gross_profit", "label": _("Валовий прибуток"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "net_result", "label": _("Чистий результат"), "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "margin", "label": _("Рентабельність, %"), "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 110},
    ]
    return columns


def _merge_items(items):
    merged = {}
    for i in items:
        key = (i["group"], i["item"])
        if key in merged:
            merged[key]["amount"] = flt(merged[key]["amount"] + i["amount"], AMOUNT_PRECISION)
        else:
            merged[key] = dict(i)
    return list(merged.values())


def build_rows(lines, filters=None):
    """Build row structures according to the variant's grouping."""
    from hivefirm.finance.report.profit_and_loss.layout import build_block

    filters = filters or {}
    outer = resolve_outer_group(filters)

    if outer is None:
        all_items = []
        for line in lines.values():
            all_items += line.get("items", [])
        return build_block(_merge_items(all_items), indent=0)

    rows, everything = [], []
    if outer == "department":
        for dept, line in lines.items():
            dept_val = line.get("department") or dept or None
            rows.append({
                "row_label": line["title"],
                "indent": 0,
                "department": dept_val,
                "business_line": dept_val,
                "is_line_row": 1,
                "bold": 1,
            })
            rows += [
                dict(r, department=dept_val, business_line=dept_val)
                for r in build_block(line["items"], indent=1)
            ]
            everything += line["items"]
    else:  # business_line
        for business_line, line in lines.items():
            rows.append({
                "row_label": line["title"],
                "indent": 0,
                "business_line": business_line,
                "is_line_row": 1,
                "bold": 1,
            })
            rows += [
                dict(r, business_line=business_line)
                for r in build_block(line["items"], indent=1)
            ]
            everything += line["items"]

    rows.append({"row_label": _("Усього"), "indent": 0, "is_line_row": 1, "bold": 1})
    rows += build_block(_merge_items(everything), indent=1)
    return rows


def build_data(filters):
    """Rows of the whole range with period columns beside for the chosen variant."""
    from hivefirm.finance.report.profit_and_loss.columns import apply_indicators, row_key

    apply(filters)
    per_period = {
        key: apply_indicators(build_rows(lines, filters))
        for key, lines in calculate_periods(filters).items()
    }
    data = [dict(row, total=row.get("amount")) for row in per_period.pop("total", [])]
    index = {row_key(row): row for row in data}
    period_keys = [key for key, _label, _from, _to in period_parts(filters)]

    for key, rows in per_period.items():
        for row in rows:
            target = index.get(row_key(row))
            if target is None:
                target = index[row_key(row)] = dict(row_label=row["row_label"], indent=row.get("indent"))
                data.append(target)
            target[f"period_{key}"] = row.get("amount")
            target[f"share_{key}"] = row.get("share")
            target[f"margin_{key}"] = row.get("margin")
            if row.get("negative"):
                target[f"negative_{key}"] = 1

    for row in data:
        for pkey in period_keys:
            if f"period_{pkey}" not in row:
                row[f"period_{pkey}"] = 0.0

    return data
