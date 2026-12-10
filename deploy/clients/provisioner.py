#!/usr/bin/env python3
# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE
"""Provisioner of the BeeOne Cloud clients stack (T-2741): sites of customers on <name>.beeone.tech.

Internal HTTP API (only the compose / Easypanel network, header `X-Provision-Token: $PROVISION_TOKEN`):

  GET  /health                        → {"ok", "pool_ready", "sites"}
  POST /sites   {name, email, full_name, installation_key, max_users, max_organizations, apps?}
                                      → a ready site of the pool becomes <name>; {"site", "url", "login_url"}
  GET  /sites/<name>                  → {"site", "exists", "suspended", "apps"}
  POST /sites/<name>/apps  {apps}     → the client apps (beeone-clients) installed on this site only
  GET  /apps                          → the client apps of the volume: {app: {"version", "previous", "sites", …}}
  POST /apps/<app>/update  {ref?}     → that client app to <ref> (default main) of beeone-clients: its sites migrated,
                                        the services reloaded gracefully — the other customers are not touched
  POST /apps/<app>/rollback           → back to the previous version of that app (its database changes stay)
  POST /sites/<name>/suspend | /resume  → maintenance mode on / off
  POST /sites/<name>/delete           → backup kept in sites/archive, the site and its database dropped
  POST /pool/fill                     → fill the pool in the background
  GET  /backups                       → {"status": {site: {"last_ok", "last_error", "size", "copies"}}, "disk": {…}}
  POST /backups/run  {site?}          → back up all the customer sites (or one) now, in the background

`provisioner.py demo [name]` (T-2780, a command, not the API): the public demo site <name>.<domain> (default demo) —
taken from the pool, demo mode, demo user, demo data (`bench beeone setup-demo`); it is not backed up.

Daily backups: at BACKUP_HOUR (UTC) every customer site (not the pool) is backed up with its files into the volume
/home/frappe/backups/<site>/<YYYY-MM-DD> (its own volume: a dropped site keeps its copies); kept: the last
BACKUP_DAILY days and BACKUP_WEEKLY Sundays. The result is in backups/status.json, shown by /health for the admin.

The pool keeps POOL_SIZE ready sites (installed, migrated, prepared): handing one out is a rename of its directory and
the setup of the owner, seconds instead of the minutes of `bench new-site`. The pool is refilled in the background.

Client apps (T-2742) live in the volume /home/frappe/client-apps, not in the image: each one is updated on its own,
without a rebuild of the stack and without stopping the other customers.

  client-apps/.repo            a bare clone of beeone-clients (deploy key CLIENTS_KEY_B64)
  client-apps/<app>@<commit>   the exported versions; client-apps/<app> → the current one (switched atomically)
  client-apps/py/<app>         → <app>/<app>: the Python packages (on the PYTHONPATH of every service)
  client-apps/state.json       versions and sites of each app; client-apps/reload — touched: the services reload (run.sh)

`provisioner.py prepare` (bootstrap.sh of init) puts the client apps into sites/apps.txt before the sites are migrated.
"""

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BENCH = "/home/frappe/frappe-bench"
SITES = os.path.join(BENCH, "sites")
ARCHIVE = os.path.join(SITES, "archive")
POOL_PREFIX = "pool-"
READY = ".beeone_pool_ready"
TENANT = ".beeone_tenant_ready"  # the owner of the site is set up (POST /sites done)
IMAGE_APPS = "/home/frappe/image-apps.txt"
BASE_APPS = ("frappe", "beeone_app")
CA = "/home/frappe/client-apps"
CA_REPO = os.path.join(CA, ".repo")
CA_STATE = os.path.join(CA, "state.json")
CLIENTS_REPO = os.environ.get("CLIENTS_REPO") or "git@github.com:OlexandrDevelop/beeone-clients.git"
APP_RE = re.compile(r"^beeone_[a-z0-9_]{2,40}$")
REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")
KEEP_VERSIONS = 3
TOKEN = os.environ.get("PROVISION_TOKEN", "")
DOMAIN = os.environ.get("CLIENTS_DOMAIN", "beeone.tech")
POOL_SIZE = int(os.environ.get("POOL_SIZE", "3"))
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,28}[a-z0-9])$")
_lock = threading.Lock()  # one change of the sites at a time
_filling = threading.Event()
BACKUPS = os.environ.get("BACKUPS_DIR") or "/home/frappe/backups"
BACKUP_STATUS = os.path.join(BACKUPS, "status.json")
BACKUP_HOUR = int(os.environ.get("BACKUP_HOUR", "1"))  # UTC: 02:00–03:00 in Kyiv
BACKUP_DAILY = int(os.environ.get("BACKUP_DAILY", "7"))
BACKUP_WEEKLY = int(os.environ.get("BACKUP_WEEKLY", "4"))
_backing_up = threading.Lock()


