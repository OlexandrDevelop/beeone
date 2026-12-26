// Harness of test_beeone_assistant_actions.py: runs the executor of the AI assistant against a fake shell and a fake form.
// Prints one JSON object with the facts the test checks. Usage: node harness.mjs <assistant_actions.js>
import fs from "node:fs";

const src = fs.readFileSync(process.argv[2], "utf-8");
const A = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));

const log = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
globalThis.__ = (s, a) => (a || []).reduce((t, v, i) => t.replace(`{${i}}`, v), s);

// ---- a fake form of "Sales Invoice": the order of the fields of the metadata is posting_date, customer, contract, amount
function make_form(opts = {}) {
	const frm = {
		doctype: "Sales Invoice",
		doc: { name: opts.name || "new-sales-invoice-1", docstatus: opts.docstatus || 0, posting_date: "", customer: "", contract: "", amount: 0, items: [{}, {}, {}], deletion_mark: 0 },
		meta: {
			fields: [
				{ fieldname: "posting_date", fieldtype: "Date", label: "Date" },
				{ fieldname: "customer", fieldtype: "Link", label: "Customer" },
				{ fieldname: "contract", fieldtype: "Link", label: "Contract" },
				{ fieldname: "amount", fieldtype: "Currency", label: "Amount" },
				{ fieldname: "col", fieldtype: "Column Break" },
				{ fieldname: "items", fieldtype: "Table", label: "Items" },
			],
		},
		fields_dict: { amount: { disp_status: opts.amount_ro ? "Read" : "Write" } },
		perm: [{ write: 1, submit: 1, cancel: 1 }],
		_new: !opts.name,
		is_new() {
			return this._new;
		},
		is_dirty: () => !!opts.dirty,
		async set_value(field, value) {
			log.push(`set:${field}=${value}:start`);
			// the handler of the field change calls the server and fills the contract after it
			frappe.request.ajax_count++;
			await sleep(25);
			frm.doc[field] = value;
			if (field === "customer") frm.doc.contract = "Contract of " + value;
			frappe.request.ajax_count--;
			log.push(`set:${field}:end`);
		},
		async save(action) {
			log.push(`save:${action}`);
			if (opts.never_settles) {
				// the form refuses (a mandatory field) with a red message and settles nothing, as the core does
				if (opts.never_settles === "mandatory") frappe.msgprint({ message: "<b>Name</b> is required", indicator: "red", title: "Missing Fields" });
				else frappe.confirm("Permanently Submit?", () => {});
				return new Promise(() => {});
			}
			if (opts.save_error) {
				frappe.msgprint({ message: "<b>Period is closed</b>: 2026-12" });
				throw new Error("");
			}
			if (action === "Submit") frm.doc.docstatus = 1;
		},
		async reload_doc() {
			log.push("reload");
		},
	};
	return frm;
}

// ---- a fake shell: windows opened by set_route
const wins = { active: null, map: new Map() };
const shown = [];
function open_win(kind, route, page) {
	const key = route.join("/");
	wins.map.set(key, { key, kind, route, page, title: route.join(" "), state: "normal", parked: false });
	wins.active = key;
}
let next_form = null;
globalThis.frappe = {
	request: { ajax_count: 0 },
	route_options: null,
	set_route: async (...route) => {
		log.push("route:" + route.join("/") + ":" + JSON.stringify(frappe.route_options));
		if (route[0] === "query-report") open_win("report", route, {});
		else if (route[0] === "List") open_win("list", route, {});
		else if (route[0] === "Form") open_win("form", route, { frm: Object.assign(make_form({ name: route[2] }), { doctype: route[1] }) });
	},
	new_doc: async () => {
		next_form = make_form();
		open_win("form", ["Form", "Sales Invoice", next_form.doc.name], { frm: next_form });
	},
	confirm: (m) => log.push("confirm:" + m),
	msgprint: (m) => shown.push(typeof m === "string" ? m : m.message),
	xcall: async (method, args) => {
		log.push("xcall:" + method + ":" + JSON.stringify(args));
	},
	meta: { has_field: (dt, f) => f === "deletion_mark" },
	model: { can_print_doc: () => true },
};
globalThis.beeone = {
	shell: { windows: { wins, close: (key) => log.push("close:" + key), show_desktop: () => log.push("desktop") } },
	form: { perm: (frm) => frm.perm[0], posted_edit: () => false },
};
const set_form = (frm) => {
	wins.map.set("f", { key: "f", kind: "form", route: ["Form", frm.doctype, frm.doc.name], page: { frm }, state: "normal", parked: false });
	wins.active = "f";
};
const out = {};

