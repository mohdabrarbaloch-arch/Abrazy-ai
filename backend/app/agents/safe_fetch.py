"""Fetch public web pages without letting agents reach private networks (SSRF guard, audit S12).

An agent's read_url tool takes URLs from users and from model output, and a fetched page can
inject instructions. Without a guard it could read cloud metadata (169.254.169.254), the local
Ollama server, Redis, or anything else on the server's network.

Rules: http/https only, default ports or 80/443/8080/8443, every resolved address must be public,
every redirect is checked again, responses are capped in size.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
ALLOWED_PORTS = {None, 80, 443, 8080, 8443}


class BlockedURL(ValueError):
    """The URL points somewhere agents may not go."""


def _ip_is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def check_url(url: str) -> str:
    """Raise BlockedURL unless `url` is http(s) on an allowed port and resolves only to public IPs."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise BlockedURL("only http and https URLs are allowed")
    host = parts.hostname
    if not host:
        raise BlockedURL("URL has no host")
    if parts.username or parts.password:
        raise BlockedURL("URLs with credentials are not allowed")
    try:
        port = parts.port
    except ValueError:
        raise BlockedURL("invalid port")
    if port not in ALLOWED_PORTS:
        raise BlockedURL(f"port {port} is not allowed")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise BlockedURL("host does not resolve")
    ips = {info[4][0] for info in infos}
    if not ips or not all(_ip_is_public(ip) for ip in ips):
        raise BlockedURL("URL points to a private or internal address")
    return url


async def fetch_public(url: str, *, headers: dict | None = None, timeout: float = 12.0) -> httpx.Response:
    """GET a public URL, checking every redirect hop. Body is truncated at MAX_BYTES."""
    current = url
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await check_url(current)
            async with client.stream("GET", current, headers=headers) as resp:
                if resp.is_redirect and resp.headers.get("location"):
                    current = urljoin(current, resp.headers["location"])
                    continue
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body.extend(chunk)
                    if len(body) >= MAX_BYTES:
                        break
                # Body is already decompressed, so drop the encoding/length headers.
                clean = {k: v for k, v in resp.headers.items()
                         if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
                return httpx.Response(
                    status_code=resp.status_code,
                    headers=clean,
                    content=bytes(body[:MAX_BYTES]),
                    request=resp.request,
                )
    raise BlockedURL("too many redirects")
