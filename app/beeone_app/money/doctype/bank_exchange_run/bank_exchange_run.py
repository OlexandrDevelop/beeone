# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Exchange Run: technical DocType with the parameters of one bank exchange run (GRO-009). Not posted, no register movements.

Validation and choice limits of the parameters (mode, organization, bank account, format, rule,
period, flags, permissions) are implemented here according to docs/гроші/обмін-з-банком.md (GRO-282).
"""

import frappe
from frappe.model.document import Document
from frappe.utils import getdate, today

from beeone_app.money.doctype.bank_exchange_run import bank_exchange_run_form  # noqa: F401

RUN_ROLES = {"Бухгалтер-обліковець", "Керівник", "System Manager"}


def check_run_permission(user=None):
    """Бухгалтер-обліковець, Керівник — запуск і налаштування; Касир — PermissionError."""
    user = user or frappe.session.user
    if user == "Administrator":
        return
    roles = set(frappe.get_roles(user))
    if not (roles & RUN_ROLES):
        frappe.throw("Немає прав на запуск обміну з банком", exc=frappe.PermissionError)


def ensure_exchange_log_permissions():
    """Ensure Exchange Log has Custom DocPerm granting read to Бухгалтер-обліковець and System Manager."""
    if not frappe.db.exists("DocType", "Exchange Log"):
        return

    wanted = [
        {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1, "report": 1, "export": 1},
        {"role": "Бухгалтер-обліковець", "read": 1, "report": 1, "export": 1},
    ]
    for perm in wanted:
        if not frappe.db.exists("Role", perm["role"]):
            continue
        filters = {"parent": "Exchange Log", "role": perm["role"], "permlevel": 0}
        name = frappe.db.get_value("Custom DocPerm", filters)
        values = {k: v for k, v in perm.items() if k != "role"}
        if name:
            frappe.db.set_value("Custom DocPerm", name, values)
        else:
            frappe.get_doc({
                "doctype": "Custom DocPerm",
                "parent": "Exchange Log",
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": perm["role"],
                "permlevel": 0,
                **values,
            }).insert(ignore_permissions=True)
    frappe.clear_cache(doctype="Exchange Log")


def has_permission_exchange_log(doc=None, ptype="read", user=None, **kwargs):
    """Permission hook for Exchange Log: System Manager and Бухгалтер-обліковець can read."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    roles = set(frappe.get_roles(user))
    if ptype in ("read", "select"):
        if roles & {"System Manager", "Бухгалтер-обліковець"}:
            return True
        return False
    return bool(roles & {"System Manager"})


def on_doctype_update():
    ensure_exchange_log_permissions()


