// Helpers of section 15 «Адміністрування і права» and the non-functional scenarios (ADM-01…07, NF-01…03).
// Added to the frame, nothing of the other helpers is changed.
const { expect } = require("@playwright/test");
const { Api } = require("./api");
const { ENV } = require("./env");

const PASSWORD = "E2e-Adm-Pass-1";

// a user of the test (System User) with only the given roles; returns his REST client.
// The roles are put directly: a scenario that checks how a group gives them does this only when the group did not.
async function make_user(admin, email, roles = [], password = PASSWORD) {
	const fields = { first_name: "Користувач", last_name: email.split("@")[0], enabled: 1, user_type: "System User", language: "uk", send_welcome_email: 0 };
	if (!(await admin.exists("User", { name: email }))) await admin.insert({ doctype: "User", email, ...fields });
	await admin.update("User", email, { ...fields, new_password: password });
	if (roles.length) await admin.update("User", email, { roles: roles.map((role) => ({ role })) });
	return new Api(ENV.url).login(email, password);
}

// the page works as another user from now on (the cookie of the page is replaced)
async function login_as(page, email, password = PASSWORD) {
	await page.context().clearCookies();
	const res = await page.request.post("/api/method/login", { form: { usr: email, pwd: password } });
	expect(res.ok(), `login of ${email}`).toBeTruthy();
}

// the roles a user has through «Has Role» (without the automatic ones)
async function roles_of(admin, email) {
	return (await admin.get_doc("User", email)).roles.map((r) => r.role);
}

// the answer of an API call as { ok, status, text }: a refusal is data of a scenario, not an exception
async function attempt(fn) {
	try {
		return { ok: true, value: await fn() };
	} catch (e) {
		return { ok: false, status: e.status, text: e.message };
	}
}

module.exports = { PASSWORD, make_user, login_as, roles_of, attempt };

// uploads a CSV as a private file of the site; returns its file_url (multipart: the REST client sends JSON only)
async function upload_csv(admin, name, text) {
	const fd = new FormData();
	fd.append("file", new Blob([text], { type: "text/csv" }), name);
	fd.append("is_private", "1");
	const res = await fetch(`${admin.base}/api/method/upload_file`, { method: "POST", headers: { Cookie: admin.cookie }, body: fd });
	if (!res.ok) throw new Error(`upload_file: ${res.status}`);
	return (await res.json()).message.file_url;
}

Object.assign(module.exports, { upload_csv });

// ---------------------------------------------------------------- volume for NF-02

// runs `fn(i)` for i in 0..count-1 with `width` calls at a time
async function pool(count, width, fn) {
	let next = 0;
	await Promise.all(Array.from({ length: Math.min(width, count) }, async () => { for (let i = next++; i < count; i = next++) await fn(i); }));
}

// a call that lost to a concurrent update of the document counter (the numbering of parallel calls) is repeated
async function retry(fn, times = 12) {
	for (let i = 0; ; i++) {
		try {
			return await fn();
		} catch (e) {
			if (i >= times || !/SerializationFailure|concurrent update|Deadlock|TimestampMismatch|QueryTimeout/i.test(e.message)) throw e;
			await new Promise((r) => setTimeout(r, 200 + Math.random() * 600));
		}
	}
}

// the record of a catalog found by a field, or a new one from make()
async function find_or_make(api, doctype, filters, make) {
	const name = await api.exists(doctype, filters);
	return name ? api.get_doc(doctype, name) : make();
}

// the documents of the performance scenario stay on the site between runs: a run only tops them up to the asked numbers
// (draft customer orders for the list; posted purchase receipts for the movements of the reports). Its own counterparties
// and item have fixed names and are found by them, never by what the site happens to hold. Returns the sizes the run measured on.
async function ensure_volume(api, { orders, posted }) {
	const { refs, make_counterparty, make_contract, make_item, make_supplier, post_purchase_receipt, goods_row } = require("./data");
	const r = await refs(api);
	const cp = await find_or_make(api, "Counterparty", { counterparty_name: "Контрагент NF-02 обсяг" }, () => make_counterparty(api, "NF-02", { counterparty_name: "Контрагент NF-02 обсяг" }));
	const contract = (await api.list("Counterparty Contract", { filters: { counterparty: cp.name, organization: r.organization }, limit: 1, fields: ["name"] }))[0] || (await make_contract(api, cp.name, r.organization));
	const item = await find_or_make(api, "Item", { item_name: "Товар NF-02 обсяг" }, () => make_item(api, "NF-02", { item_name: "Товар NF-02 обсяг" }));
	const rate = (await api.get_doc("VAT Rate", r.vat_rate)).rate;
	const line = { item: item.name, qty: 1, uom_doctype: "UOM", uom: item.stock_uom, price: 100, amount: 100, vat_rate: r.vat_rate, vat_amount: rate, total: 100 + rate };
	const order = () => ({
		doctype: "Customer Order", counterparty: cp.name, contract: contract.name, organization: r.organization, department: r.department, order_state: r.customer_order_state,
		currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", inventory: [{ ...line }],
	});
	const count = (doctype, filters = {}) => api.call("frappe.client.get_count", { doctype, filters });
	const have = await count("Customer Order", { counterparty: cp.name });
	const batch = 100;
	await pool(Math.ceil(Math.max(0, orders - have) / batch), 1, () => retry(() => api.call("frappe.client.insert_many", { docs: JSON.stringify(Array.from({ length: batch }, order)) })));

	const supplier = await find_or_make(api, "Counterparty", { counterparty_name: "Постачальник NF-02 обсяг" }, async () => (await make_supplier(api, "NF-02", { counterparty_name: "Постачальник NF-02 обсяг" })).counterparty);
	const s_contract = (await api.list("Counterparty Contract", { filters: { counterparty: supplier.name, organization: r.organization }, limit: 1, fields: ["name"] }))[0] || (await make_contract(api, supplier.name, r.organization, { contract_kind: "with_supplier" }));
	const sup = { counterparty: supplier, contract: s_contract };
	const have_posted = await count("Purchase Receipt", { counterparty: supplier.name, docstatus: 1 });
	let n = have_posted;
	await pool(Math.max(0, posted - have_posted), 1, () => retry(() => post_purchase_receipt(api, `NF02-${Date.now().toString(36)}-${n++}`, sup, [{ item: item.name, qty: 1, price: 10 }], { inventory: [goods_row(r, item.name, 1, 10, { uom: item.stock_uom })] })));
	return { cp: cp.name, orders: await count("Customer Order"), orders_own: await count("Customer Order", { counterparty: cp.name }), posted: await count("Purchase Receipt", { docstatus: 1 }) };
}