def log(*args):
	print(time.strftime("%Y-%m-%d %H:%M:%S"), *args, flush=True)


def bench(*args, timeout=1800):
	result = subprocess.run(["bench", *args], cwd=BENCH, capture_output=True, text=True, timeout=timeout)
	if result.returncode != 0:
		raise RuntimeError(f"bench {' '.join(a for a in args if 'password' not in a)} failed: {result.stderr[-800:]}")
	return result.stdout


def site_dirs():
	return [d for d in os.listdir(SITES) if os.path.isfile(os.path.join(SITES, d, "site_config.json"))]


def ready_pool():
	return sorted(d for d in site_dirs() if d.startswith(POOL_PREFIX) and os.path.exists(os.path.join(SITES, d, READY)))


def full_name(name):
	return f"{name}.{DOMAIN}"


def create_pool_site():
	name = f"{POOL_PREFIX}{secrets.token_hex(4)}"
	log("pool: creating", name)
	bench("new-site", name, "--db-type", "postgres", "--db-host", "beeone-clients-db", "--db-port", "5432",
		"--db-root-username", "postgres", "--db-root-password", os.environ["DB_ROOT_PASSWORD"],
		"--admin-password", secrets.token_urlsafe(18), "--install-app", "beeone_app")
	bench("--site", name, "migrate")
	bench("--site", name, "beeone", "prepare-site", "--language", "uk", "--country", "Ukraine",
		"--time-zone", "Europe/Kyiv", "--currency", "UAH")
	bench("--site", name, "set-maintenance-mode", "off")
	open(os.path.join(SITES, name, READY), "w").close()
	log("pool: ready", name)


def drop_unfinished_pool_sites():
	"""Pool sites without the ready marker: their creation was cut (a Deploy restarted the provisioner) — dropped."""
	for name in site_dirs():
		if name.startswith(POOL_PREFIX) and not os.path.exists(os.path.join(SITES, name, READY)):
			log("pool: dropping unfinished", name)
			try:
				bench("drop-site", name, "--db-root-username", "postgres", "--db-root-password", os.environ["DB_ROOT_PASSWORD"],
					"--no-backup", "--force", timeout=600)
			except Exception as e:
				log("pool: drop failed", name, str(e)[:300])


def fill_pool():
	if _filling.is_set():
		return
	_filling.set()
	try:
		while len(ready_pool()) < POOL_SIZE:
			try:
				create_pool_site()
			except Exception as e:
				log("pool: error", str(e)[:500])
				time.sleep(60)
	finally:
		_filling.clear()


def fill_pool_async():
	threading.Thread(target=fill_pool, daemon=True).start()


def set_config(site, **values):
	path = os.path.join(SITES, site, "site_config.json")
	with open(path) as f:
		conf = json.load(f)
	conf.update(values)
	with open(path, "w") as f:
		json.dump(conf, f, indent=1)


def image_apps():
	try:
		with open(IMAGE_APPS) as f:
			return [l.strip() for l in f if l.strip()]
	except OSError:
		return list(BASE_APPS)


