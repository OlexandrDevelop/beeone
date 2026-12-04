// T-2576: «Реєстр заяв-розрахунків ПФУ» (docs/зарплата/лікарняний.md, «Заява-розрахунок ПФУ») — the posted sick leaves
// by the date of the start, their days and amounts of the Pension Fund and the state of the claim.
frappe.query_reports["Sick Leave PFU Register"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date_from", label: __("Date From"), fieldtype: "Date", default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Date To"), fieldtype: "Date", default: frappe.datetime.month_end() },
        {
            fieldname: "pfu_status",
            label: __("PFU Claim Status"),
            fieldtype: "Select",
            options: ["", "not_needed", "to_file", "filed", "paid", "refused"].map((value) => ({ value, label: value ? __(value, null, "Sick Leave") : "" })),
        },
    ],
    // T-2594: «Дані для порталу ПФУ» — the claims of the shown sick leaves with days of the fund as one JSON file
    onload(report) {
        report.page.add_inner_button(__("Дані для порталу ПФУ"), () => {
            const names = (report.data || []).filter((row) => row.name && row.fund_days > 0).map((row) => row.name);
            if (!names.length) return frappe.msgprint(__("Немає лікарняних для заяви-розрахунку"));
            frappe.xcall("beeone_app.payroll.pfu_eln.claim_data", { names }).then((file) => {
                const link = document.createElement("a");
                link.href = URL.createObjectURL(new Blob([file.content], { type: "application/json;charset=utf-8" }));
                link.download = file.filename;
                link.click();
                URL.revokeObjectURL(link.href);
            });
        });
    },
};
