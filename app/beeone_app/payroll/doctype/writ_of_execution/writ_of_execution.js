frappe.ui.form.on("Writ of Execution", {
    refresh(frm) {
        if (!frm.is_new()) frm.add_custom_button(__("Payment Order"), () => {
            frappe.prompt([{fieldname: "pay_period", label: __("Writ Pay Period"), fieldtype: "Date", reqd: 1}], values => {
                frappe.call({method: "beeone_app.payroll.writ_payments.make_payment_order",
                    args: {name: frm.doc.name, pay_period: values.pay_period}, callback(r) {
                        if (r.message) { frappe.model.sync(r.message); frappe.set_route("Form", "Payment Order", r.message.name); }
                    }});
            });
        });
    }
});