# ---------------------------------------------------------------- client apps of the volume
def read_state():
	try:
		with open(CA_STATE) as f:
			return json.load(f)
	except (OSError, ValueError):
		return {}


def write_state(state):
	tmp = CA_STATE + ".tmp"
	with open(tmp, "w") as f:
		json.dump(state, f, indent=1, sort_keys=True)
	os.replace(tmp, CA_STATE)


def volume_apps():
	py = os.path.join(CA, "py")
	return sorted(a for a in os.listdir(py) if os.path.exists(os.path.join(py, a))) if os.path.isdir(py) else []


def available_apps():
	return list(dict.fromkeys(image_apps() + volume_apps()))


def git(*args, timeout=300):
	key_b64 = os.environ.get("CLIENTS_KEY_B64", "")
	if not key_b64:
		raise RuntimeError("CLIENTS_KEY_B64 is not set: the client apps cannot be fetched")
	with tempfile.TemporaryDirectory() as tmp:
		key = os.path.join(tmp, "key")
		with open(key, "wb") as f:
			f.write(base64.b64decode(key_b64))
		os.chmod(key, 0o600)
		env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND=f"ssh -i {key} -o StrictHostKeyChecking=accept-new "
			f"-o UserKnownHostsFile={tmp}/known_hosts")
		result = subprocess.run(["git", *args], capture_output=True, text=True, timeout=timeout, env=env)
	if result.returncode != 0:
		raise RuntimeError(f"git {args[0]} failed: {result.stderr[-500:]}")
	return result.stdout


def fetch(ref):
	"""The commit of <ref> of beeone-clients (fetched now)."""
	if not REF_RE.match(ref or ""):
		raise ValueError(f"bad ref {ref!r}")
	os.makedirs(CA, exist_ok=True)
	if not os.path.exists(os.path.join(CA_REPO, "HEAD")):
		git("init", "-q", "--bare", CA_REPO)
	git("--git-dir", CA_REPO, "fetch", "-q", "--depth", "50", CLIENTS_REPO, f"+{ref}:refs/beeone/fetched")
	return git("--git-dir", CA_REPO, "rev-parse", "refs/beeone/fetched").strip()


def export(app, sha):
	"""client-apps/<app>@<sha12> = apps/<app> of beeone-clients at <sha>."""
	target = os.path.join(CA, f"{app}@{sha[:12]}")
	if os.path.isdir(target):
		return target
	if not git("--git-dir", CA_REPO, "ls-tree", "--name-only", sha, f"apps/{app}/{app}/hooks.py").strip():
		raise ValueError(f"no client app {app} in beeone-clients at {sha[:12]}")
	tmp = target + ".tmp"
	shutil.rmtree(tmp, ignore_errors=True)
	os.makedirs(tmp)
	archive = subprocess.run(["git", "--git-dir", CA_REPO, "archive", sha, f"apps/{app}"], capture_output=True, timeout=300)
	if archive.returncode != 0:
		raise RuntimeError(archive.stderr.decode()[-300:])
	subprocess.run(["tar", "-x", "-C", tmp, "--strip-components=2"], input=archive.stdout, check=True, timeout=300)
	os.rename(tmp, target)
	return target


def switch(app, target):
	"""client-apps/<app> → target, atomically; the Python package link, apps/<app> and sites/apps.txt follow."""
	link = os.path.join(CA, app)
	tmp = link + ".new"
	if os.path.lexists(tmp):
		os.remove(tmp)
	os.symlink(os.path.basename(target), tmp)
	os.replace(tmp, link)
	os.makedirs(os.path.join(CA, "py"), exist_ok=True)
	py = os.path.join(CA, "py", app)
	if not os.path.lexists(py):
		os.symlink(f"../{app}/{app}", py)
	prepare()


