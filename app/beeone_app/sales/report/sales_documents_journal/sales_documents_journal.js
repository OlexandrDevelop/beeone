// PRD-162: commands and row style of the Sales Documents Journal. The logic is on the server
// (sales_documents_journal/commands.py); this file only calls it and draws the result.
const SALES_JOURNAL_METHOD = "beeone_app.sales.report.sales_documents_journal.commands";

frappe.query_reports["Sales Documents Journal"] = {
    // checkboxes in the first column: the commands work on the checked rows
    get_datatable_options(options) {
        return Object.assign(options, { checkboxColumn: true });
    },
    onload(report) {
        sales_journal_create_menu(report);
        const commands = [
            [__("Створити на підставі"), () => sales_journal_based_on(report)],
            [__("Провести"), () => sales_journal_batch(report, "post")],
            [__("Скасувати проведення"), () => sales_journal_batch(report, "unpost")],
            [__("Копіювати"), () => sales_journal_copy(report)],
            [__("Друк"), () => sales_journal_print(report)],
            [__("Структура підлеглості"), () => sales_journal_related(report)],
            [__("Рухи документа"), () => sales_journal_movements(report)],
        ];
        commands.forEach(([label, action]) => report.page.add_inner_button(label, action, __("Команди")));
    },
    formatter(value, row, column, data, default_formatter) {
        // the operation kind is a Select value of the document (sale, from_customer ...): its translated name
        if (column.fieldname === "operation_kind" && value) value = __(value);
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        // the same rules as row_style() in commands.py, from the fields that every row carries
        const styles = [];
        if (data.docstatus !== 1) styles.push("font-style: italic");
        if (data.doctype === "Customer Order" && data.state_color) styles.push(`color: ${data.state_color}`);
        if (cint(data.deletion_mark)) styles.push("text-decoration: line-through");
        return styles.length ? `<span style="${styles.join("; ")}">${value}</span>` : value;
    },
    after_datatable_render(datatable) {
        const report = frappe.query_report;
        const wrapper = $(datatable.wrapper || (report.datatable && report.datatable.wrapper));
        // double click opens the document of the row (route(row) of commands.py)
        wrapper.off("dblclick.prd162").on("dblclick.prd162", ".dt-cell", function () {
            const row = (report.data || [])[cint($(this).attr("data-row-index"))];
            if (row && row.doctype && row.name) frappe.set_route("Form", row.doctype, row.name);
        });
    },
};

function sales_journal_call(method, args) {
    return frappe.call({ method: `${SALES_JOURNAL_METHOD}.${method}`, args: args });
}

function sales_journal_checked(report) {
    const manager = report.datatable && report.datatable.rowmanager;
    const indexes = manager ? manager.getCheckedRows() : [];
    return indexes
        .map((i) => (report.data || [])[i])
        .filter((row) => row && row.doctype && row.name)
        .map((row) => ({ doctype: row.doctype, name: row.name }));
}

function sales_journal_one(report) {
    const rows = sales_journal_checked(report);
    if (rows.length !== 1) {
        frappe.msgprint(__("Виділіть один документ"));
        return null;
    }
    return rows[0];
}

function sales_journal_create_menu(report) {
    sales_journal_call("creatable_doctypes", {}).then((r) => {
        (r.message || []).forEach((item) => {
            report.page.add_inner_button(
                __(item.label),
                () => {
                    sales_journal_call("new_doc_defaults", {
                        doctype: item.doctype,
                        filters: report.get_filter_values(),
                    }).then((d) => frappe.new_doc(item.doctype, d.message || {}));
                },
                __("Створити")
            );
        });
    });
}

