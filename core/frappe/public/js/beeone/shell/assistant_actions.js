// The AI assistant: the description of the active window that goes with a phrase, and the executor of the actions
// the assistant returns. The actions work in the ordinary windows of the shell and through the ordinary actions of
// the forms: nothing is bypassed and nothing is retried. Saving, posting, cancelling and the deletion mark run only
// when the caller says the user pressed the confirmation button (`confirmed`).
// The file has no imports: it uses the globals `frappe`, `beeone`, `__` and can be loaded on its own.

const GATED = new Set(["save", "submit", "cancel", "deletion_mark"]);
const NO_VALUE = new Set([
	"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Image", "Heading", "Fold",
	"Table", "Table MultiSelect", "Password", "Signature", "Geolocation", "Barcode", "Attach", "Attach Image",
]);
const TABLES = new Set(["Table", "Table MultiSelect"]);
const CHECKED_TYPES = new Set(["Link", "Dynamic Link", "Select"]);
const WAIT_MS = 8000;
const STEP_MS = 60;
const MAX_TEXT = 200;
const POSTING = "frappe.beeone.registers.posting.";
// the actions that put a window of the desk in front of the user (the chat may then step aside on a phone)
const OPENING = new Set(["open_list", "open_doc", "open_page", "open_report", "new_doc", "basis"]);

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const norm = (s) => String(s == null ? "" : s).toLowerCase().replace(/[\s_-]+/g, "-");
const plain = (html) =>
	String(html == null ? "" : html)
		.replace(/<\/(p|div|li|ul|tr)>|<br\s*\/?>/gi, " ")
		.replace(/<[^>]*>/g, "")
		.replace(/\s+/g, " ")
		.trim();

// a bounded wait while an action runs (the user is waiting for it); there is nothing in the background
async function until(test, ms = WAIT_MS) {
	const end = Date.now() + ms;
	for (;;) {
		const v = test();
		if (v) return v;
		if (Date.now() >= end) return null;
		await wait(STEP_MS);
	}
}

// the server calls of the field handlers that were started by a change are finished
async function idle(ms = WAIT_MS) {
	await wait(0);
	await until(() => !(frappe.request && frappe.request.ajax_count), ms);
	await wait(0);
}

export function is_gated(action) {
	return !!action && GATED.has(action.op);
}

// ------------------------------------------------------------------ the active window

function windows() {
	return beeone.shell.windows;
}

function active_win() {
	const W = windows();
	const win = W.wins.active && W.wins.map.get(W.wins.active);
	return win && !win.parked && win.state !== "minimized" ? win : null;
}

export function active_frm() {
	const win = active_win();
	const frm = win && win.kind === "form" && win.page && win.page.frm;
	return frm && frm.doc ? frm : null;
}

function short(v) {
	if (typeof v === "string") return v.length > MAX_TEXT ? v.slice(0, MAX_TEXT) : v;
	return v;
}

// {"window": {...}} of the contract of api.command: the head fields of a form without tables, the row count of every table
export function window_context() {
	const none = { window: { type: "none" } };
	const win = active_win();
	if (!win) return none;
	if (win.kind === "form") {
		const frm = win.page && win.page.frm;
		if (!frm || !frm.doc) return none;
		const values = {};
		const tables = {};
		((frm.meta && frm.meta.fields) || []).forEach((df) => {
			const v = frm.doc[df.fieldname];
			if (TABLES.has(df.fieldtype)) tables[df.fieldname] = Array.isArray(v) ? v.length : 0;
			else if (!NO_VALUE.has(df.fieldtype) && v !== undefined && v !== null && v !== "") values[df.fieldname] = short(v);
		});
		return {
			window: {
				type: "form",
				doctype: frm.doctype,
				name: frm.doc.name,
				is_new: !!frm.is_new(),
				docstatus: Number(frm.doc.docstatus || 0),
				values,
				tables,
			},
		};
	}
	if (win.kind === "report") return { window: { type: "report", report: String(win.route[1] || "") } };
	if (win.kind === "list") return { window: { type: "list", doctype: String(win.route[1] || "") } };
	return none;
}