Object.assign(module.exports, { pool, ensure_volume });

// ---------------------------------------------------------------- dark theme (NF-03)

// readability of what is shown in `selector` (the whole page by default): the text whose colour against its real background
// (the semi-transparent layers composed) has a contrast below `min` (WCAG: 4.5 for the text, 3 for large text and the signs),
// and the big light patches (a light panel left in the dark theme). Disabled controls and placeholders are not read: WCAG exempts them.
function contrast_report(page, { selector = "body", min = 3 } = {}) {
	return page.evaluate(
		([sel, min_ratio]) => {
			const parse = (c) => {
				const m = c.match(/rgba?\(([^)]+)\)/);
				if (!m) return null;
				const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
				return { r, g, b, a };
			};
			const lum = ({ r, g, b }) => {
				const f = (v) => ((v /= 255) <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4));
				return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
			};
			const over = (top, bottom) => {
				const a = top.a + bottom.a * (1 - top.a);
				const mix = (t, b) => (t * top.a + b * bottom.a * (1 - top.a)) / (a || 1);
				return { r: mix(top.r, bottom.r), g: mix(top.g, bottom.g), b: mix(top.b, bottom.b), a };
			};
			// the real background of an element: the layers from the root down to it, composed
			const background = (el) => {
				const layers = [];
				for (let n = el; n; n = n.parentElement) {
					const cs = getComputedStyle(n);
					if (cs.backgroundImage !== "none" && /gradient|url/.test(cs.backgroundImage)) return null; // not measured
					const c = parse(cs.backgroundColor);
					if (c && c.a > 0) layers.push(c);
					if (c && c.a >= 1) break;
				}
				return layers.reduceRight((below, layer) => over(layer, below), { r: 255, g: 255, b: 255, a: 1 });
			};
			const root = document.querySelector(sel) || document.body;
			const low = [], patches = [];
			const seen = new Set();
			const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
			for (let n = walker.nextNode(); n; n = walker.nextNode()) {
				const el = n.parentElement;
				const text = n.textContent.trim();
				if (!text || !el || !el.offsetParent || seen.has(el) || el.closest("script,style,[disabled],.disabled,.like-disabled-input,svg")) continue;
				const cs = getComputedStyle(el);
				if (cs.visibility === "hidden" || +cs.opacity === 0) continue;
				const fg = parse(cs.color), bg = background(el);
				if (!fg || !bg) continue;
				seen.add(el);
				const f = over(fg, bg);
				const [l1, l2] = [lum(f), lum(bg)].sort((x, y) => y - x);
				const ratio = (l1 + 0.05) / (l2 + 0.05);
				if (ratio < min_ratio) low.push({ text: text.slice(0, 40), ratio: Math.round(ratio * 100) / 100, color: cs.color, bg: `rgb(${Math.round(bg.r)}, ${Math.round(bg.g)}, ${Math.round(bg.b)})`, el: el.tagName.toLowerCase() + "." + String(el.className).split(" ")[0] });
			}
			for (const el of root.querySelectorAll("*")) {
				if (!el.offsetParent) continue;
				const r = el.getBoundingClientRect();
				if (r.width < 200 || r.height < 40) continue;
				const bg = parse(getComputedStyle(el).backgroundColor);
				if (bg && bg.a > 0.9 && lum(bg) > 0.6) patches.push({ el: el.tagName.toLowerCase() + "." + String(el.className).split(" ")[0], bg: `rgb(${bg.r}, ${bg.g}, ${bg.b})`, size: `${Math.round(r.width)}×${Math.round(r.height)}` });
			}
			return { low, patches, background: getComputedStyle(document.body).backgroundColor, theme: document.documentElement.getAttribute("data-theme") };
		},
		[selector, min]
	);
}

Object.assign(module.exports, { contrast_report });
