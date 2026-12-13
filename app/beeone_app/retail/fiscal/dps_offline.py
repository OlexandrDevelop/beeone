# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Offline session of the PRRO DPS (T-2852): offline fiscal numbers, the hash chain, packages for `/pck`, the store.

Single source of truth: docs/роздріб/фіскальні-пристрої.md (ПРРО ДПС, «Офлайн-сесія»); the algorithms are those of the
«Опис АРІ фіскального сервера контролюючого органу» (v.08.08.2025):

- the offline fiscal number is `<session>.<number in the session>.<control number>`;
- the control number is the last 4 digits of the CRC32 of the comma-separated values (secret number, date, time, local
  number, fiscal and local number of the registrar, the total of a check, the hash of the previous document);
- `PREVDOCHASH` is the SHA-256 (lowercase hex) of the signed block of the previous offline document of the session;
- a package is `<4-byte size><signed document>` repeated, signed with the KEP as a whole.

The signed documents and the state of the session are kept as private Files of the Fiscal Device Setting, so that they
survive a restart (a cache does not).
"""

import hashlib
import json
import zlib
from datetime import datetime

import frappe

from beeone_app.retail.fiscal import dps_xml

MAX_DOCUMENTS = 100  # per package
MAX_BYTES = 190 * 1024  # the API limit is 200 Kb; the signature of the whole package needs room
STATE_FILE = "beeone-dps-offline-state.json"
DOCUMENT_PREFIX = "beeone-dps-ofl-"
DOCUMENT_SUFFIX = ".bin"
DOCTYPE = "Fiscal Device Setting"


# ---------------------------------------------------------------- algorithms

def control_number(seed, moment: datetime, local_number, fiscal_number, local_registrar, total=None, prev_hash=None) -> int:
    """The control number of an offline fiscal number (1…9999; 0 becomes 1).

    The 32-bit CRC is rotated left by 8 bits: that is what gives the value of the example of the API description
    (0xbddbbda6 → 4758) for the standard CRC32 0xa6bddbbd of the same string."""
    parts = [
        seed, dps_xml.order_date(moment), dps_xml.order_time(moment), local_number, fiscal_number, local_registrar,
    ]
    if total is not None:
        parts.append(total)
    if prev_hash:
        parts.append(prev_hash)
    crc = zlib.crc32(",".join(str(p) for p in parts).encode("utf-8")) & 0xFFFFFFFF
    crc = ((crc << 8) | (crc >> 24)) & 0xFFFFFFFF
    return crc % 10000 or 1


def fiscal_number_of(session_id, number, control) -> str:
    return f"{session_id}.{number}.{control}"


def document_hash(signed: bytes) -> str:
    return hashlib.sha256(signed).hexdigest()


def pack(documents: list[bytes]) -> bytes:
    """The body of a package before the signature of the sender: every document with its 4-byte size (big endian)."""
    return b"".join(len(document).to_bytes(4, "big") + document for document in documents)


def split_packages(documents: list[bytes]) -> list[list[bytes]]:
    """Packages of at most MAX_DOCUMENTS documents and MAX_BYTES bytes, in the order of the documents."""
    packages: list[list[bytes]] = []
    size = 0
    for document in documents:
        cost = len(document) + 4
        if not packages or len(packages[-1]) >= MAX_DOCUMENTS or size + cost > MAX_BYTES:
            packages.append([])
            size = 0
        packages[-1].append(document)
        size += cost
    return packages


# ---------------------------------------------------------------- the store

class OfflineStore:
    """State of the offline session and the signed offline documents of one Fiscal Device Setting."""

    def __init__(self, setting):
        self.setting = setting

    def lock(self):
        """Serializes the cashiers of one device: the lock is held till the end of the transaction."""
        frappe.db.get_value(DOCTYPE, self.setting, "name", for_update=True)

    def _files(self, name=None, like=None) -> list:
        filters = {"attached_to_doctype": DOCTYPE, "attached_to_name": self.setting, "is_private": 1}
        if name:
            filters["file_name"] = name
        if like:
            filters["file_name"] = ["like", like]
        return frappe.get_all("File", filters=filters, fields=["name", "file_name"], order_by="creation asc")

    def _write(self, file_name, content: bytes):
        frappe.get_doc({
            "doctype": "File", "file_name": file_name, "is_private": 1, "attached_to_doctype": DOCTYPE,
            "attached_to_name": self.setting, "content": content,
        }).insert(ignore_permissions=True)

    @staticmethod
    def _read(file_name_row) -> bytes:
        content = frappe.get_doc("File", file_name_row["name"]).get_content()
        return content.encode("utf-8") if isinstance(content, str) else bytes(content)

    # state: {"reserve": {"id", "seed"} | None, "session": {...} | None}

    def load(self) -> dict:
        rows = self._files(name=STATE_FILE)
        if not rows:
            return {"reserve": None, "session": None}
        state = json.loads(self._read(rows[-1]))
        return {"reserve": state.get("reserve"), "session": state.get("session")}

    def save(self, state: dict):
        for row in self._files(name=STATE_FILE):
            frappe.delete_doc("File", row["name"], ignore_permissions=True, force=True)
        self._write(STATE_FILE, json.dumps(state, ensure_ascii=False).encode("utf-8"))

    # documents: beeone-dps-ofl-<session>.<number>.<control>-<epoch>-<receipt id>.bin

    def add_document(self, fiscal_number, moment: datetime, receipt_id, signed: bytes):
        self._write(f"{DOCUMENT_PREFIX}{fiscal_number}-{int(moment.timestamp())}-{receipt_id}{DOCUMENT_SUFFIX}", signed)

    def _documents(self, like) -> list[dict]:
        rows = []
        for row in self._files(like=like):
            body = row["file_name"][len(DOCUMENT_PREFIX): -len(DOCUMENT_SUFFIX)]
            fiscal, epoch, receipt_id = body.split("-", 2)
            session_id, number, _control = fiscal.split(".")
            rows.append({
                "row": row, "fiscal_number": fiscal, "session": session_id, "number": int(number),
                "moment": datetime.fromtimestamp(int(epoch)), "receipt_id": receipt_id,
            })
        return sorted(rows, key=lambda r: r["number"])

    def find(self, receipt_id) -> dict | None:
        """The offline document of a receipt (of any session): {fiscal_number, moment}."""
        if not receipt_id:
            return None
        rows = self._documents(f"{DOCUMENT_PREFIX}%-{receipt_id}{DOCUMENT_SUFFIX}")
        return rows[-1] if rows else None

    def signed_documents(self, session_id) -> list[bytes]:
        """The signed documents of a session in the order of their numbers in the session."""
        return [self._read(row["row"]) for row in self._documents(f"{DOCUMENT_PREFIX}{session_id}.%")]