// the state of the active window as a string: the confirmation is valid while it is the same
export function fingerprint() {
	return JSON.stringify(window_context().window);
}

// ------------------------------------------------------------------ helpers of the actions

function need_form(a) {
	const frm = active_frm();
	if (!frm) throw new Error(__("Open the document first"));
	if (a.doctype && a.doctype !== frm.doctype) throw new Error(__("The open document is {0}, not {1}", [__(frm.doctype), __(a.doctype)]));
	if (a.name && !frm.is_new() && a.name !== frm.doc.name) throw new Error(__("The open document is {0}, not {1}", [frm.doc.name, a.name]));
	return frm;
}

function perm_of(frm) {
	return (beeone.form && beeone.form.perm(frm)) || (frm.perm && frm.perm[0]) || {};
}

// frm.set_value one field at a time in the order of the fields of the metadata, each one finished before the next:
// the handlers of the field change (on the server too) work as when the user types
async function set_fields(frm, values) {
	const fields = (frm.meta && frm.meta.fields) || [];
	const names = Object.keys(values || {});
	names.forEach((n) => {
		const df = fields.find((f) => f.fieldname === n);
		if (!df) throw new Error(__("The form has no field {0}", [n]));
		if (TABLES.has(df.fieldtype)) throw new Error(__("The assistant does not fill the table {0}", [__(df.label || n)]));
	});
	names.sort((x, y) => fields.findIndex((f) => f.fieldname === x) - fields.findIndex((f) => f.fieldname === y));
	for (const n of names) {
		const df = fields.find((f) => f.fieldname === n);
		const field = frm.fields_dict && frm.fields_dict[n];
		if (field && field.disp_status && field.disp_status !== "Write") throw new Error(__("The field {0} cannot be changed", [__(df.label || n)]));
		await frm.set_value(n, values[n]);
		await idle();
		if (CHECKED_TYPES.has(df.fieldtype) && values[n] !== "" && String(frm.doc[n] == null ? "" : frm.doc[n]) !== String(values[n])) {
			throw new Error(__("The value {0} was not accepted by the field {1}", [values[n], __(df.label || n)]));
		}
	}
}

async function open_route(route, test) {
	await frappe.set_route(...route);
	const ok = await until(test);
	if (!ok) throw new Error(__("The window did not open"));
	await idle();
}

// ------------------------------------------------------------------ the actions