class BankExchangeRun(Document):
    def validate(self):
        check_run_permission()
        self.check_organization()
        self.check_bank_account()
        self.check_exchange_rule()
        self.check_statement_format()
        self.check_mode()
        self.check_statement_file()
        self.check_period()
        self.check_auto_post()
        self.check_create_counterparties()

    @frappe.whitelist()
    def run(self):
        self.validate()
        if self.mode == "export_payments":
            from beeone_app.money.bank_exchange.export_payments import run_export

            result = run_export(self.name)
            self.exchange_log = result.get("log")
            return result
        if self.mode != "import_statement":
            return {}
        from beeone_app.money.bank_exchange.import_pipeline import orchestrate

        result = orchestrate(self)
        self.exchange_log = result.get("log")
        return result

    def check_organization(self):
        if not self.organization:
            frappe.throw("Не заповнено поле «Організація»", frappe.MandatoryError)
        if frappe.session.user != "Administrator":
            from beeone_app.money.doctype.cash_payment.cash_payment_form import allowed_values

            allowed = allowed_values("Organization")
            if allowed is not None and self.organization not in allowed:
                frappe.throw(f"Немає доступу до організації «{self.organization}»", exc=frappe.PermissionError)
            if not frappe.has_permission("Organization", "read", self.organization):
                frappe.throw(f"Немає доступу до організації «{self.organization}»", exc=frappe.PermissionError)

    def check_bank_account(self):
        if not self.bank_account:
            frappe.throw("Не заповнено поле «Банківський рахунок»", frappe.MandatoryError)
        from beeone_app.money.bank_exchange.settings import _options

        acc = frappe.db.get_value("Bank Account", self.bank_account, ["owner", "is_closed"], as_dict=True)
        if not acc:
            frappe.throw("Для рахунку не налаштовано обмін з банком")
        if self.organization and acc.owner != self.organization:
            frappe.throw("Для рахунку не налаштовано обмін з банком")
        if acc.is_closed:
            frappe.throw("Для рахунку не налаштовано обмін з банком")

        rows = frappe.get_all(
            "Exchange Rule",
            filters={"handler": "bank_exchange"},
            fields=["name", "options"],
        )
        has_rule = any(_options(r).get("bank_account") == self.bank_account for r in rows)
        if not has_rule:
            frappe.throw("Для рахунку не налаштовано обмін з банком")

    def check_exchange_rule(self):
        if not self.exchange_rule:
            frappe.throw("Не заповнено поле «Правило обміну»", frappe.MandatoryError)
        from beeone_app.money.bank_exchange.settings import _options

        rule = frappe.db.get_value("Exchange Rule", self.exchange_rule, ["name", "enabled", "options"], as_dict=True)
        if not rule:
            frappe.throw("Правило не відповідає рахунку")
        opts = _options(rule)
        rule_account = opts.get("bank_account")
        if not rule_account or (self.bank_account and rule_account != self.bank_account):
            frappe.throw("Правило не відповідає рахунку")
        if not rule.enabled:
            frappe.throw("Правило обміну вимкнено")

    def check_statement_format(self):
        if not self.statement_format:
            frappe.throw("Не заповнено поле «Формат»", frappe.MandatoryError)
        from frappe.beeone.exchange import handlers
        from beeone_app.money.bank_exchange.settings import _options

        registered = handlers()
        if self.statement_format not in registered:
            frappe.throw(f"Формат {self.statement_format} не підтримується правилом обміну")

        if self.exchange_rule:
            opts = _options(self.exchange_rule)
            rule_fmt = opts.get("statement_format")
            if rule_fmt and rule_fmt != self.statement_format:
                frappe.throw(f"Формат {self.statement_format} не підтримується правилом обміну")

    def check_mode(self):
        if not self.mode:
            frappe.throw("Не заповнено поле «Режим»", frappe.MandatoryError)
        from .bank_exchange_run_form import is_api_format

        if self.mode == "export_payments":
            if self.statement_format == "monobank":
                frappe.throw("Монобанк API не підтримує платежі")
            if self.statement_format and self.statement_format not in ("ibank2", "privat24", "generic"):
                frappe.throw(f"Режим вивантаження платежів не підтримується для формату {self.statement_format}")
        elif self.mode == "refresh_status":
            if self.statement_format and not is_api_format(self.statement_format):
                frappe.throw("Оновлення статусів доступне лише для API-форматів")

    def check_statement_file(self):
        from .bank_exchange_run_form import is_api_format

        if self.mode == "import_statement" and not is_api_format(self.statement_format):
            if not self.statement_file:
                frappe.throw("Не вибрано файл виписки")

    def check_period(self):
        from .bank_exchange_run_form import is_api_format
        from beeone_app.money.data.bank_exchange_formats import create_bank_exchange_formats, get_format

        if self.mode != "export_payments" and is_api_format(self.statement_format):
            create_bank_exchange_formats()
            if not self.period_from:
                frappe.throw("Не заповнено поле «Період з»", frappe.MandatoryError)
            if not self.period_to:
                frappe.throw("Не заповнено поле «Період по»", frappe.MandatoryError)

            start = getdate(self.period_from)
            end = getdate(self.period_to)

            if start > end:
                frappe.throw("Початок періоду пізніший за кінець")

            curr_today = getdate(today())
            if start > curr_today or end > curr_today:
                frappe.throw("Період не може бути в майбутньому")

            try:
                fmt_info = get_format(self.statement_format)
                max_days = fmt_info.get("period_max_days")
            except KeyError:
                max_days = None

            if max_days:
                period_days = (end - start).days + 1
                if period_days > max_days:
                    frappe.throw("Період перевищує допустимий для банку")

    def check_auto_post(self):
        if self.auto_post:
            user = frappe.session.user
            if user == "Administrator":
                return
            roles = set(frappe.get_roles(user))
            if "Проводити документи гроші" in roles:
                return
            can_submit = (
                frappe.has_permission("Bank Receipt", "submit", user=user)
                and frappe.has_permission("Bank Payment", "submit", user=user)
            )
            if not can_submit:
                frappe.throw("Немає права проводити документи")

    def check_create_counterparties(self):
        if self.create_counterparties:
            user = frappe.session.user
            if user == "Administrator":
                return
            roles = set(frappe.get_roles(user))
            if "Створення контрагентів" in roles or "Право на створення контрагентів" in roles:
                return
            if not frappe.has_permission("Counterparty", "create", user=user):
                frappe.throw("Немає права створювати контрагентів")
