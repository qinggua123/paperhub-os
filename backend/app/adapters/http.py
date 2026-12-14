"""Shared HTTP client construction for API adapters.

The proxy is read from the environment explicitly and NO_PROXY is not
consulted. httpx fails to parse bracketed IPv6 entries in NO_PROXY
(observed in the development VM), which would crash every outbound call.
This service only calls public scholarly APIs, so per-host proxy bypass
is not needed.
"""
from __future__ import annotations

import os
import ssl

import httpx


def proxy_from_env() -> str | None:
    return (
        os.environ.get("HTTPS_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("http_proxy")
        or None
    )


def make_client(
    transport: httpx.AsyncBaseTransport | None = None,
    headers: dict | None = None,
    timeout: float = 20.0,
) -> httpx.AsyncClient:
    if transport is not None:
        return httpx.AsyncClient(
            transport=transport, timeout=timeout, headers=headers or {}
        )
    proxy = proxy_from_env()
    return httpx.AsyncClient(
        proxy=proxy,
        trust_env=False,
        timeout=timeout,
        headers=headers or {},
        # System CA store instead of the certifi bundle, so a deployment
        # behind a TLS-inspecting proxy with a locally installed CA works.
        verify=ssl.create_default_context(),
    )
