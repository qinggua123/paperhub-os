"""SSRF guard for outbound PDF downloads.

Only http/https URLs whose host resolves exclusively to public IP
addresses may be fetched. Loopback, private, link-local, reserved,
multicast and unspecified addresses are refused, and every redirect hop
is validated again by the caller.

Known limits: DNS is resolved for validation and again by the HTTP
client, so a hostile resolver could rebind between the two lookups.
The download whitelist (open platforms only) keeps the reachable host
set small; pinning the validated IP would break TLS SNI and is left
for a later hardening pass if the threat model grows.

When an HTTP proxy is configured the client never connects to the
resolved address; the proxy resolves and connects, and local DNS may
return fake IPs (198.18.0.0/15) that say nothing about the real
destination. In that case hostname resolution checks are skipped and
the proxy itself must refuse private destinations. Localhost names
and non-public IP literals are refused either way, because a proxy
would connect to its own loopback for those.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

Resolver = Callable[[str], Awaitable[list[str]]]


class SSRFError(ValueError):
    """The URL points somewhere the download engine must never fetch."""


def _is_public_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


async def _default_resolver(hostname: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    return sorted({info[4][0] for info in infos})


async def validate_public_url(
    url: str, resolver: Resolver | None = None, via_proxy: bool = False
) -> str:
    """Return the URL when it is safe to fetch, else raise SSRFError."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise SSRFError(f"refused non-http(s) URL: {url}")
    hostname = parsed.hostname
    if not hostname:
        raise SSRFError(f"refused URL without host: {url}")
    if hostname.lower() in ("localhost",) or hostname.lower().endswith(".local"):
        raise SSRFError(f"refused local hostname: {hostname}")
    try:
        ipaddress.ip_address(hostname)
        addresses = [hostname]
    except ValueError:
        if via_proxy:
            # The proxy resolves and connects; local DNS answers (often
            # fake IPs) do not describe the real destination.
            return url
        resolve = resolver or _default_resolver
        try:
            addresses = await resolve(hostname)
        except OSError as exc:
            raise SSRFError(f"DNS resolution failed for {hostname}: {exc}") from exc
    if not addresses:
        raise SSRFError(f"DNS resolution returned nothing for {hostname}")
    for address in addresses:
        if not _is_public_ip(address):
            raise SSRFError(
                f"refused {hostname}: resolves to non-public address {address}"
            )
    return url
