"""Бухгалтерські проводки 1С (РегистрБухгалтерии.Хозрасчетный) → Ledger Entry HiveFirm.

Історію бухобліку переносимо як є (рішення користувача 2026-11-19): проводки кожного документа 1С записуються
реєстратором його документа в HiveFirm (через `write_entries`, з перевірками платформи). Документи 1С без
відповідника в HiveFirm (закриття місяця, фінрезультат, нарахування зарплати, бухоперації, розрахунок податку
на прибуток, введення ОЗ…) отримують бухгалтерську операцію-контейнер «Проводки з 1С: …».

Субрахунки 1С, яких у плані HiveFirm немає, зводяться до батьківського рахунку HiveFirm (на нього пишуть правила
проводок HiveFirm); рахунки без аналога створюються (313, 483, позабалансові 09 і 029 — «МЦ» 1С: код HiveFirm лише з цифр).

Запускати після перепроведення документів і створення параметрів бухобліку (Ledger Policy) організації.
"""

import time

import frappe

from hivefirm.migration.utp.base import Context, date, num, text
from hivefirm.migration.utp.package import empty

TO_PARENT = {"6411": "641", "6412": "641", "6413": "641", "6431": "643", "6432": "643", "6441": "644", "6442": "644",
    "1121": "112", "1321": "132", "1521": "152", "1531": "153", "3721": "372", "6851": "685", "732": "73", "221": "22", "МЦ": "029"}
NEW_ACCOUNTS = {
    # код: (назва, батьківський, вид, позабалансовий)
    "313": ("Інші рахунки в банку в національній валюті", "31", "active", 0),
    "483": ("Благодійна допомога", "48", "passive", 0),
    "09": ("Амортизаційні відрахування", None, "active", 1),
    "029": ("Малоцінні активи в експлуатації (МЦ з 1С)", None, "active", 1),
}


def ensure_accounts():
    for code, (title, parent, kind, off) in NEW_ACCOUNTS.items():
        if frappe.db.exists("Ledger Account", code):
            continue
        doc = frappe.get_doc({"doctype": "Ledger Account", "code": code, "account_name": title,
            "parent_account": parent if parent and frappe.db.exists("Ledger Account", parent) else None,
            "account_kind": kind, "off_balance": off, "description": "Перенесено з плану рахунків 1С УТП"})
        doc.insert(ignore_permissions=True)
    frappe.db.commit()


def _account(codes, v):
    code = codes.get((v or {}).get("ref"))
    if not code:
        return None
    code = TO_PARENT.get(code, code)
    return code if frappe.db.exists("Ledger Account", code) else None


def _kinds(account):
    """[(subconto kind, reference doctype, dynamic)] of the HiveFirm account."""
    if not hasattr(frappe.local, "utp_kinds"):
        frappe.local.utp_kinds = {}
    cache = frappe.local.utp_kinds
    if account not in cache:
        rows = []
        for row in frappe.get_doc("Ledger Account", account).get("subconto") or []:
            kind = frappe.get_cached_doc("Subconto Kind", row.subconto_kind)
            rows.append((row.subconto_kind, kind.reference_doctype, bool(kind.is_dynamic), kind.allowed_doctypes or ""))
        cache[account] = rows
    return cache[account]


def _subconto(ctx, account, r, side):
    values = {}
    for i in (1, 2, 3, 4):
        v = r.get(f"Субконто{side}{i}")
        if empty(v) or not isinstance(v, dict) or "ref" not in v:
            continue
        hit = ctx.map.target(v)
        if not hit:
            continue
        doctype, name = hit
        for kind, ref_doctype, dynamic, allowed in _kinds(account):
            if kind in values:
                continue
            if dynamic and (not allowed or doctype in allowed):
                values[kind] = (doctype, name)
                break
            if ref_doctype == doctype:
                values[kind] = name
                break
    return values


