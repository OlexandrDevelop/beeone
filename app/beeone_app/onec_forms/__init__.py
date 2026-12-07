# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Друковані форми основних документів як у 1С (docs/компанія/друковані-форми-1с.md): макет 1С + перенесена
процедура друку. `onec_form(doc, form)` — Jinja-метод друкованих форм Frappe (`print_format/*`)."""

import importlib

# модулі форм; кожен має FORMS = {форма: (функція побудови областей, макет, сторінка mxl.Page(**) або None)}
MODULES = ("sales", "purchases", "inventory", "money")


def forms():
    out = {}
    for name in MODULES:
        try:
            module = importlib.import_module(f"beeone_app.onec_forms.{name}")
        except ModuleNotFoundError as e:
            if e.name != f"beeone_app.onec_forms.{name}":
                raise
            continue
        out.update(getattr(module, "FORMS", {}))
    return out


def build(doc, form):
    fn, template_name, page = forms()[form]
    return template_name, fn(doc), page


def onec_form(doc, form):
    """Jinja: HTML форми документа за макетом 1С."""
    from beeone_app.onec_forms.common import render

    template_name, parts, page = build(doc, form)
    return render(template_name, parts, page)
