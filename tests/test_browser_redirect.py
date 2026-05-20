"""Tests for the browser tool's redirect handling.

These verify that the SSRF guard cannot be bypassed by an attacker-controlled
redirect chain that ends at a private IP.
"""

from unittest.mock import patch

import httpx
import pytest

from tools.browser import BrowserTool


class _Resp:
    def __init__(self, status_code, headers=None, text="", content=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=None, response=None)


def _fake_resolver(host, *_a, **_k):
    # First hostname returns a public IP, second resolves to localhost.
    if host == "good.example":
        return [(0, 0, 0, "", ("93.184.216.34", 0))]
    if host == "evil.example":
        return [(0, 0, 0, "", ("127.0.0.1", 0))]
    raise OSError(f"unexpected host {host}")


@pytest.mark.asyncio
async def test_redirect_to_private_ip_is_blocked():
    tool = BrowserTool()

    seq = iter(
        [
            _Resp(302, headers={"location": "http://evil.example/secret"}),
        ]
    )

    async def fake_get(self, url):
        return next(seq)

    with patch("tools.browser.socket.getaddrinfo", side_effect=_fake_resolver), patch.object(
        httpx.AsyncClient, "get", fake_get
    ):
        result = await tool.execute({"url": "http://good.example/"})

    assert result.success is False
    assert "Unsafe redirect" in result.output