def prepare():
	"""sites/apps.txt = the apps of the image + the client apps of the volume; apps/<app> links of this container."""
	apps = available_apps()
	path = os.path.join(SITES, "apps.txt")
	with open(path + ".tmp", "w") as f:
		f.write("\n".join(apps) + "\n")
	os.replace(path + ".tmp", path)
	for app in volume_apps():
		target = os.path.join(BENCH, "apps", app)
		if os.path.isdir(target) and not os.path.islink(target):
			continue  # baked into the image
		if os.path.lexists(target):
			os.remove(target)
		os.symlink(os.path.join(CA, app), target)
		assets = os.path.join(SITES, "assets", app)  # nginx serves /assets/<app>/… through this link (frontend mounts CA)
		if os.path.islink(assets) or not os.path.exists(assets):
			if os.path.lexists(assets):
				os.remove(assets)
			os.symlink(os.path.join(CA, app, app, "public"), assets)


def reload_services():
	"""run.sh of backend / worker / scheduler: gunicorn reloads gracefully, the workers finish their job and restart."""
	path = os.path.join(CA, "reload")
	with open(path, "a"):
		pass
	os.utime(path)


def app_sites(app):
	"""The sites with <app> installed (state.json), those that still exist."""
	sites = read_state().get(app, {}).get("sites", [])
	return [s for s in sites if os.path.exists(os.path.join(SITES, s, "site_config.json"))]


def note_site(app, site):
	state = read_state()
	entry = state.setdefault(app, {})
	entry["sites"] = sorted(set(entry.get("sites", [])) | {site})
	write_state(state)


def migrate_sites(sites):
	"""Each site is held by nginx while it is migrated (the marker of hold.js), the others are not touched."""
	failed = []
	for site in sites:
		marker = os.path.join(SITES, site, ".beeone_migrating")
		open(marker, "w").close()
		try:
			bench("--site", site, "migrate", timeout=3600)
			bench("--site", site, "clear-cache", timeout=120)
		except Exception as e:
			log("migrate failed", site, str(e)[:300])
			failed.append(site)
		finally:
			os.remove(marker)
	return failed


def ensure_app(app):
	"""A client app the volume does not have yet: main of beeone-clients."""
	if app in available_apps():
		return
	sha = fetch("main")
	switch(app, export(app, sha))
	state = read_state()
	state.setdefault(app, {}).update({"version": sha, "ref": "main", "updated": time.strftime("%Y-%m-%d %H:%M:%S")})
	write_state(state)
	log("client app", app, "fetched", sha[:12])


def update_app(app, data):
	"""POST /apps/<app>/update: only this app and only its sites; the other customers keep working."""
	if not APP_RE.match(app):
		return 400, {"error": "bad_app"}
	if app in image_apps():
		return 409, {"error": "baked_into_image", "detail": f"{app} is in the image (CLIENT_APPS): it is updated by a Deploy"}
	ref = str(data.get("ref") or "main")
	with _lock:
		try:
			sha = fetch(ref)
			target = export(app, sha)
		except ValueError as e:
			return 400, {"error": "bad_ref_or_app", "detail": str(e)}
		state = read_state()
		entry = state.setdefault(app, {})
		current = entry.get("version")
		if current == sha and not data.get("force"):
			return 200, {"app": app, "version": sha, "changed": False, "sites": app_sites(app)}
		switch(app, target)
		if current and current != sha:
			entry["previous"] = current
		entry.update({"version": sha, "ref": ref, "updated": time.strftime("%Y-%m-%d %H:%M:%S")})
		write_state(state)
		sites = app_sites(app)
		failed = migrate_sites(sites)
		reload_services()
		cleanup_versions(app)
	log("client app", app, "→", sha[:12], "sites", sites, "failed", failed)
	return 200, {"app": app, "version": sha, "previous": current, "changed": True, "sites": sites, "failed": failed}


