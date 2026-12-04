frappe.ui.form.on("Payroll Deposit", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1) return;
        const open = (method, args) => frappe.call({
            method: "beeone_app.payroll.deposits." + method,
            args: { name: frm.doc.name, ...args },
            callback(r) {
                if (r.message) {
                    frappe.model.sync(r.message);
                    frappe.set_route("Form", r.message.doctype, r.message.name);
                }
            },
        });
        frm.add_custom_button(__("Повернути готівку в банк"), () => open("make_cash_return", {}));
        frm.add_custom_button(__("Виплатити депоновану зарплату"), () => frappe.prompt([
            { fieldname: "payout_method", fieldtype: "Select", label: __("Payout Method"), options: "cash\ncard", reqd: 1 },
        ], values => open("make_deposit_statement", values)));
    },
});