const OPS = {
	async open_list(a) {
		if (!a.doctype) throw new Error(__("The list is not named"));
		frappe.route_options = a.filters && Object.keys(a.filters).length ? Object.assign({}, a.filters) : null;
		await open_route(["List", a.doctype], () => {
			const w = active_win();
			return w && w.kind === "list" && norm(w.route[1]) === norm(a.doctype) && w.page;
		});
		return __("Opened the list {0}", [a.title || __(a.doctype)]);
	},

	async open_doc(a) {
		if (!a.doctype || !a.name) throw new Error(__("The document is not named"));
		await open_route(["Form", a.doctype, a.name], () => {
			const f = active_frm();
			return f && f.doctype === a.doctype && f.doc.name === a.name;
		});
		return __("Opened {0} {1}", [__(a.doctype), a.name]);
	},

	async open_page(a) {
		if (!a.page || !/^[A-Za-z0-9_\-/]+$/.test(a.page)) throw new Error(__("The page is not named"));
		await frappe.set_route(...a.page.split("/").filter(Boolean));
		await idle();
		// the title of the page as the user sees it, never its identifier
		const win = active_win();
		return __("Opened the page {0}", [a.title || (win && win.title) || __(a.page)]);
	},

	async open_report(a) {
		if (!a.report) throw new Error(__("The report is not named"));
		frappe.route_options = a.filters && Object.keys(a.filters).length ? Object.assign({}, a.filters) : null;
		await open_route(["query-report", a.report], () => {
			const w = active_win();
			return w && (w.kind === "report" || w.kind === "list") && norm(w.route[1]) === norm(a.report) && w.page;
		});
		return __("Opened the report {0}", [a.title || __(a.report)]);
	},

	async new_doc(a) {
		if (!a.doctype) throw new Error(__("The document type is not named"));
		const prev = active_frm();
		await frappe.new_doc(a.doctype);
		const frm = await until(() => {
			const f = active_frm();
			return f && f.doctype === a.doctype && f.is_new() && (!prev || f.doc.name !== prev.doc.name) ? f : null;
		});
		if (!frm) throw new Error(__("The form did not open"));
		await set_fields(frm, a.values);
		return __("New {0}", [__(a.doctype)]);
	},

	async set_values(a) {
		const frm = need_form(a);
		if (!(Number(frm.doc.docstatus || 0) === 0 || (beeone.form && beeone.form.posted_edit && beeone.form.posted_edit(frm)))) {
			throw new Error(__("The document is posted: its fields cannot be changed"));
		}
		await set_fields(frm, a.values);
		return __("Filled in {0}", [Object.keys(a.values || {}).length]);
	},

	// the standard actions of the form bar, after the confirmation button of the chat
	async save(a) {
		const frm = need_form(a);
		const perm = perm_of(frm);
		if (!perm.write || frm.save_disabled) throw new Error(__("You may not change this document"));
		const ds = Number(frm.doc.docstatus || 0);
		if (ds === 2) throw new Error(__("A cancelled document cannot be saved"));
		if (ds === 1 && !(beeone.form && beeone.form.posted_edit && beeone.form.posted_edit(frm))) throw new Error(__("A posted document cannot be saved: cancel the posting first"));
		await frm.save(ds === 1 ? "Update" : "Save");
		return __("Saved {0}", [frm.doc.name]);
	},

	async submit(a) {
		const frm = need_form(a);
		const perm = perm_of(frm);
		if (!perm.submit) throw new Error(__("You may not post this document"));
		if (Number(frm.doc.docstatus || 0) !== 0) throw new Error(__("Only a document that is not posted can be posted"));
		await frm.save("Submit");
		return __("Posted {0}", [frm.doc.name]);
	},

	async cancel(a) {
		const frm = need_form(a);
		if (!perm_of(frm).cancel) throw new Error(__("You may not cancel the posting of this document"));
		if (Number(frm.doc.docstatus || 0) !== 1) throw new Error(__("Only a posted document can be unposted"));
		await frappe.xcall(POSTING + "unpost_document", { doctype: frm.doctype, name: frm.doc.name });
		await frm.reload_doc();
		return __("Posting of {0} is cancelled", [frm.doc.name]);
	},

	async deletion_mark(a) {
		const frm = need_form(a);
		if (frm.is_new() || !(frappe.meta.has_field(frm.doctype, "deletion_mark") || frm.doc.deletion_mark !== undefined)) {
			throw new Error(__("This document has no deletion mark"));
		}
		const was = !!frm.doc.deletion_mark;
		await frappe.xcall(POSTING + "toggle_deletion_mark", { doctype: frm.doctype, name: frm.doc.name });
		await frm.reload_doc();
		return was ? __("The deletion mark of {0} is removed", [frm.doc.name]) : __("{0} is marked for deletion", [frm.doc.name]);
	},

	// the standard "Create on the basis"; unsaved edits are not saved silently here
	async basis(a) {
		const frm = need_form({});
		if (frm.is_dirty()) throw new Error(__("Save the document first, then create on the basis"));
		const entries = (beeone.basis && beeone.basis.entries(frm)) || [];
		const entry = entries.find((e) => (a.doctype && e.target === a.doctype) || (a.name && e.label === a.name));
		if (!entry) throw new Error(__("This document cannot create {0} on the basis", [__(a.doctype || a.name || "")]));
		if ((entry.submitted || entry.submit_first) && frm.doc.docstatus !== 1) throw new Error(__("Post the document first"));
		await beeone.basis.create(frm, entry);
		const next = await until(() => {
			const f = active_frm();
			return f && f !== frm ? f : null;
		});
		if (!next) throw new Error(__("The form did not open"));
		return __("Created on the basis: {0}", [__(next.doctype)]);
	},

	// the standard print menu: one of its formats
	async print(a) {
		const frm = need_form({});
		if (frm.is_new() || !frappe.model.can_print_doc(frm)) throw new Error(__("This document cannot be printed"));
		const formats = frm.get_print_menu_formats ? await frm.get_print_menu_formats() : frappe.meta.get_print_formats(frm.doctype);
		if (!formats || !formats.length) throw new Error(__("No print formats available"));
		let name = formats.find((f) => f === a.name || __(f) === a.name);
		if (a.name && !name) throw new Error(__("The print form {0} was not found", [a.name]));
		if (!name) name = formats.includes(frm.meta.default_print_format) ? frm.meta.default_print_format : formats[0];
		if (frm.open_print_format) frm.open_print_format(name);
		else frm.print_doc(name);
		return __("Print form {0}", [__(name)]);
	},

	async close_window() {
		const win = active_win();
		if (!win) throw new Error(__("No window is open"));
		windows().close(win.key);
		return __("Closed the window {0}", [win.title || ""]);
	},

	async show_desktop() {
		windows().show_desktop();
		return __("Showed the desktop");
	},

	async show_movements(a) {
		const frm = need_form(a);
		if (Number(frm.doc.docstatus || 0) !== 1 || frm.is_new()) throw new Error(__("The document is not posted: it has no movements"));
		if (!(beeone.registers && beeone.registers.show_movements)) throw new Error(__("Movements are not available"));
		beeone.registers.show_movements(frm);
		return __("Movements of {0}", [frm.doc.name]);
	},
};