def rollback_app(app):
	"""POST /apps/<app>/rollback: the previous code of this app (its database changes stay)."""
	if not APP_RE.match(app):
		return 400, {"error": "bad_app"}
	with _lock:
		state = read_state()
		entry = state.get(app) or {}
		previous = entry.get("previous")
		target = os.path.join(CA, f"{app}@{(previous or '')[:12]}")
		if not previous or not os.path.isdir(target):
			return 409, {"error": "no_previous"}
		switch(app, target)
		entry.update({"version": previous, "previous": entry.get("version"), "updated": time.strftime("%Y-%m-%d %H:%M:%S")})
		state[app] = entry
		write_state(state)
		for site in app_sites(app):
			bench("--site", site, "clear-cache", timeout=120)
		reload_services()
	log("client app", app, "rolled back to", previous[:12])
	return 200, {"app": app, "version": previous, "sites": app_sites(app)}


def cleanup_versions(app):
	entry = read_state().get(app, {})
	keep = {entry.get("version", "")[:12], entry.get("previous", "")[:12]}
	versions = sorted((d for d in os.listdir(CA) if d.startswith(app + "@") and not d.endswith(".tmp")),
		key=lambda d: os.path.getmtime(os.path.join(CA, d)), reverse=True)
	for d in versions[KEEP_VERSIONS:]:
		if d.split("@", 1)[1] not in keep:
			shutil.rmtree(os.path.join(CA, d), ignore_errors=True)


def installed_apps(site):
	out = bench("--site", site, "list-apps", "--format", "json", timeout=120)
	return json.loads(out[out.index("{"):]).get(site, [])


def install_apps(site, apps):
	"""The client apps of the site: fetched into the volume when new; the missing ones installed on this site only."""
	apps = [str(a).strip() for a in apps or [] if str(a).strip()]
	bad = [a for a in apps if a in BASE_APPS or not (a in image_apps() or APP_RE.match(a))]
	if bad:
		raise ValueError(f"not client apps: {', '.join(bad)}")
	for app in apps:
		ensure_app(app)
	have = installed_apps(site)
	for app in apps:
		if app not in have:
			bench("--site", site, "install-app", app, timeout=1800)
			log("installed", app, "on", site)
		note_site(app, site)
	if apps:
		bench("--site", site, "clear-cache", timeout=120)
		reload_services()
	return installed_apps(site)


def assign(data):
	name = str(data.get("name") or "").strip().lower()
	if not NAME_RE.match(name):
		return 400, {"error": "bad_name"}
	site = full_name(name)
	try:
		with _lock:
			if os.path.exists(os.path.join(SITES, site, TENANT)):
				return 409, {"error": "exists", "site": site}
			if os.path.exists(os.path.join(SITES, site)):
				source = site  # a previous try renamed the pool site but failed later: the setup is repeated
			else:
				pool = ready_pool()
				if not pool:
					# no ready site: make one now (minutes); the caller retries on 202
					return 202, {"error": "pool_empty", "retry_after": 60}
				source = pool[0]
				os.remove(os.path.join(SITES, source, READY))
				shutil.move(os.path.join(SITES, source), os.path.join(SITES, site))
			url = f"https://{site}"
			# the plan differs only by its limits (frappe.beeone.plan_limits); the signed rights of the subscription take over
			set_config(site, host_name=url, beeone_cloud=1, beeone_plan=data.get("plan") or "",
				beeone_max_users=int(data.get("max_users") or 0),
				beeone_max_organizations=int(data.get("max_organizations") or 0))
			out = bench("--site", site, "beeone", "setup-tenant", "--email", data.get("email") or "",
				"--full-name", data.get("full_name") or "", "--installation-key", data.get("installation_key") or "",
				"--max-users", str(int(data.get("max_users") or 0)), "--url", url, timeout=300)
			bench("--site", site, "clear-cache", timeout=120)
			if data.get("apps"):
				install_apps(site, data["apps"])
			open(os.path.join(SITES, site, TENANT), "w").close()
	finally:
		fill_pool_async()  # also after a failure: the pool site it took is gone
	line = next((l for l in out.splitlines() if l.startswith("BEEONE_TENANT ")), "")
	result = json.loads(line[len("BEEONE_TENANT "):]) if line else {}
	log("assigned", source, "→", site)
	return 200, {"site": site, "url": url, "login_url": result.get("login_url")}


