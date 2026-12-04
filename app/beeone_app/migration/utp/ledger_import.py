"""Бухгалтерські проводки 1С (РегистрБухгалтерии.Хозрасчетный) → Ledger Entry HiveFirm.

Історію бухобліку переносимо як є (рішення користувача 2026-11-19): проводки кожного документа 1С записуються
реєстратором його документа в HiveFirm (через `write_entries`, з перевірками платформи). Документи 1С без
відповідника в HiveFirm (закриття місяця, фінрезультат, нарахування зарплати, бухоперації, розрахунок податку
на прибуток, введення ОЗ…) отримують бухгалтерську операцію-контейнер «Проводки з 1С: …».

Субрахунки 1С пишуться на ті самі субрахунки HiveFirm (T-2557, `split_subaccounts` розклав уже перенесені); лише
рахунки, яких у плані HiveFirm немає, зводяться до батьківського; рахунки без аналога створюються (313, 483, позабалансові 09 і 029 — «МЦ» 1С: код HiveFirm лише з цифр).

Запускати після перепроведення документів і створення параметрів бухобліку (Ledger Policy) організації.
"""

import time

import frappe
from frappe.utils import flt

from beeone_app.migration.utp.base import Context, date, num, text
from beeone_app.migration.utp.package import empty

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
    if not frappe.db.exists("Ledger Account", code):  # the subaccounts of 1С exist since T-2557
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


def _entries(ctx, codes, rows):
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
    return entries


def drop_container(ctx, rtype, rref):
    """Remove the operation «Проводки з 1С» of a document of 1С and its entries (they moved to the document)."""
    from frappe.beeone.registers.record_set import RecordSet, register_write

    src = {"type": rtype + ":ledger", "ref": rref}
    name = ctx.map.get(src, "Ledger Operation")
    if not name or not frappe.db.exists("Ledger Operation", name):
        return
    with register_write():
        RecordSet("Ledger Entry", "Ledger Operation", name).delete()
    frappe.db.set_value("Ledger Operation", name, "docstatus", 2, update_modified=False)
    frappe.delete_doc("Ledger Operation", name, force=True, ignore_permissions=True)
    frappe.db.sql("delete from utp_map where onec_type = %s and onec_ref = %s", (src["type"], rref))
    ctx.map.data.pop((src["type"], rref), None)


def rehome(path="/home/frappe/utp-dump", dry=True, types=None, attach=False):
    """User 2026-11-25: what 1С did by a document is a document in HiveFirm, not a manual operation. The entries of 1С
    kept in an operation «Проводки з 1С» go to the HiveFirm document of the same 1С document once it exists (it was loaded
    after the ledger); the operation is removed. «Відображати в бухобліку» of the document is set: it has the entries now."""
    frappe.flags.in_import = True
    ctx = Context(path)
    codes = {r["Ссылка"]["ref"]: r["Код"].strip() for r in ctx.pkg.all("ПланСчетов.Хозрасчетный")}
    wanted = {}
    for (t, ref), (doctype, name) in list(ctx.map.data.items()):
        if not t.endswith(":ledger"):
            continue
        base = t[: -len(":ledger")]
        if types and base.split(".", 1)[1] not in types:
            continue
        hit = ctx.map.data.get((base, ref))
        if hit and frappe.db.exists(*hit):
            wanted[(base, ref)] = hit
    if attach and types:
        # documents loaded after the ledger whose entries of 1С got no operation «Проводки з 1С» either
        for (t, ref), hit in list(ctx.map.data.items()):
            if t.startswith("Документ.") and t.split(".", 1)[1] in types and frappe.db.exists(*hit):
                wanted.setdefault((t, ref), hit)
    rows_of = {}
    for r in ctx.pkg.records("РегистрБухгалтерии.Хозрасчетный"):
        k = (r["Регистратор"]["type"], r["Регистратор"]["ref"])
        if k in wanted and r.get("Активность", True):
            rows_of.setdefault(k, []).append(r)
    from beeone_app.ledger.entry_writer import write_entries

    moved, errors, by_type = 0, [], {}
    for (rtype, rref), (doctype, name) in wanted.items():
        frappe.db.savepoint("utp_rehome")
        try:
            doc = frappe.get_doc(doctype, name)
            entries = _entries(ctx, codes, rows_of.get((rtype, rref), []))
            if doc.meta.has_field("reflect_in_ledger") and not doc.get("reflect_in_ledger"):
                frappe.db.set_value(doctype, name, "reflect_in_ledger", 1, update_modified=False)
                doc.reflect_in_ledger = 1
            drop_container(ctx, rtype, rref)
            write_entries(doc, entries)
            moved += 1
            by_type[doctype] = by_type.get(doctype, 0) + 1
        except Exception as e:
            frappe.db.rollback(save_point="utp_rehome")
            errors.append(f"{rtype} {rref} → {doctype} {name}: {type(e).__name__}: {str(e)[:300]}")
    if dry:
        frappe.db.rollback()
    else:
        frappe.db.commit()
    result = {"moved": moved, "by_type": by_type, "errors": errors, "dry": bool(dry)}
    print(result)
    return result