// the text of the error: what the core said (it shows it in its own message too), else the text of the error
function error_text(e, said) {
	const own = said.filter(Boolean).join("\n");
	if (own) return own;
	if (e && e.message) return plain(e.message);
	if (typeof e === "string" && e) return plain(e);
	return __("The action was not done");
}

// Runs the actions one after another. Stops at the first action that needs the confirmation (when not `confirmed`),
// at the first error, and when the form itself asks the user a question (its own dialog: the action goes on there).
// Returns {done: [text], error: text|null, rest: [actions not run], opened: a window was opened by the actions}.
export async function run(actions, { confirmed = false } = {}) {
	const done = [];
	const said = [];
	let signal = null;
	let opened = false;
	const original = { msgprint: frappe.msgprint, confirm: frappe.confirm };
	// The core's own messages and questions are only listened to: they still show as always.
	// A red message means the core refused the action (a form save then neither resolves nor rejects); a question
	// of the form means the action waits for the user there.
	frappe.msgprint = function (m) {
		const text = plain(m && typeof m === "object" ? m.message : m);
		if (text) said.push(text);
		if (signal && m && typeof m === "object" && m.indicator === "red") signal({ refused: true });
		return original.msgprint.apply(this, arguments);
	};
	frappe.confirm = function () {
		if (signal) signal({ asked: true });
		return original.confirm.apply(this, arguments);
	};
	try {
		for (let i = 0; i < actions.length; i++) {
			const a = actions[i] || {};
			if (is_gated(a) && !confirmed) return { done, error: null, rest: actions.slice(i), opened };
			const fn = OPS[a.op];
			if (!fn) return { done, error: __("The assistant asked for an action that is not known: {0}", [String(a.op)]), rest: [], opened };
			said.length = 0;
			const stop = new Promise((resolve) => (signal = resolve));
			try {
				const r = await Promise.race([fn(a).then((label) => ({ label })), stop]);
				if (r.refused) return { done, error: error_text(null, said), rest: [], opened };
				if (r.asked) {
					done.push(__("The form asks for your confirmation: answer it there"));
					return { done, error: null, rest: [], opened: false };
				}
				done.push(r.label);
				if (OPENING.has(a.op)) opened = true;
			} catch (e) {
				return { done, error: error_text(e, said), rest: [], opened };
			} finally {
				signal = null;
			}
		}
		return { done, error: null, rest: [], opened };
	} finally {
		frappe.msgprint = original.msgprint;
		frappe.confirm = original.confirm;
	}
}

// a pick from the buttons of an unresolved field: the value goes to the field of the open form
export async function pick(field, value) {
	const frm = active_frm();
	if (!frm) throw new Error(__("Open the document first"));
	const r = await run([{ op: "set_values", doctype: frm.doctype, values: { [field]: value } }]);
	if (r.error) throw new Error(r.error);
	return r.done[0];
}