DEMO = ".beeone_demo"  # the public demo site (T-2780): reset every night, no daily backup


def setup_demo(name="demo"):
	"""The public demo site <name>.<domain>: a ready site of the pool (or the existing one) gets the demo mode, the
	shared demo user, the demo data and the first run done (`bench beeone setup-demo`). Safe to repeat."""
	if not NAME_RE.match(name):
		raise SystemExit(f"bad name {name}")
	site = full_name(name)
	with _lock:
		if not os.path.exists(os.path.join(SITES, site, "site_config.json")):
			pool = ready_pool()
			if not pool:
				create_pool_site()
				pool = ready_pool()
			source = pool[0]
			os.remove(os.path.join(SITES, source, READY))
			shutil.move(os.path.join(SITES, source), os.path.join(SITES, site))
		set_config(site, host_name=f"https://{site}")
		log("demo: setting up", site, "(minutes: the demo data)")
		print(bench("--site", site, "beeone", "setup-demo", timeout=3 * 3600), flush=True)
		bench("--site", site, "clear-cache", timeout=120)
		open(os.path.join(SITES, site, DEMO), "w").close()
		open(os.path.join(SITES, site, TENANT), "w").close()
	log("demo: ready", f"https://{site}")


def site_state(name):
	site = full_name(name)
	path = os.path.join(SITES, site, "site_config.json")
	if not os.path.exists(path):
		return 404, {"site": site, "exists": False}
	with open(path) as f:
		conf = json.load(f)
	return 200, {"site": site, "exists": True, "suspended": bool(conf.get("maintenance_mode")), "apps": installed_apps(site)}


def set_apps(name, data):
	site = full_name(name)
	if not os.path.exists(os.path.join(SITES, site, "site_config.json")):
		return 404, {"error": "not_found"}
	try:
		with _lock:
			apps = install_apps(site, data.get("apps"))
	except (ValueError, RuntimeError) as e:
		return 400, {"error": "bad_apps", "detail": str(e)[:300]}
	return 200, {"site": site, "apps": apps}


def migrate_report():
	try:
		with open(os.path.join(SITES, ".beeone_migrate.json")) as f:
			return json.load(f)
	except (OSError, ValueError):
		return None


def suspend(name, on):
	site = full_name(name)
	if not os.path.exists(os.path.join(SITES, site, "site_config.json")):
		return 404, {"error": "not_found"}
	with _lock:
		bench("--site", site, "set-maintenance-mode", "on" if on else "off", timeout=120)
	log("suspended" if on else "resumed", site)
	return 200, {"site": site, "suspended": on}


def delete(name):
	site = full_name(name)
	if not os.path.exists(os.path.join(SITES, site, "site_config.json")):
		return 404, {"error": "not_found"}
	with _lock:
		os.makedirs(ARCHIVE, exist_ok=True)
		bench("--site", site, "backup", "--with-files", "--backup-path", os.path.join(ARCHIVE, site), timeout=3600)
		bench("drop-site", site, "--db-root-username", "postgres", "--db-root-password", os.environ["DB_ROOT_PASSWORD"],
			"--no-backup", "--force", timeout=600)
	log("deleted", site)
	return 200, {"site": site, "deleted": True}


# ---------------------------------------------------------------- daily backups


def customer_sites():
	return sorted(d for d in site_dirs() if not d.startswith(POOL_PREFIX) and d != "archive"
		and not os.path.exists(os.path.join(SITES, d, DEMO)))


def read_backup_status():
	try:
		with open(BACKUP_STATUS) as f:
			return json.load(f)
	except (OSError, ValueError):
		return {}


