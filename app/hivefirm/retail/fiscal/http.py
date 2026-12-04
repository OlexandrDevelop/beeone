# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""HTTP transport of the fiscal providers (ROZ-030).

Single source of truth: docs/роздріб/фіскальні-пристрої.md. Providers call the network only through
`HttpTransport.request`, so tests replace the transport by a stub without a network.
"""

from dataclasses import dataclass

import requests


class TransportDown(Exception):
    """The server of the provider is not reachable (connection error or timeout)."""


@dataclass
class HttpResponse:
    status: int
    json: dict | None = None
    text: str = ""
    # the body as bytes: a signed answer (the TICKET of the ПРРО of ДПС) is binary
    content: bytes = b""


class HttpTransport:
    def request(self, method, url, headers=None, json=None, data=None, timeout=15) -> HttpResponse:
        try:
            response = requests.request(method, url, headers=headers, json=json, data=data, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise TransportDown(str(exc)) from exc
        try:
            body = response.json()
        except ValueError:
            body = None
        return HttpResponse(
            status=response.status_code, json=body if isinstance(body, dict) else None, text=response.text,
            content=response.content,
        )