// 1. the context of the active form and of the other windows
out.none = A.window_context();
const posted = make_form({ name: "SI-0001", docstatus: 1 });
posted.doc.posting_date = "2026-12-20";
posted.doc.amount = 1200;
set_form(posted);
out.form = A.window_context();
out.fp1 = A.fingerprint();
posted.doc.amount = 1300;
out.fp_changed = A.fingerprint() !== out.fp1;
open_win("report", ["query-report", "General Ledger"], {});
out.report = A.window_context();
open_win("list", ["List", "Item", "List"], {});
out.list = A.window_context();

// 2. a report opens with the filters
log.length = 0;
let r = await A.run([{ op: "open_report", report: "General Ledger", filters: { account: "361", company: "Alfa" } }]);
out.report_run = { r, log: log.slice(), active: wins.active };

// 3. a new document: the values come in the order of the metadata and each one is finished before the next
log.length = 0;
r = await A.run([{ op: "new_doc", doctype: "Sales Invoice", values: { amount: 1200, customer: "Romashka", posting_date: "2026-12-20" } }]);
out.new_doc = { r, log: log.slice(), doc: next_form.doc };

// 4. a change of a field of the open form
log.length = 0;
const open_form = make_form({ name: "SI-0002" });
set_form(open_form);
r = await A.run([{ op: "set_values", values: { amount: 500 } }]);
out.set_values = { r, log: log.slice(), amount: open_form.doc.amount };

// 5. the standard actions wait for the confirmation
log.length = 0;
r = await A.run([{ op: "set_values", values: { customer: "Lipa" } }, { op: "save" }, { op: "submit" }]);
out.unconfirmed = { r, log: log.slice() };
log.length = 0;
r = await A.run(r.rest, { confirmed: true });
out.confirmed = { r, log: log.slice() };
log.length = 0;
const posted2 = make_form({ name: "SI-0003", docstatus: 1 });
set_form(posted2);
r = await A.run([{ op: "cancel" }, { op: "deletion_mark" }], { confirmed: true });
out.cancel = { r, log: log.slice() };

// 6. an error of the core is shown as it is, nothing is repeated
log.length = 0;
set_form(make_form({ name: "SI-0004", save_error: true }));
r = await A.run([{ op: "save" }, { op: "save" }], { confirmed: true });
out.error = { r, log: log.slice(), shown };

// 6b. the form refuses with a red message and never settles; the form asks its own question
log.length = 0;
set_form(make_form({ name: "SI-0008", never_settles: "mandatory" }));
out.mandatory = { r: await A.run([{ op: "save" }], { confirmed: true }), log: log.slice() };
log.length = 0;
set_form(make_form({ name: "SI-0009", never_settles: "dialog" }));
out.dialog = { r: await A.run([{ op: "submit" }, { op: "show_desktop" }], { confirmed: true }), log: log.slice() };
out.msgprint_restored = frappe.msgprint.toString().includes("shown.push");

// 7. nothing is bypassed: a read only field, an unknown field, a table, a posted document
log.length = 0;
set_form(make_form({ name: "SI-0005", amount_ro: true }));
out.read_only = await A.run([{ op: "set_values", values: { amount: 1 } }]);
out.unknown = await A.run([{ op: "set_values", values: { posting_date: "2026-12-21", nope: 1 } }]);
out.table = await A.run([{ op: "set_values", values: { items: [] } }]);
out.sets_after_errors = log.filter((l) => l.startsWith("set:"));
set_form(make_form({ name: "SI-0006", docstatus: 1 }));
out.posted_edit = await A.run([{ op: "set_values", values: { amount: 1 } }]);
out.unknown_op = await A.run([{ op: "drop_database" }]);

// 8. a choice of one of the buttons fills the field
log.length = 0;
set_form(make_form({ name: "SI-0007" }));
out.pick = { label: await A.pick("customer", "Romashka LLC"), log: log.slice() };

console.log(JSON.stringify(out));
