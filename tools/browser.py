from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from core.state import ToolResult
from tools.base import BaseTool

_ALLOWED_SCHEMES = {"http", "https"}
_BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal"}


class UnsafeURLError(ValueError):
    pass


def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise UnsafeURLError(f"Unsupported scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").lower()
    if not host:
        raise UnsafeURLError("Missing hostname")
    if host in _BLOCKED_HOSTNAMES:
        raise UnsafeURLError(f"Blocked host: {host}")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"DNS lookup failed for {host}") from exc
    for info in infos:
        addr = info[4][0].split("%", 1)[0]  # strip IPv6 zone id
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise UnsafeURLError(f"Blocked internal address: {addr}")
    return url


class BrowserTool(BaseTool):
    name = "browser"
    description = "Fetch a public web page and extract title + readable excerpt"

    def __init__(self, max_excerpt_chars: int = 2400, user_agent: str = "DeepResearch-X/1.0"):
        self._max_excerpt_chars = max_excerpt_chars
        self._headers = {"User-Agent": user_agent}

    async def execute(self, payload: dict) -> ToolResult:
        raw_url = (payload.get("url") or "").strip()
        if not raw_url:
            return ToolResult(tool_name=self.name, success=False, output="Missing 'url'.")

        try:
            url = _validate_url(raw_url)
        except UnsafeURLError as exc:
            return ToolResult(tool_name=self.name, success=False, output=str(exc))

        timeout = min(int(payload.get("timeout", 15)), 30)
        max_redirects = 5
        current = url
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, headers=self._headers) as client:
            for _ in range(max_redirects + 1):
                resp = await client.get(current)
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        break
                    next_url = str(httpx.URL(current).join(location))
                    try:
                        current = _validate_url(next_url)
                    except UnsafeURLError as exc:
                        return ToolResult(tool_name=self.name, success=False, output=f"Unsafe redirect: {exc}")
                    continue
                resp.raise_for_status()
                break
            else:
                return ToolResult(tool_name=self.name, success=False, output="Too many redirects.")

        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type and "text" not in content_type:
            return ToolResult(
                tool_name=self.name,
                success=False,
                output=f"Unsupported content-type: {content_type}",
                metadata={"status": resp.status_code},
            )

        soup = BeautifulSoup(resp.text, "html.parser")
        title = (soup.title.string or "Untitled").strip() if soup.title and soup.title.string else "Untitled"
        text = " ".join(part.strip() for part in soup.get_text(" ").split())
        excerpt = text[: self._max_excerpt_chars]
        return ToolResult(
            tool_name=self.name,
            success=True,
            output=f"Title: {title}\nURL: {url}\nExcerpt:\n{excerpt}",
            metadata={"status": resp.status_code, "title": title, "bytes": len(resp.content)},
        )
