import frappe
def run():
    from beeone_app.onec_forms import onec_form
    from beeone_app.core import mxl
    d = frappe.get_doc("Sales Shipment", "УО000001513-26")
    html = onec_form(d, "sales_shipment")
    open("/tmp/ss.html","w").write("<html><head><meta charset='utf-8'></head><body>"+html+"</body></html>")
    print(len(html))
