// REST client of a HiveFirm site (/api/method, /api/resource) for the e2e scenarios and the site preparation.
// Plain fetch with the session cookie: works in the test runner, in fixtures and in prepare.js alike.
const crypto = require("crypto");

class ApiError extends Error {
	constructor(message, status, body) {
		super(message);
		this.status = status;
		this.body = body;
	}
}

class Api {
	constructor(base) {
		this.base = base.replace(/\/$/, "");
		this.cookie = "";
	}

	async login(usr, pwd) {
		await this.request("POST", "/api/method/login", { usr, pwd });
		return this;
	}

	async request(method, path, body) {
		const headers = { Accept: "application/json" };
		if (this.cookie) headers.Cookie = this.cookie;
		if (body !== undefined) headers["Content-Type"] = "application/json";
		const res = await fetch(this.base + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
		const sid = (res.headers.getSetCookie?.() || []).map((c) => c.split(";")[0]).find((c) => c.startsWith("sid="));
		if (sid) this.cookie = sid;
		const text = await res.text();
		let data;
		try {
			data = JSON.parse(text);
		} catch (e) {
			data = { raw: text };
		}
		if (!res.ok) throw new ApiError(`${method} ${path}: ${res.status} ${server_error(data) || text.slice(0, 300)}`, res.status, data);
		return data;
	}

	// whitelisted method: api.call("frappe.client.get_count", { doctype: "User" })
	async call(method, args = {}) {
		return (await this.request("POST", `/api/method/${method}`, args)).message;
	}

	async get_doc(doctype, name) {
		return (await this.request("GET", `/api/resource/${enc(doctype)}/${enc(name)}`)).data;
	}

	async insert(doc) {
		const { doctype, ...fields } = doc;
		return (await this.request("POST", `/api/resource/${enc(doctype)}`, fields)).data;
	}

	async update(doctype, name, fields) {
		return (await this.request("PUT", `/api/resource/${enc(doctype)}/${enc(name)}`, fields)).data;
	}

	async delete(doctype, name) {
		return this.request("DELETE", `/api/resource/${enc(doctype)}/${enc(name)}`);
	}

	async list(doctype, { filters = {}, fields = ["name"], limit = 0, order_by } = {}) {
		const q = new URLSearchParams({ filters: JSON.stringify(filters), fields: JSON.stringify(fields), limit_page_length: String(limit) });
		if (order_by) q.set("order_by", order_by);
		return (await this.request("GET", `/api/resource/${enc(doctype)}?${q}`)).data;
	}

	async exists(doctype, filters) {
		const rows = await this.list(doctype, { filters, limit: 1 });
		return rows.length ? rows[0].name : null;
	}

	// the record found by filters, or a new one from doc: preparation and test data stay idempotent
	async ensure(filters, doc) {
		const name = await this.exists(doc.doctype, filters);
		return name ? this.get_doc(doc.doctype, name) : this.insert(doc);
	}

	// save + submit (проведення) of a new document through the API
	async submit(doc) {
		const saved = doc.name ? doc : await this.insert(doc);
		return this.call("frappe.client.submit", { doc: { ...saved, doctype: doc.doctype } });
	}
}

function enc(v) {
	return encodeURIComponent(v);
}

function server_error(data) {
	try {
		if (data.exception) return String(data.exception).split("\n")[0];
		if (data._server_messages) return JSON.parse(data._server_messages).map((m) => JSON.parse(m).message).join("; ");
		if (data.exc) return JSON.parse(data.exc)[0].trim().split("\n").slice(-1)[0];
	} catch (e) {}
	return "";
}

// unique prefix of the test data of one run: scenarios stay independent and repeatable on the same site
function make_tag(prefix = "E2E") {
	return `${prefix}-${Date.now().toString(36).toUpperCase()}${crypto.randomBytes(2).toString("hex").toUpperCase()}`;
}

module.exports = { Api, ApiError, make_tag };