def split_subaccounts(path="/home/frappe/utp-dump", dry=True):
    """T-2557: the entries of 1С that the load put on the parent account (112, 641, 643, …) go to the subaccount of 1С.

    An entry of a HiveFirm document is matched with the rows of its 1С documents (`utp_map`) by the parent accounts, the
    amount and the content; a collapsed row (several rows of 1С added up) by the parent accounts and the content. Only the
    account changes, in place: the documents keep their entries (FIFO, VAT corrections made after the load stay).
    """
    from beeone_app.ledger.subaccounts import rebuild

    ctx = Context(path)
    codes = {r["Ссылка"]["ref"]: r["Код"].strip() for r in ctx.pkg.all("ПланСчетов.Хозрасчетный")}
    parent = lambda code: TO_PARENT.get(code, code)  # where the load put the entry of 1С
    groups = tuple({p for c, p in TO_PARENT.items() if frappe.db.exists("Ledger Account", c)})
    entries = frappe.db.sql("""select name, organization, registrar_type, registrar, account_dr, account_cr, amount, content
        from `tabLedger Entry` where rule_code = '1С' and (account_dr in %(g)s or account_cr in %(g)s)""",
        {"g": groups or ("",)}, as_dict=True)
    by_doc = {}
    for e in entries:
        by_doc.setdefault((e.registrar_type, e.registrar), []).append(e)
    sources = {}
    for (onec_type, ref), hit in ctx.map.data.items():
        if tuple(hit) in by_doc:
            sources[(onec_type.split(":")[0], ref)] = tuple(hit)
    pool = {}
    for r in ctx.pkg.records("РегистрБухгалтерии.Хозрасчетный"):
        k = (r["Регистратор"]["type"], r["Регистратор"]["ref"])
        if k in sources and r.get("Активность", True):
            dr, cr = codes.get((r.get("СчетДт") or {}).get("ref")), codes.get((r.get("СчетКт") or {}).get("ref"))
            pool.setdefault(sources[k], []).append((dr, cr, flt(num(r.get("Сумма")), 2), text(r.get("Содержание"), 140) or ""))
    moved, unmatched, organizations = 0, [], {}
    for doc, rows in by_doc.items():
        for e in rows:
            same = [x for x in pool.get(doc, []) if parent(x[0]) == e.account_dr and parent(x[1]) == e.account_cr]
            for narrow in (
                lambda x: abs(x[2] - flt(e.amount)) < 0.005 and x[3] == (e.content or ""),
                lambda x: abs(x[2] - flt(e.amount)) < 0.005,
                lambda x: x[3] == (e.content or ""),
            ):
                pairs = {(x[0], x[1]) for x in same if narrow(x)}
                if len(pairs) == 1:
                    break
            if len(pairs) != 1:
                pairs = {(x[0], x[1]) for x in same}
            if len(pairs) != 1:
                unmatched.append(f"{doc[0]} {doc[1]} {e.account_dr}–{e.account_cr} {e.amount}")
                continue
            dr, cr = pairs.pop()
            values = {f"account_{side}": code for side, code, now in (("dr", dr, e.account_dr), ("cr", cr, e.account_cr))
                if code and code != now and frappe.db.exists("Ledger Account", code)}
            if values:
                moved += 1
                organizations[e.organization] = 1
                if not dry:
                    frappe.db.set_value("Ledger Entry", e.name, values, update_modified=False)
    if not dry:
        rebuild(organizations)
        frappe.db.commit()
    result = {"entries": len(entries), "moved": moved, "unmatched": unmatched, "dry": bool(dry)}
    print({**result, "unmatched": unmatched[:20], "unmatched_count": len(unmatched)})
    return result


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
            entries = _entries(ctx, codes, rows)
            if not entries:
                continue
            hit = ctx.map.data.get((rtype, rref))
            if hit and frappe.db.exists(*hit):
                doc = frappe.get_doc(*hit)
            else:
                org = ctx.ref(rows[0].get("Организация"), "Organization") or frappe.db.get_value("Organization", {}, "name")
                doc = _container(ctx, {"type": rtype, "ref": rref}, org, date(rows[0]["Период"]), entries)
            from beeone_app.ledger.entry_writer import write_entries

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


