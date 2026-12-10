# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""Web Push of the mobile interface (T-2791): VAPID (RFC 8292) and the `aes128gcm` encryption of the message (RFC 8291)
on the `cryptography` package, no third-party push library. Country neutral.

- The VAPID key is created on the first call and kept encrypted in the site (`Auth`); the public part goes to the client.
- `notify(event, users, title, body)` picks the devices of the users that receive the event and sends after the commit in
  the background; a failure never breaks the business operation (it is logged); a gone subscription (404/410) removes
  the device.
- A site in the demo mode (`frappe.beeone.demo_mode`) sends nothing outwards: `notify` only reports the skip.
"""

import base64
import json
import os
import struct
import time
from urllib.parse import urlparse

import frappe
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

DEVICE = "Mobile Device"
AUTH_DOCTYPE = "Mobile Push"
AUTH_NAME = "vapid"
AUTH_FIELD = "private_key"
HOOK_EVENTS = "beeone_mobile_events"
TTL = 12 * 60 * 60
RECORD_SIZE = 4096
GONE = (404, 410)


def b64e(data: bytes) -> str:
	return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64d(text: str) -> bytes:
	return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# --------------------------------------------------------------------------- keys


def _private_key() -> ec.EllipticCurvePrivateKey:
	from frappe.utils.password import get_decrypted_password, set_encrypted_password

	stored = get_decrypted_password(AUTH_DOCTYPE, AUTH_NAME, AUTH_FIELD, raise_exception=False)
	if stored:
		return ec.derive_private_key(int.from_bytes(b64d(stored), "big"), ec.SECP256R1())
	key = ec.generate_private_key(ec.SECP256R1())
	number = key.private_numbers().private_value.to_bytes(32, "big")
	set_encrypted_password(AUTH_DOCTYPE, AUTH_NAME, b64e(number), AUTH_FIELD)
	return key


def _point(public_key) -> bytes:
	return public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key() -> str:
	"""The VAPID public key (`applicationServerKey` of the browser), base64url."""
	return b64e(_point(_private_key().public_key()))


def vapid_headers(endpoint: str) -> dict:
	"""The `Authorization` header of the push service of the endpoint: a JWT signed with ES256 plus the public key."""
	url = urlparse(endpoint)
	claims = {
		"aud": f"{url.scheme}://{url.netloc}",
		"exp": int(time.time()) + TTL,
		"sub": frappe.conf.get("beeone_push_subject") or "mailto:admin@beeone.tech",
	}
	segments = [b64e(json.dumps({"typ": "JWT", "alg": "ES256"}).encode()), b64e(json.dumps(claims).encode())]
	key = _private_key()
	r, s = decode_dss_signature(key.sign(".".join(segments).encode(), ec.ECDSA(hashes.SHA256())))
	segments.append(b64e(r.to_bytes(32, "big") + s.to_bytes(32, "big")))
	return {"Authorization": f"vapid t={'.'.join(segments)}, k={b64e(_point(key.public_key()))}"}


def encrypt(payload: bytes, p256dh: str, auth: str) -> bytes:
	"""The body of the push message (RFC 8291, `aes128gcm`) for the subscription keys of the browser."""
	ua_public, auth_secret = b64d(p256dh), b64d(auth)
	sender = ec.generate_private_key(ec.SECP256R1())
	sender_public = _point(sender.public_key())
	shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
	prk = HKDF(hashes.SHA256(), 32, auth_secret, b"WebPush: info\0" + ua_public + sender_public).derive(shared)
	salt = os.urandom(16)
	cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\0").derive(prk)
	nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\0").derive(prk)
	sealed = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
	return salt + struct.pack(">I", RECORD_SIZE) + bytes([len(sender_public)]) + sender_public + sealed


# --------------------------------------------------------------------------- events and devices


def events() -> list:
	"""The events the apps declare (hook `beeone_mobile_events`: dotted paths to fn() -> [{id, label, default}])."""
	found = []
	for path in frappe.get_hooks(HOOK_EVENTS):
		found.extend(frappe.get_attr(path)() or [])
	return found


def device_events(device) -> set:
	"""The events the device receives: its own choice, else the events that are on by default."""
	raw = device.get("events")
	if raw:
		try:
			return set(json.loads(raw))
		except ValueError:
			pass
	return {e["id"] for e in events() if e.get("default", 1)}


def _demo() -> bool:
	from frappe.beeone import demo_mode

	return bool(demo_mode.enabled())


def notify(event: str, users, title: str, body: str = "", url: str = "/m") -> dict:
	"""Send the event to the devices of the users that receive it. Returns {"devices": n, "skipped": reason|None}."""
	users = sorted({u for u in users or [] if u and u not in ("Guest", "Administrator")}) or []
	if not users:
		return {"devices": 0, "skipped": "no users"}
	if _demo():
		return {"devices": 0, "skipped": "demo"}
	rows = frappe.get_all(DEVICE, filters={"user": ["in", users]}, fields=["name", "user", "events"])
	names = [r.name for r in rows if event in device_events(r)]
	if not names:
		return {"devices": 0, "skipped": "no devices"}
	message = {"event": event, "title": title, "body": body, "url": url, "tag": event}
	frappe.enqueue(
		"frappe.beeone.mobile.push.deliver",
		queue="short",
		devices=names,
		message=message,
		enqueue_after_commit=True,
		now=bool(frappe.flags.in_test),
	)
	return {"devices": len(names), "skipped": None}


def _post(endpoint: str, body: bytes, headers: dict) -> int:
	import requests

	return requests.post(endpoint, data=body, headers=headers, timeout=10).status_code


def deliver(devices, message: dict) -> dict:
	"""Send `message` to the devices (a job). Returns {"sent": n, "removed": n, "failed": n}."""
	result = {"sent": 0, "removed": 0, "failed": 0}
	if _demo():
		return result
	payload = json.dumps(message, ensure_ascii=False).encode()
	for name in devices:
		device = frappe.db.get_value(DEVICE, name, ["endpoint", "p256dh", "auth"], as_dict=True)
		if not device:
			continue
		try:
			headers = {
				**vapid_headers(device.endpoint),
				"Content-Encoding": "aes128gcm",
				"Content-Type": "application/octet-stream",
				"TTL": str(TTL),
				"Urgency": "normal",
			}
			status = _post(device.endpoint, encrypt(payload, device.p256dh, device.auth), headers)
		except Exception:
			result["failed"] += 1
			frappe.log_error(title="Mobile push failed")
			continue
		if status in GONE:
			frappe.delete_doc(DEVICE, name, ignore_permissions=True, force=True)
			result["removed"] += 1
		elif 200 <= status < 300:
			result["sent"] += 1
		else:
			result["failed"] += 1
	frappe.db.commit()  # a job: the removals are kept
	return result
