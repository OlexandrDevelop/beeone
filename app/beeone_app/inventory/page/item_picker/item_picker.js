frappe.pages["item_picker"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Item Picker"),
		single_column: true,
	});
	const state = { context: null, rows: [], selected: [] };

	function load() {
		if (!state.context) return;
		frappe.call({
			method: "beeone_app.inventory.page.item_picker.item_picker.get_picker_rows",
			args: { params: state.context },
			callback: (r) => {
				state.rows = r.message || [];
				render();
			},
		});
	}

	function render() {
		const cols = state.context.columns.filter((c) => c !== "price" || state.context.show_price);
		const head = cols.map((c) => `<th>${__(frappe.model.unscrub(c))}</th>`).join("");
		const body = state.rows
			.map((row, i) => `<tr data-i="${i}">${cols.map((c) => `<td>${frappe.utils.escape_html(row[c] ?? "")}</td>`).join("")}</tr>`)
			.join("");
		$(page.main).html(`<table class="table table-bordered"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`);
		$(page.main)
			.find("tbody tr")
			.on("dblclick", function () {
				const row = state.rows[$(this).data("i")];
				state.selected.push({ item: row.item, qty: 1, uom: row.uom, item_variant: row.item_variant, batch: row.batch, bin: row.bin });
			});
	}

	page.set_primary_action(__("Transfer to document"), () => {
		frappe.call({
			method: "beeone_app.inventory.page.item_picker.item_picker.transfer_to_document",
			args: { caller_doctype: state.context.caller_doctype, selected: state.selected },
			callback: (r) => {
				if (r.message && r.message.errors && r.message.errors.length) {
					frappe.msgprint(r.message.errors.join("<br>"));
				}
				window.item_picker_result = r.message;
				frappe.set_route("Form", state.context.caller_doctype);
			},
		});
	});

	const opts = frappe.route_options || {};
	frappe.route_options = null;
	if (opts.caller_doctype) {
		frappe.call({
			method: "beeone_app.inventory.page.item_picker.item_picker.get_picker_context",
			args: { caller_doctype: opts.caller_doctype, doc: opts.doc || {} },
			callback: (r) => {
				state.context = r.message;
				load();
			},
		});
	}
};
