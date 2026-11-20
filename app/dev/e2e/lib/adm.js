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
