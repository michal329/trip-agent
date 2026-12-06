"""One way to build HTTP clients for the external tools.

Uses the operating system's certificate store (truststore), so pages load on
machines where antivirus or a company proxy inspects HTTPS traffic.
"""
from __future__ import annotations

import ssl

import httpx
import truststore


def make_client(headers: dict, timeout: float, follow_redirects: bool = False,
                check_url=None, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """check_url(url) runs before every request, redirects included, and may raise."""
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    hooks = {"request": [lambda request: check_url(str(request.url))]} if check_url else {}
    return httpx.Client(headers=headers, timeout=timeout, verify=context, transport=transport,
                        follow_redirects=follow_redirects, event_hooks=hooks)
