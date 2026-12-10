# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The shell of the mobile interface (T-2791): the manifest and the service worker of `/m`. Country neutral.

The service worker must be served from `/m` to control it, so it cannot live in `/assets`: the hook `before_request`
answers the two paths itself (without a login: the browser asks for them before it signs in).
"""

import os

import frappe
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response

FILES = {
	"/m/sw.js": ("sw.js", "application/javascript", {"Service-Worker-Allowed": "/m"}),
	"/m/manifest.webmanifest": ("manifest.json", "application/manifest+json", {}),
}


def _read(name: str) -> bytes:
	with open(os.path.join(frappe.get_app_path("frappe"), "public", "mobile", name), "rb") as handle:
		return handle.read()


def file_response(path: str) -> Response | None:
	"""The response for a path of the shell files, None for any other path."""
	entry = FILES.get(path.rstrip("/"))
	if not entry:
		return None
	name, mimetype, headers = entry
	response = Response(_read(name), mimetype=mimetype)
	response.headers["Cache-Control"] = "no-cache"
	for key, value in headers.items():
		response.headers[key] = value
	return response


def before_request():
	"""Hook `before_request`: the manifest and the service worker of `/m`."""
	request = frappe.local.request
	if request.method not in ("GET", "HEAD"):
		return
	response = file_response(request.path or "")
	if response is not None:
		raise HTTPException(response=response)
