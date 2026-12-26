# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""Demo mode of a site (T-2780). Country neutral.

A site with `beeone_demo_mode: 1` in its site_config is a public demo: one shared demo user, no login form, demo data
that is reset every night. Without the flag nothing here acts (every entry point checks it first).

- Entry: a guest who opens a page (`/`, `/login`, `/demo`, `/desk`…) is logged in as the demo user
  (`beeone_demo_user` of the site_config) and sent to the desk. `/login?demo=0` keeps the login form for the
  administrator. Logins are limited per IP address.
- Restrictions (checked on the server, for every user except Administrator): the doctypes of users, roles, system
  settings, keys and integrations are not written; the whitelisted methods of passwords, backups and mail (not AI: T-3115) and the
  integrations are refused (`frappe.is_whitelisted` calls `check_method`); mail is muted; outgoing HTTP is refused;
  uploaded files are limited by size and type; heavy calls and the API are limited per IP address.
- Reset: the records the visitors created are logged (`__beeone_demo_created`); the nightly job (03:00 of the site
  time zone) deletes them, deletes the demo data of every provider (`frappe.beeone.demo`) and generates it again with
  the dates of today. `bench --site S beeone demo-reset` runs it at once.
- Setup: `bench --site S beeone setup-demo` turns the mode on, creates the demo user, loads the demo data and marks
  the first run done.

An app plugs in with the hook `beeone_demo_site` (dotted paths to fn() -> dict; lists are joined):

	{
		"user": {"email": ..., "first_name": ..., "last_name": ...},  # the demo user
		"grant": fn(user) -> None,        # gives the demo user its roles
		"blocked_doctypes": [...],        # the visitors do not write them
		"blocked_delete": [...],          # the visitors do not delete them
		"blocked_methods": [pattern],     # fnmatch patterns of `module.function` / `module.Class.method`
		"heavy_methods": [pattern],       # limited per IP address
		"scale": "medium",                # scale of the demo data of every provider
		"signup_url": "https://...",      # the button of the banner
		"desk_widgets": [{"type": ..., "size": "l", "options": {}}],  # the widgets of the first desk of a visitor
	}
