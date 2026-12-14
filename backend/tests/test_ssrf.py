"""SSRF guard: only public http/https destinations may be fetched."""
import asyncio

import pytest

from app.services.ssrf import SSRFError, validate_public_url


def run(coro):
    return asyncio.run(coro)


async def public_resolver(hostname):
    return ["93.184.216.34"]


async def private_resolver(hostname):
    return ["10.0.0.5"]


async def mixed_resolver(hostname):
    return ["93.184.216.34", "192.168.1.1"]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://arxiv.org/paper.pdf",
        "https://localhost/paper.pdf",
        "https://127.0.0.1/paper.pdf",
        "https://10.0.0.5/paper.pdf",
        "https://192.168.0.1/paper.pdf",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/paper.pdf",
        "https://printer.local/paper.pdf",
    ],
)
def test_refuses_local_and_private_destinations(url):
    with pytest.raises(SSRFError):
        run(validate_public_url(url, resolver=public_resolver))


def test_refuses_hostname_resolving_to_private_address():
    with pytest.raises(SSRFError):
        run(validate_public_url("https://arxiv.org/pdf/x", resolver=private_resolver))


def test_refuses_when_any_resolved_address_is_private():
    with pytest.raises(SSRFError):
        run(validate_public_url("https://arxiv.org/pdf/x", resolver=mixed_resolver))


def test_accepts_public_destination():
    url = "https://arxiv.org/pdf/1706.03762"
    assert run(validate_public_url(url, resolver=public_resolver)) == url


def test_via_proxy_skips_fake_ip_dns_but_refuses_literals():
    # Behind a proxy, local DNS may return fake IPs; hostname checks are
    # skipped because the proxy resolves and connects.
    url = "https://arxiv.org/pdf/1706.03762"
    assert run(validate_public_url(url, resolver=private_resolver, via_proxy=True)) == url
    # IP literals and localhost are refused either way: a proxy would
    # connect to its own loopback for those.
    with pytest.raises(SSRFError):
        run(validate_public_url("https://127.0.0.1/admin", via_proxy=True))
    with pytest.raises(SSRFError):
        run(validate_public_url("https://localhost/admin", via_proxy=True))
