// GRO-321: red cash gap, orange overdue payments, balance chart, Excel/PDF export, control ratios.
const PCR = "beeone_app.money.report.payment_calendar_report.payment_calendar_report.";
const TONE_COLORS = { red: "#a50e0e", orange: "#e65100" };

frappe.query_reports["Payment Calendar Report"] = {
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        const tone = data && data.tones && data.tones[column.fieldname];
        if (data && data.indent && column.fieldname === "label") {
            html = `<span style="padding-left: ${data.indent * 16}px">${html}</span>`;
        }
        if (tone && TONE_COLORS[tone]) {
            html = `<span style="color: ${TONE_COLORS[tone]}">${html}</span>`;
        }
        return html;
    },
    onload(report) {
        report.page.add_inner_button(__("What if…"), () => open_scenario(report), __("Scenario"));
        report.page.add_inner_button(__("Reset scenario"), () => set_scenario(report, null), __("Scenario"));
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
        report.page.add_inner_button(
            __("Verify"),
            () =>
                frappe.call({ method: PCR + "verify", args: { filters: report.get_values() } }).then((r) => {
                    const result = r.message || {};
                    const failed = (result.checks || []).filter((c) => !c.ok);
                    if (result.ok) {
                        frappe.msgprint(__("Control ratios are met"));
                    } else {
                        const lines = failed.map(
                            (c) => `${frappe.utils.escape_html(c.check)} ${frappe.utils.escape_html(c.period || "")}: ${c.expected} ≠ ${c.actual}`
                        );
                        frappe.msgprint({ title: __("Control ratios are broken"), indicator: "red", message: lines.join("<br>") });
                    }
                }),
            __("Check")
        );
    },
};

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: PCR + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}

// T-2789: the scenario «що як» — a temporary move of a date / exclusion of a row; the documents stay as they are.
function current_scenario(report) {
    try {
        return JSON.parse(report.get_filter_value("scenario") || "{}");
    } catch (e) {
        return {};
    }
}

function set_scenario(report, scenario) {
    const empty = !scenario || (!Object.keys(scenario.move || {}).length && !(scenario.exclude || []).length);
    report.set_filter_value("scenario", empty ? "" : JSON.stringify(scenario));
    report.refresh();
}

function open_scenario(report) {
    frappe.call({ method: PCR + "plan_items", args: { filters: report.get_values() } }).then((r) => {
        const rows = r.message || [];
        const dialog = new frappe.ui.Dialog({
            title: __("What if…"),
            size: "extra-large",
            fields: [
                {
                    fieldname: "items",
                    fieldtype: "Table",
                    cannot_add_rows: true,
                    cannot_delete_rows: true,
                    in_place_edit: true,
                    data: rows.map((x) => ({ ...x, new_date: x.moved_to || "", exclude: x.excluded })),
                    fields: [
                        { fieldname: "payment_date", fieldtype: "Date", label: __("Date"), in_list_view: 1, read_only: 1, columns: 1 },
                        { fieldname: "source_label", fieldtype: "Data", label: __("Source"), in_list_view: 1, read_only: 1, columns: 2 },
                        { fieldname: "document", fieldtype: "Data", label: __("Document"), in_list_view: 1, read_only: 1, columns: 2 },
                        { fieldname: "amount", fieldtype: "Currency", label: __("Amount"), in_list_view: 1, read_only: 1, columns: 1 },
                        { fieldname: "new_date", fieldtype: "Date", label: __("New date"), in_list_view: 1, columns: 1 },
                        { fieldname: "exclude", fieldtype: "Check", label: __("Exclude"), in_list_view: 1, columns: 1 },
                    ],
                },
            ],
            primary_action_label: __("Apply"),
            primary_action(values) {
                const scenario = { move: {}, exclude: [] };
                (values.items || []).forEach((x) => {
                    if (x.exclude) scenario.exclude.push(x.key);
                    else if (x.new_date && x.new_date !== x.payment_date) scenario.move[x.key] = x.new_date;
                });
                dialog.hide();
                set_scenario(report, scenario);
            },
            secondary_action_label: __("Create request / move date"),
            secondary_action() {
                const picked = (dialog.fields_dict.items.grid.get_selected_children() || [])[0];
                if (!picked) {
                    frappe.msgprint(__("Select a row"));
                    return;
                }
                frappe
                    .call({ method: PCR + "create_request", args: { key: picked.key, payment_date: picked.new_date || null, filters: report.get_values() } })
                    .then((res) => {
                        const m = res.message;
                        if (!m) return;
                        if (m.name) frappe.set_route("Form", m.doctype, m.name);
                        else frappe.new_doc(m.doctype, m.values);
                    });
            },
        });
        dialog.show();
    });
}