"""

import fnmatch
import os
import time

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

FLAG = "beeone_demo_mode"
USER_KEY = "beeone_demo_user"
HOOK = "beeone_demo_site"
STORE = "__beeone_demo_created"
RESET_JOB = "beeone_demo_reset"
RESETTING_KEY = "beeone_demo_resetting"
DEFAULT_USER = "demo@example.com"
# the paths of the site that open a page: a guest is logged in as the demo user there
SKIP_PREFIXES = ("/api/", "/assets/", "/files/", "/private/", "/socket.io", "/.well-known/", "/backups", "/website_script")
ENTRY_PATHS = ("/", "/login", "/demo", "/app", "/desk", "/index")
# per IP address: (count, seconds); the site_config key `beeone_demo_limits` overrides them
LIMITS = {"login": (30, 600), "api": (900, 60), "heavy": (40, 60)}
MAX_FILE_SIZE = 2 * 1024 * 1024
FILE_TYPES = ("png", "jpg", "jpeg", "gif", "webp", "svg", "pdf", "txt", "csv", "xlsx", "xls", "ods", "docx", "odt", "xml",
	"json", "zip")

BLOCKED_DOCTYPES = (
	# users, roles and rights
	"User", "Role", "Has Role", "Role Profile", "Module Profile", "User Permission", "User Group", "Custom DocPerm",
	"DocPerm", "DocShare", "User Type", "User Invitation", "OAuth Client", "OAuth Bearer Token", "Social Login Key",
	"LDAP Settings", "Connected App", "Token Cache",
	# system settings and customization
	"System Settings", "Website Settings", "Navbar Settings", "Domain Settings", "Installed Applications", "Log Settings",
	"Security Settings", "Scheduled Job Type", "DocType", "Customize Form", "Custom Field", "Property Setter",
	"Server Script", "Client Script", "Print Format Field Template", "Package", "Module Def",
	# mail, messages and the outside world
	"Email Account", "Email Domain", "Email Queue", "Notification", "Auto Email Report", "SMS Settings", "Webhook",
	"Push Notification Settings", "Data Import", "Data Export",
	# backups
	"S3 Backup Settings", "Dropbox Settings", "Google Drive", "Google Settings",
	# the installation: key, subscription, AI, the first run
	"BeeOne Account", "AI Assistant Settings", "Site Setup State",
)
BLOCKED_METHODS = (
	"frappe.core.doctype.user.user.update_password",
	"frappe.core.doctype.user.user.reset_password",
	"frappe.core.doctype.user.user.change_password",
	"frappe.core.doctype.user.user.generate_keys",
	"frappe.core.doctype.user.user.remove_password",
	"frappe.core.doctype.user.user.impersonate",
	"frappe.core.doctype.user.user.sign_up",
	"frappe.core.doctype.user.user.reset_otp_secret",
	"frappe.core.doctype.user.user.User.*",
	"frappe.core.doctype.role.*",
	"frappe.core.doctype.system_settings.*",
	"frappe.core.doctype.data_import.*",
	"frappe.core.doctype.sms_settings.*",
	"frappe.core.doctype.communication.email.*",
	"frappe.desk.page.backups.*",
	"frappe.desk.page.setup_wizard.*",
	"frappe.utils.backups.*",
	"frappe.integrations.*",
	"frappe.email.doctype.*",
	"frappe.email.queue.*",
	"frappe.email.inbox.*",
	"frappe.beeone_core.doctype.ai_*",
	"frappe.beeone.setup.*",
	"frappe.beeone.subscription.*",
	"frappe.beeone.demo_mode.*",
)
HEAVY_METHODS = (
	"frappe.desk.query_report.*",
	"frappe.desk.reportview.export_query",
	"frappe.beeone.report_engine.*",
	"frappe.beeone.report_export.*",
	"frappe.beeone.print.*",
	"frappe.utils.print_format.*",
)

_http_guarded = False


class DemoRestrictedError(frappe.PermissionError):
	pass


# --------------------------------------------------------------------------- mode


def enabled() -> bool:
	return bool(cint(frappe.conf.get(FLAG)))


def demo_user() -> str:
	return frappe.conf.get(USER_KEY) or ""


def restricted() -> bool:
	"""The restrictions act: demo mode, a user other than Administrator, not the reset itself."""
	if not enabled():
		return False
	flags = frappe.flags
	if flags.in_install or flags.in_migrate or flags.in_patch or flags.beeone_demo_reset:
		return False
	return frappe.session.user != "Administrator"


def deny(message: str | None = None):
	frappe.throw(message or _("This action is not available in the demo version"), DemoRestrictedError,
		title=_("Demo version"))


def site_options() -> dict:
	"""The `beeone_demo_site` hooks of the apps, joined."""
	options = {"blocked_doctypes": [], "blocked_delete": [], "blocked_methods": [], "heavy_methods": []}
	for path in frappe.get_hooks(HOOK):
		found = frappe.get_attr(path)() or {}
		for key, value in found.items():
			if isinstance(options.get(key), list):
				options[key] += list(value or [])
			else:
				options[key] = value
	return options


def _options() -> dict:
	cached = getattr(frappe.local, "beeone_demo_options", None)
	if cached is None:
		cached = site_options()
		cached["blocked_doctypes"] = set(BLOCKED_DOCTYPES) | set(cached["blocked_doctypes"])
		cached["blocked_delete"] = set(cached["blocked_delete"])
		cached["blocked_methods"] = list(BLOCKED_METHODS) + cached["blocked_methods"]
		cached["heavy_methods"] = list(HEAVY_METHODS) + cached["heavy_methods"]
		frappe.local.beeone_demo_options = cached
	return cached


def _matches(path: str, patterns) -> bool:
	return any(fnmatch.fnmatchcase(path, p) for p in patterns)


# --------------------------------------------------------------------------- limits


def _limit(kind: str):
	"""Count a request of `kind` for the IP address; over the limit raises TooManyRequestsError."""
	count, window = (frappe.conf.get("beeone_demo_limits") or {}).get(kind) or LIMITS[kind]
	ip = getattr(frappe.local, "request_ip", None) or "-"
	key = frappe.cache.make_key(f"beeone_demo_rl:{kind}:{ip}:{int(time.time()) // int(window)}")
	value = frappe.cache.incrby(key, 1)
	if value == 1:
		frappe.cache.expire(key, int(window))
	if value > int(count):
		raise frappe.TooManyRequestsError(_("Too many requests to the demo version. Try again in a minute."))


# --------------------------------------------------------------------------- requests


def _redirect(location: str):
	"""A redirect raised from `before_request`: werkzeug renders it, the cookies of the new session are kept."""
	from werkzeug.exceptions import HTTPException
	from werkzeug.utils import redirect

	return HTTPException(response=redirect(location, 302))


def before_request():
	"""Hook `before_request`: the guest is logged in as the demo user; limits; mail and outgoing HTTP off."""
	if not enabled():
		return
	frappe.flags.mute_emails = True
	guard_http()
	request = frappe.local.request
	path = request.path or "/"
	if path.startswith("/api/") or frappe.form_dict.cmd:
		_limit("api")
		if request.method not in ("GET", "HEAD", "OPTIONS") and frappe.cache.get_value(RESETTING_KEY) and restricted():
			deny(_("The demo data is being reset. Try again in a few minutes."))
		return
	if request.method not in ("GET", "HEAD") or path.startswith(SKIP_PREFIXES):
		return
	user, demo = frappe.session.user, demo_user()
	entry = path.rstrip("/") in [p.rstrip("/") for p in ENTRY_PATHS]
	if user == "Guest":
		if path.startswith("/login") and request.args.get("demo") == "0":
			return  # the login form of the administrator
		if not demo or not frappe.db.get_value("User", demo, "enabled"):
			return
		try:
			_limit("login")
		except frappe.TooManyRequestsError:
			from werkzeug.exceptions import TooManyRequests

			raise TooManyRequests(_("Too many requests to the demo version. Try again in a minute."))
		frappe.local.login_manager.login_as(demo)
		frappe.db.commit()  # the session is kept: a GET request is rolled back
		query = request.query_string.decode() if request.query_string else ""
		raise _redirect("/desk" if entry else path + (f"?{query}" if query else ""))
	if user == demo and entry and path.rstrip("/") not in ("/desk", "/app"):
		raise _redirect("/desk")


def before_job():
	"""Hook `before_job`: mail and outgoing HTTP are off in the background jobs of a demo site too."""
	if enabled():
		frappe.flags.mute_emails = True
		guard_http()


def _local_host(url: str) -> bool:
	from urllib.parse import urlparse

	host = (urlparse(str(url)).hostname or "").lower()
	allowed = {"localhost", "127.0.0.1", "::1", *(frappe.conf.get("beeone_demo_allowed_hosts") or [])}
	return host in allowed or (bool(host) and host == _beeone_server_host())


def _beeone_server_host() -> str:
	"""Host of the BeeOne server of the account (AI commands and the subscription are served there)."""
	from urllib.parse import urlparse

	from frappe.beeone import subscription

	try:
		url = frappe.db.get_single_value(subscription.DOCTYPE, "server_url") or subscription.DEFAULT_SERVER
	except Exception:
		url = subscription.DEFAULT_SERVER
	return (urlparse(str(url)).hostname or "").lower()


def guard_http():
	"""Outgoing HTTP (requests) of a demo site is refused (tax service, bank, M.E.Doc, PRRO, messengers), except the BeeOne server (AI)."""
	global _http_guarded
	frappe.flags.beeone_demo_offline = True
	if _http_guarded:
		return
	import requests

	original = requests.Session.request

	def request(self, method, url, *args, **kwargs):
		flags = getattr(frappe.local, "flags", None)
		conf = getattr(frappe.local, "conf", None)
		if flags and flags.get("beeone_demo_offline") and conf and cint(conf.get(FLAG)) and not _local_host(url):
			deny(_("Connections to outside services are turned off in the demo version"))
		return original(self, method, url, *args, **kwargs)

	requests.Session.request = request
	_http_guarded = True


def check_method(method):
	"""Called by `frappe.is_whitelisted` on a demo site: the blocked methods are refused, the heavy ones limited."""
	if not restricted():
		return
	fn = getattr(method, "__func__", method)
	path = f"{getattr(fn, '__module__', '')}.{getattr(fn, '__qualname__', getattr(fn, '__name__', ''))}"
	options = _options()
	if _matches(path, options["blocked_methods"]):
		deny()
	if _matches(path, options["heavy_methods"]):
		_limit("heavy")


# --------------------------------------------------------------------------- documents


def check_doc(doc, method=None):
	"""Hook of every doctype (validate, before_cancel, on_trash): the blocked doctypes and the files."""
	if not restricted():
		return
	options = _options()
	if doc.doctype in options["blocked_doctypes"]:
		deny(_("{0} cannot be changed in the demo version").format(_(doc.doctype)))
	if method == "on_trash" and doc.doctype in options["blocked_delete"]:
		deny(_("{0} cannot be deleted in the demo version").format(_(doc.doctype)))
	if doc.doctype == "File" and method == "validate" and doc.is_new():
		check_file(doc)


def check_file(doc):
	limit = cint(frappe.conf.get("beeone_demo_max_file_size")) or MAX_FILE_SIZE
	if cint(doc.file_size) > limit or len(doc.get("content") or b"") > limit:
		deny(_("Files over {0} MB cannot be uploaded in the demo version").format(round(limit / 1024 / 1024, 1)))
	if (doc.file_url or "").startswith(("http://", "https://")):
		deny(_("Files by link cannot be added in the demo version"))
	name = doc.file_name or os.path.basename(doc.file_url or "")
	extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
	if extension not in FILE_TYPES:
		deny(_("Files of this type cannot be uploaded in the demo version"))


def log_created(doc, method=None):
	"""Hook `after_insert` of every doctype: a record a visitor created is deleted by the next reset."""
	if not restricted() or doc.get("parent") or not _store_exists():
		return
	frappe.db.sql(f"DELETE FROM {_q(STORE)} WHERE {_q('ref_doctype')} = %s AND {_q('ref_name')} = %s",
		(doc.doctype, str(doc.name)))
	frappe.db.sql(f"INSERT INTO {_q(STORE)} ({_q('ref_doctype')}, {_q('ref_name')}, {_q('created')}) VALUES (%s, %s, %s)",
		(doc.doctype, str(doc.name), now_datetime().strftime("%Y-%m-%d %H:%M:%S.%f")))


def _q(name: str) -> str:
	from frappe.beeone import db

	return db.quote(name)


def _store_exists() -> bool:
	cached = getattr(frappe.local, "beeone_demo_store", None)
	if cached is None:
		from frappe.beeone import db

		cached = frappe.local.beeone_demo_store = db.table_exists(STORE)
	return cached


def ensure_store():
	from frappe.beeone import db

	if not db.table_exists(STORE):
		db.ddl(f"CREATE TABLE IF NOT EXISTS {_q(STORE)} ({_q('ref_doctype')} VARCHAR(140) NOT NULL, "
			f"{_q('ref_name')} VARCHAR(140) NOT NULL, {_q('created')} VARCHAR(32) NOT NULL, "
			f"PRIMARY KEY ({_q('ref_doctype')}, {_q('ref_name')}))")
	frappe.local.beeone_demo_store = True


def created_records() -> list[tuple[str, str]]:
	"""The records the visitors created, the newest first."""
	if not _store_exists():
		return []
	return [tuple(r) for r in frappe.db.sql(
		f"SELECT {_q('ref_doctype')}, {_q('ref_name')} FROM {_q(STORE)} ORDER BY {_q('created')} DESC")]


# --------------------------------------------------------------------------- desk layout (T-3096)


def shared_user() -> bool:
	"""The session user is the shared demo user: every visitor works under it, so its desk is not stored on the server."""
	return enabled() and bool(demo_user()) and frappe.session.user == demo_user()


def start_layout() -> dict:
	"""The first desk of a visitor: no windows, the widgets the app gave in `desk_widgets` of the hook."""
	from frappe.beeone import shell

	widgets = [{"id": f"w{i + 1}", "size": "s", "title": "", "options": {}, **w}
		for i, w in enumerate(site_options().get("desk_widgets") or [])]
	return shell.clean_layout({"widgets": widgets, "has_widgets": True})


def reset_layout():
	"""The saved desk of the demo user is deleted: the visitors start from `start_layout` again."""
	from frappe.beeone import shell

	user = demo_user()
	if user:
		table = frappe.qb.Table("__UserSettings")
		frappe.qb.from_(table).delete().where((table.user == user) & (table.doctype == shell.SETTINGS_KEY)).run()


# --------------------------------------------------------------------------- boot


def extend_bootinfo(bootinfo):
	"""The banner of the demo version in the shell. `local_layout`: the shell keeps the desk in the browser."""
	if not enabled() or frappe.session.user == "Guest":
		return
	bootinfo.beeone_demo = {"signup_url": frappe.conf.get("beeone_demo_signup_url") or _options().get("signup_url") or "",
		"local_layout": 1 if shared_user() else 0}


# --------------------------------------------------------------------------- reset


def delete_created() -> dict:
	"""Delete the records of the visitors, the newest first; posted documents are cancelled first.

	A record that cannot be deleted yet (another record of a visitor refers to it) is tried again in the next pass,
	after the others. A record that still fails stays in the journal for the next reset and is written to the Error Log
	with the name of the site and the reason (T-3103)."""
	from frappe.beeone.demo import links_now

	counts, deleted, reasons = {}, set(), {}
	pending = [r for r in created_records()]
	with links_now():
		for _pass in range(5):
			failed = []
			for i, (doctype, name) in enumerate(pending, start=1):
				if not frappe.db.exists("DocType", doctype) or not frappe.db.exists(doctype, name):
					deleted.add((doctype, name))
					continue
				frappe.db.savepoint("beeone_demo_row")
				try:
					doc = frappe.get_doc(doctype, name)
					if doc.docstatus == 1:
						doc.flags.ignore_permissions = True
						doc.cancel()
					if frappe.db.exists(doctype, name):
						frappe.delete_doc(doctype, name, force=1, ignore_permissions=True, delete_permanently=True)
					counts[doctype] = counts.get(doctype, 0) + 1
					deleted.add((doctype, name))
				except Exception as e:
					frappe.db.rollback(save_point="beeone_demo_row")
					failed.append((doctype, name))
					reasons[(doctype, name)] = f"{type(e).__name__}: {e}"
				if i % 50 == 0:
					frappe.db.commit()
			if not failed or len(failed) == len(pending):
				pending = failed
				break
			pending = failed
	if _store_exists():
		# only the deleted rows leave the journal; the others are deleted by the next reset
		for doctype, name in deleted:
			frappe.db.sql(f"DELETE FROM {_q(STORE)} WHERE {_q('ref_doctype')} = %s AND {_q('ref_name')} = %s", (doctype, name))
	frappe.db.commit()
	if pending:
		lines = [f"{doctype} {name}: {reasons.get((doctype, name))}" for doctype, name in pending[:50]]
		frappe.log_error(title=f"beeone demo reset {frappe.local.site}: {len(pending)} visitor records not deleted",
			message="\n".join(lines))
	return {"deleted": counts, "failed": len(pending)}


def reset(scale: str | None = None, seed: int | None = None) -> dict:
	"""Delete what the visitors created and the demo data, then generate the demo data again (dates of today)."""
	from frappe.beeone import demo

	if not enabled():
		frappe.throw(_("The site is not in demo mode"))
	frappe.set_user("Administrator")
	frappe.flags.beeone_demo_reset = True
	frappe.cache.set_value(RESETTING_KEY, 1, expires_in_sec=4 * 3600)
	try:
		ensure_store()
		visitors = delete_created()
		scale = scale or frappe.conf.get("beeone_demo_scale") or site_options().get("scale") or "small"
		seed = int(seed if seed is not None else now_datetime().strftime("%Y%m%d"))
		generated = {}
		for app, provider in demo.get_providers().items():
			result = demo.run_demo(app, scale=scale, seed=seed, reset=demo.demo_exists(provider))
			generated[app] = {k: v for k, v in result.items() if k in ("check", "organization")}
		user = demo_user()
		if user:
			# the shared desk of the demo user starts from the start layout again (T-3096)
			table = frappe.qb.Table("__UserSettings")
			frappe.qb.from_(table).delete().where(table.user == user).run()
			reset_layout()
		frappe.db.commit()
	finally:
		frappe.flags.beeone_demo_reset = False
		frappe.cache.delete_value(RESETTING_KEY)
	frappe.clear_cache()
	return {"visitors": visitors, "demo": generated, "scale": scale}


def nightly_reset():
	"""Scheduler (03:00 of the site time zone): the reset runs in the long queue."""
	if not enabled():
		return
	frappe.enqueue("frappe.beeone.demo_mode.run_reset_job", queue="long", timeout=4 * 3600, job_id=RESET_JOB,
		deduplicate=True)


def log_reset_failure():
	"""Error Log of a failed reset with the site and the reason (traceback). It is committed: the caller re-raises, and
	the job runner (or the end of a command) rolls the transaction back (T-3103)."""
	frappe.db.rollback()
	frappe.log_error(title=f"beeone demo reset {frappe.local.site}: failed", message=frappe.get_traceback())
	frappe.db.commit()


def run_reset_job():
	try:
		reset()
	except Exception:
		log_reset_failure()
		raise


# --------------------------------------------------------------------------- setup


def setup_demo(scale: str | None = None, signup_url: str | None = None, email: str | None = None) -> dict:
	"""Turn the demo mode on and prepare the site: the demo user, the demo data, the first run done. Idempotent."""
	from frappe.beeone import demo
	from frappe.beeone import setup as first_run
	from frappe.installer import update_site_config

	options = site_options()
	user_info = dict(options.get("user") or {})
	email = (email or frappe.conf.get(USER_KEY) or user_info.get("email") or DEFAULT_USER).strip().lower()
	scale = scale or frappe.conf.get("beeone_demo_scale") or options.get("scale") or "small"
	config = {FLAG: 1, USER_KEY: email, "beeone_demo_scale": scale, "mute_emails": 1,
		"max_file_size": cint(frappe.conf.get("beeone_demo_max_file_size")) or MAX_FILE_SIZE}
	if signup_url:
		config["beeone_demo_signup_url"] = signup_url
	for key, value in config.items():
		update_site_config(key, value)
		frappe.local.conf[key] = value
	frappe.set_user("Administrator")
	frappe.flags.beeone_demo_reset = True
	try:
		ensure_store()
		user = _ensure_user(email, user_info)
		if options.get("grant"):
			grant = options["grant"]
			(frappe.get_attr(grant) if isinstance(grant, str) else grant)(user)
		first_run._store(first_run_done=1, first_run_choice="demo", wizard_done=1)
		# the nightly reset is a scheduled job: the scheduler of the site works
		from frappe.utils.scheduler import enable_scheduler

		enable_scheduler()
		frappe.db.commit()
	finally:
		frappe.flags.beeone_demo_reset = False
	result = reset(scale=scale)
	return {"user": email, "scale": scale, "demo": result["demo"],
		"documents": {app: demo.get_provider(app).get("documents", []) for app in result["demo"]}}


def _ensure_user(email: str, info: dict) -> str:
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
	else:
		user = frappe.get_doc({"doctype": "User", "email": email, "user_type": "System User", "send_welcome_email": 0,
			"first_name": info.get("first_name") or "Demo", "last_name": info.get("last_name") or None,
			"language": info.get("language") or frappe.db.get_default("lang") or None})
	user.enabled = 1
	# one user for every visitor: no visitor logs another one out
	user.simultaneous_sessions = 1000
	user.new_password = frappe.generate_hash(length=32)  # nobody logs in with it: the entry of the demo needs none
	user.flags.ignore_permissions = True
	user.flags.ignore_password_policy = True
	user.save()
	return user.name
