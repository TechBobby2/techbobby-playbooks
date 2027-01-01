"""proxyguard: read the 407 that HTTP clients disagree on, and decide the proxy for a URL.

Measured against requests 2.34.2, httpx 0.28.1, urllib (CPython 3.12.16), aiohttp 3.14.5
and curl 8.14.1 on one Linux host.
"""
from __future__ import annotations

import ipaddress
import os
import urllib.error
from typing import Mapping
from urllib.parse import quote, urlsplit, urlunsplit


def classify(value: object) -> str:
    """Classify an exception, a status code or None as one of the tags below."""
    if value is None:
        return "ok"
    if isinstance(value, int):
        if value == 407:
            return "proxy_407"
        if value == 401:
            return "origin_401"
        return "ok" if 200 <= value < 400 else "http_error"
    if isinstance(value, urllib.error.HTTPError):
        return "proxy_407" if value.code == 407 else ("origin_401" if value.code == 401
                                                      else "http_error")
    message = _message(value)
    name = type(value).__name__
    if "tunnel connection failed: 407" in message or "407 proxy authentication required" in message:
        return "tunnel_407"
    if name == "ClientHttpProxyError" and _status_of(value) == 407:
        return "tunnel_407"
    if "tunnel connection failed" in message:
        return "tunnel_failed"
    if name in ("ProxyError", "ClientHttpProxyError") or "unable to connect to proxy" in message:
        return "proxy_unreachable"
    if name in ("URLError", "ConnectError", "ClientConnectorError"):
        return "connect_failed"
    return "other"


def _status_code(value: object) -> int | None:
    """Read a status given as a number or as the text curl prints for -w %{http_code}."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def classify_curl(returncode: int, stderr: str = "",
                  http_code: int | str | None = None) -> str:
    """Classify curl's exit code and stderr, plus the status from -w %{http_code} if read.

    Over plain HTTP curl exits 0 on a 407 proxy response and prints the body, so with only
    the exit code it cannot be told from a 200: pass the status curl printed with
    -w %{http_code} (http_code=407) or let --fail turn it into exit 22. The status may be
    the number 407 or the text curl prints ("407", " 407 "); text that does not parse as
    a number is ignored, and "000" reads as 0. Exit 6 is a host name that did not resolve;
    exit 5 is the proxy name.
    """
    text = stderr.lower()
    if _status_code(http_code) == 407 or "returned error: 407" in text:
        return "proxy_407"
    if returncode == 0:
        return "ok"
    if returncode == 56 and "connect tunnel failed" in text:
        return "tunnel_407" if "407" in text else "tunnel_failed"
    if returncode == 22:
        return "http_error"
    if returncode == 7:
        return "connect_failed"
    if returncode == 6:
        return "host_unresolved"
    if returncode == 5:
        return "proxy_unreachable"
    return "other"


def _message(value: object) -> str:
    parts = [str(value)]
    current = value if isinstance(value, BaseException) else None
    depth = 0
    while current is not None and depth < 4:
        current = current.__cause__ or current.__context__
        if current is None:
            break
        parts.append(str(current))
        depth += 1
    return " ".join(parts).lower()


def _status_of(value: object) -> int | None:
    status = getattr(value, "status", None)
    if isinstance(status, int):
        return status
    return None


def redact(url: str) -> str:
    """Return the URL with any password in the userinfo replaced by three asterisks."""
    parts = urlsplit(url)
    if "@" not in parts.netloc:
        return url
    userinfo, _, hostport = parts.netloc.rpartition("@")
    user, sep, _password = userinfo.partition(":")
    masked = f"{user}{sep}***" if sep else userinfo
    return urlunsplit((parts.scheme, f"{masked}@{hostport}", parts.path, parts.query,
                       parts.fragment))


def with_credentials(proxy_url: str, username: str, password: str) -> str:
    """Insert percent-encoded credentials into an http(s) proxy URL."""
    parts = urlsplit(proxy_url)
    hostport = parts.netloc.rpartition("@")[2]
    userinfo = f"{quote(username, safe='')}:{quote(password, safe='')}"
    return urlunsplit((parts.scheme, f"{userinfo}@{hostport}", parts.path, parts.query,
                       parts.fragment))


def _entry_matches(host: str, port: int | None, entry: str) -> bool:
    entry = entry.strip().lower()
    if not entry:
        return False
    if entry == "*":
        return True
    if "://" in entry:
        entry = urlsplit(entry).netloc
    host = host.lower().strip("[]")
    entry_port: str | None = None
    if entry.count(":") == 1 and not entry.startswith("["):
        candidate_host, _, candidate_port = entry.partition(":")
        if candidate_port.isdigit():
            entry, entry_port = candidate_host, candidate_port
    if entry_port is not None and str(port) != entry_port:
        return False
    if "/" in entry:
        try:
            network = ipaddress.ip_network(entry, strict=False)
        except ValueError:
            return False
        try:
            return ipaddress.ip_address(host) in network
        except ValueError:
            return False
    entry = entry.lstrip(".")
    return host == entry or host.endswith("." + entry)


def bypasses(host: str, port: int | None, no_proxy: str | None) -> bool:
    """True when host:port matches a NO_PROXY list entry (exact, suffix, CIDR or *)."""
    if not no_proxy:
        return False
    entries = [item for chunk in no_proxy.replace(" ", ",").split(",") for item in [chunk]]
    return any(_entry_matches(host, port, entry) for entry in entries)


def env_proxy(scheme: str, host: str, port: int | None,
              environ: Mapping[str, str] | None = None) -> tuple[str | None, str]:
    """Resolve the proxy URL with this module's own standalone rules.

    An opinionated helper, not a rule the clients share: lower case wins, upper-case
    HTTP_PROXY is dropped when REQUEST_METHOD is set, ALL_PROXY is a fallback and https
    never takes HTTP_PROXY. It matches CIDR NO_PROXY entries and reads ALL_PROXY where
    httpx, urllib and curl do not all do so (Table 6 of the runbook).

    Returns (proxy_url or None, reason). reason is one of proxy, no_proxy, httpoxy, none.
    """
    env = os.environ if environ is None else environ
    lower = {key.lower(): value for key, value in env.items() if value}
    if bypasses(host, port, env.get("no_proxy") or env.get("NO_PROXY")):
        return None, "no_proxy"
    scheme = scheme.lower()
    specific_lower = env.get(f"{scheme}_proxy")
    specific_upper = env.get(f"{scheme.upper()}_PROXY")
    if specific_lower:
        return specific_lower, "proxy"
    if specific_upper:
        if scheme == "http" and env.get("REQUEST_METHOD"):
            return None, "httpoxy"
        return specific_upper, "proxy"
    if lower.get("all_proxy"):
        return lower["all_proxy"], "proxy"
    return None, "none"