def _write_backup_status(status):
	tmp = BACKUP_STATUS + ".tmp"
	with open(tmp, "w") as f:
		json.dump(status, f, indent=1)
	os.replace(tmp, BACKUP_STATUS)


def _dir_size(path):
	return sum(os.path.getsize(os.path.join(r, f)) for r, _d, files in os.walk(path) for f in files)


def prune_backups(site_dir, today=None):
	"""Keeps the copies of the last BACKUP_DAILY days and of the last BACKUP_WEEKLY Sundays; returns the kept ones."""
	import datetime

	today = today or datetime.date.today()
	copies = sorted((d for d in os.listdir(site_dir) if re.match(r"^\d{4}-\d{2}-\d{2}$", d)), reverse=True)
	keep = set(copies[:BACKUP_DAILY])
	sundays = [d for d in copies if datetime.date.fromisoformat(d).weekday() == 6]
	keep.update(sundays[:BACKUP_WEEKLY])
	for d in copies:
		if d not in keep:
			shutil.rmtree(os.path.join(site_dir, d), ignore_errors=True)
	return sorted(keep)


def backup_site(site):
	"""One copy of the site (database and files) for today; a failed try leaves no half copy."""
	day = time.strftime("%Y-%m-%d", time.gmtime())
	site_dir = os.path.join(BACKUPS, site)
	target = os.path.join(site_dir, day)
	tmp = target + ".part"
	shutil.rmtree(tmp, ignore_errors=True)
	os.makedirs(tmp, exist_ok=True)
	try:
		bench("--site", site, "backup", "--with-files", "--compress", "--backup-path", tmp, timeout=3 * 3600)
		shutil.rmtree(target, ignore_errors=True)
		os.replace(tmp, target)
	finally:
		shutil.rmtree(tmp, ignore_errors=True)
	return {"copies": prune_backups(site_dir), "size": _dir_size(target)}