def _container(ctx, registrar, org, day, entries):
    """Бухгалтерська операція для проводок документа 1С без відповідника в HiveFirm."""
    src = {"type": registrar["type"] + ":ledger", "ref": registrar["ref"]}
    name = ctx.map.get(src, "Ledger Operation")
    if name:
        return frappe.get_doc("Ledger Operation", name)
    kind = registrar["type"].split(".", 1)[1]
    doc = frappe.get_doc({"doctype": "Ledger Operation", "posting_date": day, "posting_time": "23:59:00",
        "organization": org, "operation_content": f"Проводки з 1С: {kind}"[:140],
        "comment": f"Перенесено з 1С УТП, документ {kind} {registrar['ref']}",
        # рахунки й суми — для вигляду документа; самі проводки (з субконто) пише write_entries
        "entries": [{"account_dr": e["account_dr"], "account_cr": e["account_cr"], "amount": e["amount"] or 0,
            "qty_dr": e.get("qty_dr") or 0, "qty_cr": e.get("qty_cr") or 0, "content": e.get("content")} for e in entries]})
    doc.flags.ignore_permissions = True
    doc.insert()
    doc.submit()
    ctx.map.set(src, "Ledger Operation", doc.name)
    return doc


def run(path="/home/frappe/utp-dump"):
    frappe.flags.in_import = True
    ctx = Context(path)
    ensure_accounts()
    codes = {r["Ссылка"]["ref"]: r["Код"].strip() for r in ctx.pkg.all("ПланСчетов.Хозрасчетный")}
    by_registrar = {}
    for r in ctx.pkg.records("РегистрБухгалтерии.Хозрасчетный"):
        if r.get("Активность", True):
            by_registrar.setdefault((r["Регистратор"]["type"], r["Регистратор"]["ref"]), []).append(r)
    print(f"registrars {len(by_registrar)}", flush=True)
    errors, t0, n = [], time.time(), 0
    for (rtype, rref), rows in sorted(by_registrar.items(), key=lambda kv: kv[1][0]["Период"]):
        n += 1
        frappe.db.savepoint("utp_ledger")
        try:
            entries = []
            for r in rows:
                dr, cr = _account(codes, r.get("СчетДт")), _account(codes, r.get("СчетКт"))
                if not dr and not cr:
                    continue
                entries.append({"account_dr": dr, "account_cr": cr, "amount": num(r.get("Сумма")),
                    "qty_dr": num(r.get("КоличествоДт")) if dr else 0, "qty_cr": num(r.get("КоличествоКт")) if cr else 0,
                    "subconto_dr": _subconto(ctx, dr, r, "Дт") if dr else None,
                    "subconto_cr": _subconto(ctx, cr, r, "Кт") if cr else None,
                    "content": text(r.get("Содержание"), 140), "rule_code": "1С", "is_manual": 1})
            if not entries:
                continue
            hit = ctx.map.data.get((rtype, rref))
            if hit and frappe.db.exists(*hit):
                doc = frappe.get_doc(*hit)
            else:
                org = ctx.ref(rows[0].get("Организация"), "Organization") or frappe.db.get_value("Organization", {}, "name")
                doc = _container(ctx, {"type": rtype, "ref": rref}, org, date(rows[0]["Период"]), entries)
            from hivefirm.ledger.entry_writer import write_entries

            write_entries(doc, entries)
        except Exception as e:
            frappe.db.rollback(save_point="utp_ledger")
            errors.append(f"{rtype} {rref}: {type(e).__name__}: {str(e)[:300]}")
            print("ERR", errors[-1], flush=True)
            continue
        if n % 100 == 0:
            frappe.db.commit()
            print(f"{n}/{len(by_registrar)}, {time.time() - t0:.0f}s, errors {len(errors)}", flush=True)
    frappe.db.commit()
    print(f"done {n}, errors {len(errors)}, {time.time() - t0:.0f}s", flush=True)
