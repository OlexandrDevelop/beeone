#!/usr/bin/env python3
# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE
"""Provisioner of the BeeOne Cloud clients stack (T-2741): sites of customers on <name>.beeone.tech.

Internal HTTP API (only the compose / Easypanel network, header `X-Provision-Token: $PROVISION_TOKEN`):

  GET  /health                        → {"ok", "pool_ready", "sites"}
  POST /sites   {name, email, full_name, installation_key, max_users, apps?}
                                      → a ready site of the pool becomes <name>; {"site", "url", "login_url"}
  GET  /sites/<name>                  → {"site", "exists", "suspended", "apps"}
  POST /sites/<name>/apps  {apps}     → the client apps (beeone-clients, built into the image) installed on this site only
  POST /sites/<name>/suspend | /resume  → maintenance mode on / off
  POST /sites/<name>/delete           → backup kept in sites/archive, the site and its database dropped
  POST /pool/fill                     → fill the pool in the background

The pool keeps POOL_SIZE ready sites (installed, migrated, prepared): handing one out is a rename of its directory and
the setup of the owner, seconds instead of the minutes of `bench new-site`. The pool is refilled in the background.
"""

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BENCH = "/home/frappe/frappe-bench"
SITES = os.path.join(BENCH, "sites")
ARCHIVE = os.path.join(SITES, "archive")
POOL_PREFIX = "pool-"
READY = ".beeone_pool_ready"
IMAGE_APPS = "/home/frappe/image-apps.txt"
BASE_APPS = ("frappe", "beeone_app")
TOKEN = os.environ.get("PROVISION_TOKEN", "")
DOMAIN = os.environ.get("CLIENTS_DOMAIN", "beeone.tech")
POOL_SIZE = int(os.environ.get("POOL_SIZE", "3"))
NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,28}[a-z0-9])$")
_lock = threading.Lock()  # one change of the sites at a time
_filling = threading.Event()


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


def installed_apps(site):
	out = bench("--site", site, "list-apps", "--format", "json", timeout=120)
	return json.loads(out[out.index("{"):]).get(site, [])


def install_apps(site, apps):
	"""The client apps of the site: each must be built into the image (CLIENT_APPS); the missing ones are installed."""
	apps = [str(a).strip() for a in apps or [] if str(a).strip()]
	unknown = [a for a in apps if a not in image_apps() or a in BASE_APPS]
	if unknown:
		raise ValueError(f"not client apps of the image: {', '.join(unknown)}")
	have = installed_apps(site)
	for app in apps:
		if app not in have:
			bench("--site", site, "install-app", app, timeout=1800)
			log("installed", app, "on", site)
	if apps:
		bench("--site", site, "clear-cache", timeout=120)
	return installed_apps(site)


def assign(data):
	name = str(data.get("name") or "").strip().lower()
	if not NAME_RE.match(name):
		return 400, {"error": "bad_name"}
	site = full_name(name)
	with _lock:
		if os.path.exists(os.path.join(SITES, site)):
			return 409, {"error": "exists", "site": site}
		pool = ready_pool()
		if not pool:
			# no ready site: make one now (minutes); the caller retries on 202
			fill_pool_async()
			return 202, {"error": "pool_empty", "retry_after": 60}
		source = pool[0]
		os.remove(os.path.join(SITES, source, READY))
		shutil.move(os.path.join(SITES, source), os.path.join(SITES, site))
		url = f"https://{site}"
		set_config(site, host_name=url, beeone_cloud=1, beeone_plan=data.get("plan") or "")
		out = bench("--site", site, "beeone", "setup-tenant", "--email", data.get("email") or "",
			"--full-name", data.get("full_name") or "", "--installation-key", data.get("installation_key") or "",
			"--max-users", str(int(data.get("max_users") or 0)), "--url", url, timeout=300)
		bench("--site", site, "clear-cache", timeout=120)
		if data.get("apps"):
			install_apps(site, data["apps"])
	fill_pool_async()
	line = next((l for l in out.splitlines() if l.startswith("BEEONE_TENANT ")), "")
	result = json.loads(line[len("BEEONE_TENANT "):]) if line else {}
	log("assigned", source, "→", site)
	return 200, {"site": site, "url": url, "login_url": result.get("login_url")}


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
	except ValueError as e:
		return 400, {"error": "bad_apps", "detail": str(e)}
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
				"sites": len([d for d in site_dirs() if not d.startswith(POOL_PREFIX)]), "apps": image_apps(),
				"migrate": migrate_report()})
		if not self._auth():
			return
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
	if not TOKEN:
		raise SystemExit("PROVISION_TOKEN is not set")
	fill_pool_async()
	log(f"provisioner on :8091, domain {DOMAIN}, pool {POOL_SIZE}")
	ThreadingHTTPServer(("0.0.0.0", 8091), Handler).serve_forever()
