// GRO-350: parameters of the Cash Book (Касова книга).
const CB = "beeone_app.money.report.cash_book.cash_book.";

function apply_change(name) {
    const report = frappe.query_report;
    return frappe
        .call({
            method: "beeone_app.money.report.cash_book.cash_book_form.on_filter_change",
            args: { filters: report.get_filter_values(), name: name },
        })
        .then((r) => {
            const values = r.message || {};
            const jobs = ["cash_box", "currency", "first_sheet"]
                .filter((key) => key in values && values[key] !== report.get_filter_value(key))
                .map((key) => report.set_filter_value(key, values[key]));
            return Promise.all(jobs).then(() => report.refresh());
        });
}

frappe.query_reports["Cash Book"] = {
    filters: [
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            on_change: () => apply_change("organization"),
        },
        {
            fieldname: "cash_box",
            label: __("Cash Box"),
            fieldtype: "Link",
            options: "Cash Box",
            reqd: 1,
            get_query: () => ({ filters: { organization: frappe.query_report.get_filter_value("organization"), deletion_mark: 0 } }),
            on_change: () => apply_change("cash_box"),
        },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency", reqd: 1, on_change: () => apply_change("currency") },
        { fieldname: "date_from", label: __("Period From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today(), on_change: () => apply_change("date_from") },
        { fieldname: "date_to", label: __("Period To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "first_sheet", label: __("First Sheet Number"), fieldtype: "Int", reqd: 1, default: 1 },
        {
            fieldname: "part",
            label: __("Cashier Report / Insert Sheet"),
            fieldtype: "Select",
            options: ["Звіт касира", "Вкладний аркуш", "Обидва"],
            default: "Обидва",
            reqd: 1,
        },
    ],
};