function sales_journal_based_on(report) {
    const doc = sales_journal_one(report);
    if (!doc) return;
    sales_journal_call("based_on_options", doc).then((r) => {
        const options = (r.message || []).filter((o) => o.enabled);
        if (!options.length) {
            frappe.msgprint(__("Для документа немає команд введення на підставі"));
            return;
        }
        const dialog = new frappe.ui.Dialog({
            title: __("Створити на підставі"),
            fields: [
                {
                    fieldname: "target",
                    fieldtype: "Select",
                    label: __("Документ"),
                    reqd: 1,
                    options: options.map((o) => ({ label: __(o.label), value: o.method })),
                },
            ],
            primary_action_label: __("Створити"),
            primary_action(values) {
                const option = options.find((o) => o.method === values.target);
                dialog.hide();
                frappe
                    .call({
                        method: "frappe.beeone.basis.make_on_basis",
                        args: {
                            source_doctype: doc.doctype,
                            source_name: doc.name,
                            method: option.method,
                            target: option.target,
                        },
                    })
                    .then((m) => {
                        if (!m.message) return;
                        frappe.model.sync(m.message);
                        frappe.set_route("Form", m.message.doctype, m.message.name);
                    });
            },
        });
        dialog.show();
    });
}

function sales_journal_batch(report, command) {
    const docs = sales_journal_checked(report);
    if (!docs.length) {
        frappe.msgprint(__("Виділіть документи"));
        return;
    }
    sales_journal_call(command, { docs: docs }).then((r) => {
        const result = r.message || { done: [], errors: [] };
        if (result.errors.length) {
            const esc = frappe.utils.escape_html;
            frappe.msgprint({
                title: __("Не всі документи оброблено"),
                indicator: "red",
                message: result.errors
                    .map((e) => `<div>${esc(e.doctype)} ${esc(e.name)}: ${esc(e.error)}</div>`)
                    .join(""),
            });
        } else {
            frappe.show_alert({ message: __("Оброблено документів: {0}", [result.done.length]), indicator: "green" });
        }
        report.refresh();
    });
}

function sales_journal_copy(report) {
    const doc = sales_journal_one(report);
    if (!doc) return;
    sales_journal_call("copy", { doc: doc }).then((r) => {
        if (r.message) frappe.set_route("Form", r.message.doctype, r.message.name);
    });
}

function sales_journal_print(report) {
    const docs = sales_journal_checked(report);
    if (!docs.length) {
        frappe.msgprint(__("Виділіть документи"));
        return;
    }
    open_url_post(`/api/method/${SALES_JOURNAL_METHOD}.print_pdf`, { docs: JSON.stringify(docs) });
}

function sales_journal_related(report) {
    const doc = sales_journal_one(report);
    if (!doc) return;
    sales_journal_call("related", { doc: doc }).then((r) => {
        const esc = frappe.utils.escape_html;
        const rows = (r.message || [])
            .map(
                (d) =>
                    `<tr><td>${d.role === "basis" ? __("Підстава") : __("Створено на підставі")}</td><td>${esc(
                        __(d.doctype)
                    )}</td><td><a href="${frappe.utils.get_form_link(d.doctype, d.name)}">${esc(d.name)}</a></td><td>${esc(
                        d.posting_date || ""
                    )}</td></tr>`
            )
            .join("");
        frappe.msgprint({
            title: __("Структура підлеглості"),
            message: rows ? `<table class="table table-bordered">${rows}</table>` : __("Пов’язаних документів немає"),
        });
    });
}

function sales_journal_movements(report) {
    const doc = sales_journal_one(report);
    if (!doc) return;
    sales_journal_call("movements", { doc: doc }).then((r) => {
        const esc = frappe.utils.escape_html;
        const sets = r.message || [];
        const html = sets
            .map((s) => {
                const head = (s.columns || []).map((c) => `<th>${esc(__(c.label || c.fieldname))}</th>`).join("");
                const body = (s.rows || [])
                    .map(
                        (row) =>
                            `<tr>${(s.columns || [])
                                .map((c) => `<td>${esc(String(row[c.fieldname] ?? ""))}</td>`)
                                .join("")}</tr>`
                    )
                    .join("");
                return `<h5>${esc(s.register || s.label || "")}</h5><table class="table table-bordered"><tr>${head}</tr>${body}</table>`;
            })
            .join("");
        frappe.msgprint({
            title: __("Рухи документа"),
            wide: true,
            message: html || __("Документ не має рухів"),
        });
    });
}
