# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""
Реєстр серверних обробників поведінки полів форми BeeOne (FND-004).

Усі обробники («Заповнення», «При зміні», підсумки) пишуться один раз
на сервері в Python, працюють у формі без окремого JS і перевіряються тестами.

Приклад використання у модулі (наприклад, `beeone_app/sales/doctype/sales_order/sales_order_form.py`):

```python
from beeone_app.core.forms import on_change, on_create, on_copy, totals, confirm

@on_create("Sales Order")
def on_create_sales_order(doc):
    doc.status = "Draft"
    doc.currency = "UAH"

@on_copy("Sales Order")
def on_copy_sales_order(doc, source):
    doc.posted = 0
    doc.status = "Draft"

@on_change("Sales Order", "customer")
def on_change_customer(doc, row=None):
    if doc.customer:
        # Можна запитати підтвердження у користувача
        confirm("Перезаповнити ціни за новим договором?", key="refill_prices")
        doc.price_list = "Standard Sales"

@on_change("Sales Order", "items.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        row.amount = (row.qty or 0) * (row.rate or 0)

@totals("Sales Order")
def calc_sales_order_totals(doc):
    total = sum((row.amount or 0) for row in (doc.items or []))
    doc.total_amount = total
```
"""

import functools
import importlib
from pathlib import Path
import sys

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

_CONFIRMED_CONTEXT = None


class NeedConfirmation(frappe.ValidationError if frappe else Exception):
    """Виняток, що сигналізує про необхідність підтвердження дії користувачем."""

    def __init__(self, text: str, key: str = None):
        super().__init__(text)
        self.text = text
        self.message = text
        self.key = key or "confirm"


def confirm(text: str, key: str = None):
    """Обробник може викликати confirm(text, key), щоб попросити підтвердження користувача.

    Якщо даний key не передано у confirmed, кидає NeedConfirmation.
    """
    key = key or "confirm"
    confirmed_keys = []
    if _CONFIRMED_CONTEXT is not None:
        confirmed_keys = _CONFIRMED_CONTEXT

    if key not in confirmed_keys:
        raise NeedConfirmation(text=text, key=key)


class FormHandlerRegistry:
    """Реєстр обробників on_create, on_copy, on_change, totals для DocTypes."""

    def __init__(self):
        self._on_create = {}  # {doctype: [fn, ...]}
        self._on_copy = {}    # {doctype: [fn, ...]}
        self._on_change = {}  # {doctype: {fieldname_or_col: [fn, ...]}}
        self._totals = {}     # {doctype: [fn, ...]}
        self._initialized = False
        self._app_of = {}     # {fn: app} handlers of other apps (hook `beeone_form_modules`)
        self._importing = None  # the app whose module is being imported

    def _tag(self, fn):
        if self._importing:
            self._app_of[fn] = self._importing

    def register_on_create(self, doctype: str, fn):
        self._tag(fn)
        self._on_create.setdefault(doctype, []).append(fn)

    def register_on_copy(self, doctype: str, fn):
        self._tag(fn)
        self._on_copy.setdefault(doctype, []).append(fn)

    def register_on_change(self, doctype: str, fieldname: str, fn):
        self._tag(fn)
        doc_changes = self._on_change.setdefault(doctype, {})
        doc_changes.setdefault(fieldname, []).append(fn)

    def register_totals(self, doctype: str, fn):
        self._tag(fn)
        self._totals.setdefault(doctype, []).append(fn)

    def _for_site(self, handlers) -> list:
        """The handlers of the site: those of another app only when the app is installed on the site (the registry is
        shared by all the sites of the process)."""
        if not self._app_of:
            return list(handlers)
        try:
            installed = set(frappe.get_installed_apps())
        except Exception:
            return [fn for fn in handlers if fn not in self._app_of]
        return [fn for fn in handlers if self._app_of.get(fn, None) in (None, *installed)]

    def get_on_create(self, doctype: str) -> list:
        self.ensure_initialized()
        return self._for_site(self._on_create.get(doctype, []))

    def get_on_copy(self, doctype: str) -> list:
        self.ensure_initialized()
        return self._for_site(self._on_copy.get(doctype, []))

    def get_on_change(self, doctype: str, fieldname: str) -> list:
        self.ensure_initialized()
        handlers = self._for_site(self._on_change.get(doctype, {}).get(fieldname, []))
        return handlers

    def get_totals(self, doctype: str) -> list:
        self.ensure_initialized()
        return self._for_site(self._totals.get(doctype, []))

    def get_on_change_fields(self, doctype: str) -> list:
        """Keys of the «При зміні» handlers of a DocType ('qty' or 'items.qty')."""
        self.ensure_initialized()
        return sorted(self._on_change.get(doctype, {}))

    def get_doctypes_with_handlers(self) -> set:
        self.ensure_initialized()
        dts = set(self._on_create.keys()) | set(self._on_copy.keys()) | set(self._on_change.keys()) | set(self._totals.keys())
        return dts

    def import_app_modules(self):
        """Modules of other apps (e.g. a client app) listed in the hook `beeone_form_modules` of the site; each is imported
        once per process, its handlers are tagged with its app and run only on the sites with that app."""
        try:
            modules = frappe.get_hooks(FORM_MODULES_HOOK) or [] if getattr(frappe.local, "site", None) else []
        except Exception:
            modules = []
        for name in modules:
            if name in sys.modules:
                continue
            self._importing = name.split(".")[0]
            try:
                importlib.import_module(name)
            except Exception:
                frappe.log_error(title=f"{FORM_MODULES_HOOK}: {name}")
            finally:
                self._importing = None

    def ensure_initialized(self):
        """Лінива ініціалізація та пошук *_form.py по всіх модулях застосунку; потім модулі інших застосунків сайту."""
        self._init_own()
        self.import_app_modules()

    def _init_own(self):
        if self._initialized:
            return
        self._initialized = True

        app_name = "beeone_app"
        try:
            if frappe and hasattr(frappe, "get_app_path"):
                app_path = Path(frappe.get_app_path(app_name))
            else:
                app_path = Path(__file__).resolve().parent.parent

            for form_file in app_path.glob("**/doctype/*/*_form.py"):
                rel_parts = form_file.relative_to(app_path).parts
                mod_parts = [app_name] + [p[:-3] if p.endswith(".py") else p for p in rel_parts]
                import_name = ".".join(mod_parts)
                try:
                    if import_name not in sys.modules:
                        importlib.import_module(import_name)
                except Exception:
                    continue
        except Exception:
            pass
        # the shared head chain (organization / counterparty / contract -> price requisites) of the documents without own rules
        try:
            importlib.import_module("beeone_app.core.head_defaults")
        except Exception:
            pass
        # the unit of a row in the documents without own rules: after the forms, which go first
        try:
            importlib.import_module("beeone_app.products.units_form")
        except Exception:
            frappe.log_error(title="beeone_app.products.units_form")


# hook of hooks.py: modules of other apps with @on_change / @totals … handlers, run after those of BeeOne
FORM_MODULES_HOOK = "beeone_form_modules"

registry = FormHandlerRegistry()


def on_create(doctype: str):
    """Декоратор обробника заповнення нового документа: fn(doc)."""
    def decorator(fn):
        registry.register_on_create(doctype, fn)
        return fn
    return decorator


def on_copy(doctype: str):
    """Декоратор обробника копіювання документа: fn(doc, source)."""
    def decorator(fn):
        registry.register_on_copy(doctype, fn)
        return fn
    return decorator


def on_change(doctype: str, fieldname: str):
    """Декоратор обробника зміни поля шапки або ТЧ ('items.qty' або 'qty'): fn(doc, row=None)."""
    def decorator(fn):
        registry.register_on_change(doctype, fieldname, fn)
        return fn
    return decorator


def totals(doctype: str):
    """Декоратор перерахунку підсумків документа: fn(doc)."""
    def decorator(fn):
        registry.register_totals(doctype, fn)
        return fn
    return decorator


def get_doctypes_with_handlers():
    """Повертає список / множину DocType, які мають зареєстровані обробники."""
    return list(registry.get_doctypes_with_handlers())


def boot_session(bootinfo):
    """Додає список DocType з обробниками до bootinfo для завантаження на клієнті."""
    if bootinfo is not None:
        dts = get_doctypes_with_handlers()
        if hasattr(bootinfo, "__setitem__"):
            bootinfo["beeone_forms"] = dts
            bootinfo["beeone_form_doctypes"] = dts
            bootinfo["beeone_form_fields"] = {dt: registry.get_on_change_fields(dt) for dt in dts}
            from beeone_app.core.choice import get_choice_fields
            bootinfo["beeone_choices"] = get_choice_fields()
            from beeone_app.core.choice import get_multichoice_fields
            bootinfo["beeone_multichoices"] = get_multichoice_fields()
        elif hasattr(bootinfo, "beeone_forms"):
            bootinfo.beeone_forms = dts
            bootinfo.beeone_form_doctypes = dts
            bootinfo.beeone_form_fields = {dt: registry.get_on_change_fields(dt) for dt in dts}
            from beeone_app.core.choice import get_choice_fields
            bootinfo.beeone_choices = get_choice_fields()
            from beeone_app.core.choice import get_multichoice_fields
            bootinfo.beeone_multichoices = get_multichoice_fields()


extend_bootinfo = boot_session


def recalculate_totals(doc):
    """Викликає обробники totals для документа."""
    doctype = getattr(doc, "doctype", None) if not isinstance(doc, dict) else doc.get("doctype")
    if not doctype:
        return
    handlers = registry.get_totals(doctype)
    for fn in handlers:
        fn(doc)


def validate_doc_totals(doc, method=None):
    """Validate choices and recalculate totals for every document."""
    from beeone_app.core.choice import validate_choices
    validate_choices(doc, method)
    recalculate_totals(doc)
