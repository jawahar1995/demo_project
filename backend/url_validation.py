"""Server-side URL validation — blocks SSRF targets in project URLs."""
from __future__ import annotations

import os
import ipaddress
import socket
from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException


_BLOCKED_HOSTNAMES = frozenset({
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
})


def _is_blocked_ip(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if addr.is_private or addr.is_loopback or addr.is_link_local:
        return True
    if addr.is_reserved:
        return True
    if isinstance(addr, ipaddress.IPv4Address):
        if addr in ipaddress.IPv4Network("169.254.0.0/16"):
            return True
        if addr in ipaddress.IPv4Network("0.0.0.0/8"):
            return True
    return False


def validate_target_url(url: str, *, allow_localhost: bool = False) -> str:
    """Return normalized URL or raise HTTPException 400."""
    raw = (url or "").strip()
    if not raw:
        raise HTTPException(400, "URL is required")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "URL must use http or https")
    if not parsed.netloc:
        raise HTTPException(400, "URL must include a host")
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        raise HTTPException(400, "URL must include a host")
    if host in _BLOCKED_HOSTNAMES and not allow_localhost:
        raise HTTPException(400, "URL host is not allowed")
    if host.endswith(".localhost") and not allow_localhost:
        raise HTTPException(400, "URL host is not allowed")

    try:
        addr = ipaddress.ip_address(host)
        if _is_blocked_ip(addr) and not allow_localhost:
            raise HTTPException(400, "URL must not target private or link-local addresses")
    except ValueError:
        pass

    if not allow_localhost:
        try:
            for info in socket.getaddrinfo(host, None):
                sockaddr = info[4]
                ip_str = sockaddr[0] if sockaddr else None
                if not ip_str:
                    continue
                addr = ipaddress.ip_address(ip_str)
                if _is_blocked_ip(addr):
                    raise HTTPException(
                        400,
                        "URL resolves to a private or metadata address",
                    )
        except HTTPException:
            raise
        except socket.gaierror:
            raise HTTPException(400, f"Could not resolve host: {host}")
        except OSError:
            raise HTTPException(400, f"Could not resolve host: {host}")

    return raw


def allow_localhost_urls() -> bool:
    flag = (os.environ.get("ALLOW_LOCALHOST_TARGET_URLS") or "").lower()
    return flag in ("1", "true", "yes", "y")


def is_production_env() -> bool:
    return (os.environ.get("GREENLIGHT_ENV") or "").strip().lower() == "production"