def run_backups(only=None):
	"""Backs up `only` (a site or a list of sites) or every customer site; False when a run is already going."""
	if not _backing_up.acquire(blocking=False):
		return False
	try:
		os.makedirs(BACKUPS, exist_ok=True)
		status = read_backup_status()
		sites = [only] if isinstance(only, str) else (only or customer_sites())
		for site in sites:
			entry = status.setdefault(site, {})
			entry["last_try"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
			try:
				entry.update(backup_site(site))
				entry["last_ok"], entry["last_error"] = entry["last_try"], None
				log("backup ok", site, entry["size"])
			except Exception as e:
				entry["last_error"] = str(e)[-500:]
				log("backup failed", site, entry["last_error"])
			_write_backup_status(status)
		for site in [s for s in status if s not in customer_sites()]:
			status[site]["deleted"] = True  # its copies stay in the volume
		_write_backup_status(status)
		return True
	finally:
		_backing_up.release()


def backup_scheduler():
	"""Once a day at BACKUP_HOUR (UTC); after a restart a missed day is made up at once."""
	while True:
		try:
			now = time.gmtime()
			today = time.strftime("%Y-%m-%d", now)
			status = read_backup_status()
			due = [x for x in customer_sites() if status.get(x, {}).get("last_try", "")[:10] < today]
			if now.tm_hour >= BACKUP_HOUR and due:
				run_backups(due)
		except Exception as e:
			log("backup scheduler", str(e)[:500])
		time.sleep(600)


def backups_report():
	status = read_backup_status()
	try:
		usage = shutil.disk_usage(BACKUPS if os.path.isdir(BACKUPS) else SITES)
		disk = {"total": usage.total, "free": usage.free}
	except OSError:
		disk = None
	return {"status": status, "disk": disk, "running": _backing_up.locked()}


class Handler(BaseHTTPRequestHandler):
	def _send(self, status, body):
		data = json.dumps(body).encode()
		self.send_response(status)
		self.send_header("Content-Type", "application/json")
		self.send_header("Content-Length", str(len(data)))
		self.end_headers()
		self.wfile.write(data)

	def _auth(self):
		if not TOKEN or not secrets.compare_digest(self.headers.get("X-Provision-Token", ""), TOKEN):
			self._send(401, {"error": "unauthorized"})
			return False
		return True

	def _body(self):
		length = int(self.headers.get("Content-Length") or 0)
		if length > 16384:
			return None
		try:
			return json.loads(self.rfile.read(length) or b"{}")
		except ValueError:
			return None

	def do_GET(self):
		if self.path == "/health":
			return self._send(200, {"ok": True, "pool_ready": len(ready_pool()),
				"sites": len([d for d in site_dirs() if not d.startswith(POOL_PREFIX)]), "apps": available_apps(),
				"migrate": migrate_report(), "backups": backups_report()})
		if not self._auth():
			return
		if self.path == "/backups":
			return self._send(200, backups_report())
		if self.path == "/apps":
			state = read_state()
			for entry in state.values():  # only the sites that still exist on this stack
				entry["sites"] = [x for x in entry.get("sites", []) if os.path.exists(os.path.join(SITES, x, "site_config.json"))]
			return self._send(200, state)
		m = re.match(r"^/sites/([a-z0-9-]+)$", self.path)
		if m:
			return self._send(*site_state(m.group(1)))
		self._send(404, {"error": "not_found"})

	def do_POST(self):
		if not self._auth():
			return
		try:
			if self.path == "/sites":
				data = self._body()
				if data is None:
					return self._send(400, {"error": "bad_json"})
				return self._send(*assign(data))
			if self.path == "/pool/fill":
				fill_pool_async()
				return self._send(202, {"ok": True})
			if self.path == "/backups/run":
				data = self._body() or {}
				site = data.get("site")
				if site and site not in customer_sites():
					return self._send(404, {"error": "not_found"})
				if _backing_up.locked():
					return self._send(409, {"error": "running"})
				threading.Thread(target=run_backups, args=(site,), daemon=True).start()
				return self._send(202, {"ok": True})
			m = re.match(r"^/apps/([a-z0-9_]+)/(update|rollback)$", self.path)
			if m:
				app, action = m.groups()
				if action == "rollback":
					return self._send(*rollback_app(app))
				data = self._body()
				if data is None:
					return self._send(400, {"error": "bad_json"})
				return self._send(*update_app(app, data))
			m = re.match(r"^/sites/([a-z0-9-]+)/apps$", self.path)
			if m:
				data = self._body()
				if data is None:
					return self._send(400, {"error": "bad_json"})
				return self._send(*set_apps(m.group(1), data))
			m = re.match(r"^/sites/([a-z0-9-]+)/(suspend|resume|delete)$", self.path)
			if m:
				name, action = m.groups()
				if action == "delete":
					return self._send(*delete(name))
				return self._send(*suspend(name, action == "suspend"))
			self._send(404, {"error": "not_found"})
		except Exception as e:
			log("error", self.path, str(e)[:800])
			self._send(500, {"error": "server", "detail": str(e)[:300]})

	def log_message(self, fmt, *args):
		log(self.address_string(), fmt % args)


if __name__ == "__main__":
	import sys

	if sys.argv[1:] == ["prepare"]:
		prepare()
		raise SystemExit(0)
	if sys.argv[1:2] == ["demo"]:
		setup_demo(*sys.argv[2:3])
		raise SystemExit(0)
	if not TOKEN:
		raise SystemExit("PROVISION_TOKEN is not set")
	def start_pool():
		_filling.set()  # no pool site is created while the unfinished ones are dropped
		try:
			drop_unfinished_pool_sites()
		finally:
			_filling.clear()
		fill_pool()

	threading.Thread(target=start_pool, daemon=True).start()
	threading.Thread(target=backup_scheduler, daemon=True).start()
	log(f"provisioner on :8091, domain {DOMAIN}, pool {POOL_SIZE}")
	ThreadingHTTPServer(("0.0.0.0", 8091), Handler).serve_forever()