CLOSING_TYPES = ("Документ.ЗакрытиеМесяца", "Документ.ОпределениеФинансовыхРезультатов", "Документ.РасчетыПоНалогуНаПрибыль")


def period_closings(path="/home/frappe/utp-dump", dry=True):
    """User 2026-11-25: the closings of 1С (закриття місяця, визначення фінрезультатів, розрахунок податку на прибуток) are
    documents «Закриття періоду (бухоблік)» of HiveFirm, one per organization and month, with the entries of 1С of all
    of them. The steps of HiveFirm are not run (the month was closed by 1С): they are marked done with the documents of
    1С; the operations «Проводки з 1С» of these documents are removed."""
    from frappe.utils import get_first_day

    from beeone_app.ledger.closing import STEPS as CLOSING_STEPS
    from beeone_app.ledger.entry_writer import write_entries

    frappe.flags.in_import = True
    ctx = Context(path)
    codes = {r["Ссылка"]["ref"]: r["Код"].strip() for r in ctx.pkg.all("ПланСчетов.Хозрасчетный")}
    heads = {}
    for t in CLOSING_TYPES:
        for r in ctx.pkg.records(t):
            if r.get("Проведен") and not r.get("ПометкаУдаления"):
                heads[(t, r["Ссылка"]["ref"])] = r
    rows_of = {}
    for r in ctx.pkg.records("РегистрБухгалтерии.Хозрасчетный"):
        k = (r["Регистратор"]["type"], r["Регистратор"]["ref"])
        if k in heads and r.get("Активность", True):
            rows_of.setdefault(k, []).append(r)
    months = {}
    for k, rows in rows_of.items():
        org = ctx.ref(heads[k].get("Организация"), "Organization") or ctx.ref(rows[0].get("Организация"), "Organization")
        months.setdefault((org, str(get_first_day(date(heads[k]["Дата"])))), []).append(k)
    made, errors = [], []
    for (org, month), keys in sorted(months.items()):
        frappe.db.savepoint("utp_closing")
        try:
            existing = {ctx.map.get({"type": t, "ref": ref}, "Ledger Period Closing") for t, ref in keys} - {None}
            if existing:
                doc = frappe.get_doc("Ledger Period Closing", existing.pop())
            else:
                titles = ", ".join(f"{t.split('.', 1)[1]} {text(heads[(t, ref)].get('Номер'))}" for t, ref in keys)
                doc = frappe.get_doc({
                    "doctype": "Ledger Period Closing", "organization": org, "period": month,
                    "comment": f"Закрито в 1С: {titles}"[:1000],
                    "steps": [{"step": step, "state": "done", "message": "Виконано в 1С"} for step in CLOSING_STEPS],
                })
                doc.flags.ignore_permissions = True
                doc.insert()
                # the month was closed by 1С: the document is posted without running the steps of HiveFirm
                frappe.db.set_value("Ledger Period Closing", doc.name, "docstatus", 1, update_modified=False)
                frappe.db.sql("update `tabLedger Period Closing Step` set docstatus = 1 where parent = %s", doc.name)
                doc.reload()
            entries = []
            for t, ref in sorted(keys, key=lambda k: CLOSING_TYPES.index(k[0])):
                entries += _entries(ctx, codes, rows_of[(t, ref)])
                drop_container(ctx, t, ref)
                ctx.map.set({"type": t, "ref": ref}, "Ledger Period Closing", doc.name)
            write_entries(doc, entries)
            made.append(doc.name)
        except Exception as e:
            frappe.db.rollback(save_point="utp_closing")
            errors.append(f"{org} {month}: {type(e).__name__}: {str(e)[:300]}")
    if dry:
        frappe.db.rollback()
    else:
        frappe.db.commit()
    result = {"closings": len(made), "errors": errors, "dry": bool(dry)}
    print(result)
    return result
