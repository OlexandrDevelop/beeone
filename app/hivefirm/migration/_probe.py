import frappe
def run():
    print(frappe.get_all('Business Line', fields=['name','title','predefined_id']))
    print(frappe.get_all('Supplier Order State', fields=['*'], limit=5))
    print(frappe.db.get_single_value('HiveFirm Settings','default_business_line'))
