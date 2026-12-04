import frappe, json, re
def run():
    from beeone_app.migration.utp.base import Context
    from beeone_app.migration.utp import doc_payroll, sync
    from beeone_app.migration.utp.package import Package
    frappe.set_user("Administrator")
    ctx = Context(sync.mirror_path())
    ref = "1b5ab733-ed64-11f1-a63e-0e0b1ac009fd"
    r = next(x for x in Package(sync.mirror_path()).records("Справочник.СотрудникиОрганизаций") if x["Ссылка"]["ref"] == ref)
    with sync._migration_flags():
        orig = doc_payroll.each
        doc_payroll.each = lambda c, t, fn, **k: fn(r) if t == "Справочник.СотрудникиОрганизаций" else None
        try:
            doc_payroll.employees(ctx)
        finally:
            doc_payroll.each = orig
    frappe.db.commit()
    print("employee", ctx.map.get({"type": "Справочник.СотрудникиОрганизаций", "ref": ref}), ctx.errors[:2])
    names = frappe.get_all(sync.ISSUE, filters={"state": "open", "onec_title": ["like", "ПриемНаРаботу%"]}, pluck="name")
    res = sync.resolve(json.dumps(names), "apply")
    print("hire", res["done"], [re.sub("<[^>]+>", "", e["message"])[:150] for e in res["errors"]])
    # помилки довідника співробітника — уже не актуальні
    for n in frappe.get_all(sync.ISSUE, filters={"state": "open", "message": ["like", "%Зінчук%Не заповнено фізичну особу%"]}, pluck="name"):
        frappe.db.set_value(sync.ISSUE, n, {"state": "superseded"}, update_modified=False)
    frappe.db.commit()
