"""Податкові накладні на відвантаження демо (T-2848): ПН за першою подією — відвантаженням — на більшість відвантажень.

Без ПН кожне відвантаження лишало б ПДВ на 6432 «непідтверджені податкові зобов'язання»: ПН переносить його в 6412.
Кожне восьме відвантаження лишається без ПН (ще не виписана): непідтверджена частка — частка обороту, а не вся сума.
Стан ЄРПН імітується в даних (як у `extra_docs.vat_documents`): підпису й відправлення немає.
"""

import frappe

REGISTER_NUMBER_BASE = 9300000  # синтетичні номери реєстрації: не перетинаються з `extra_docs.vat_documents` (9100000+)
UKTZED = (("віск", "1521"), ("вощин", "1521"), ("свічк", "3406"), ("медовуха", "2206"), ("пилок", "1212"), ("перга", "1212"),
    ("прополіс", "1302"), ("чай", "0902"), ("пряник", "1905"), ("бальзам", "3304"), ("настоянка", "1302"), ("набір", "0409"))


def uktzed(title):
    title = (title or "").lower()
    return next((code for word, code in UKTZED if word in title), "0409")


def generate(g):
    from beeone_app.vat.doctype.tax_invoice.tax_invoice_form import fill_by_base

    d = g.demo
    shipments = frappe.get_all("Sales Shipment", filters={"organization": d.org, "docstatus": 1, "operation_kind": "sale"},
        pluck="name", order_by="posting_date asc, posting_time asc, name asc", limit_page_length=0)
    existing = {row.base_document: row for row in frappe.get_all("Tax Invoice", filters={"organization": d.org,
        "base_document_type": "Sales Shipment", "docstatus": ["<", 2]}, fields=["name", "base_document", "docstatus"],
        limit_page_length=0)}
    issued = 0
    for n, name in enumerate(shipments):
        found = existing.get(name)
        if found and found.docstatus == 1:
            issued += 1
            continue
        if not found and n % 8 == 7:
            continue
        frappe.db.savepoint("tax_invoice")
        try:
            if found:
                invoice = frappe.get_doc("Tax Invoice", found.name)
            else:
                invoice = frappe.new_doc("Tax Invoice")
                invoice.operation_kind = "shipment"
                invoice.base_document_type = "Sales Shipment"
                invoice.base_document = name
                fill_by_base(invoice)
                for row in invoice.items:
                    if not row.uktzed_code:
                        row.uktzed_code = uktzed(frappe.db.get_value("Item", row.item, "item_name"))
                invoice.comment = "Демонстраційна ПН: синтетичні дані, без відправлення"
                invoice.posting_time = "23:00:00"
                invoice.insert(ignore_permissions=True)
            invoice.submit()
            invoice.db_set({"erpn_status": "registered", "erpn_reg_number": f"{REGISTER_NUMBER_BASE + n}",
                "erpn_reg_date": invoice.invoice_date}, update_modified=False)
            g.posted.append({"doctype": "Tax Invoice", "name": invoice.name})
            issued += 1
        except frappe.ValidationError as error:
            frappe.db.rollback(save_point="tax_invoice")
            print(f"Демо: ПН за відвантаженням {name} не створено: {error}", flush=True)
    print(f"Демо: ПН — {issued} з {len(shipments)} відвантажень", flush=True)
