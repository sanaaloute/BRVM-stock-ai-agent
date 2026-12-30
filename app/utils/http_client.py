"""Shared HTTP client using httpx + certifi for SSL verification (fixes CERTIFICATE_VERIFY_FAILED, UNEXPECTED_EOF_WHILE_READING)."""
from __future__ import annotations

import logging
import random
import socket
import ssl
import threading
import time

import ipaddress
from urllib.parse import urljoin, urlparse

import certifi
import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 10.0
DEFAULT_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"
HTTP_GET_RETRIES = 3
HTTP_GET_RETRY_DELAY = 2.0

# Explicit SSL context with certifi CA bundle for all HTTPS requests (trends, prediction, scrapers)
_SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())


def _is_retryable_ssl_error(exc: BaseException) -> bool:
    err_str = str(exc).lower()
    return (
        "ssl" in err_str
        or "eof" in err_str
        or "unexpected_eof" in err_str
        or "connection" in err_str
        or "timeout" in err_str
        or "timed out" in err_str
    )


_REDIRECT_CODES = {301, 302, 303, 307, 308}
_MAX_SAFE_REDIRECTS = 5


class UnsafeURLError(httpx.HTTPError):
    """Raised when a URL fails SSRF safety checks (never retried by http_get)."""


_DNS_CACHE: dict[str, tuple[float, list[str]]] = {}
_DNS_LOCK = threading.Lock()
_DNS_TTL_SEC = 120.0


def _resolved_ips(host: str) -> list[str]:
    """Resolve hostname A/AAAA records (120 s cache) for SSRF private-IP checks."""
    now = time.monotonic()
    with _DNS_LOCK:
        hit = _DNS_CACHE.get(host)
        if hit and now - hit[0] < _DNS_TTL_SEC:
            return list(hit[1])
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as e:
        raise UnsafeURLError(f"DNS resolution failed for {host!r}") from e
    ips = sorted({str(info[4][0]) for info in infos if info and info[4]})
    with _DNS_LOCK:
        if len(_DNS_CACHE) > 2048:
            _DNS_CACHE.clear()
        _DNS_CACHE[host] = (now, ips)
    return ips


def _assert_public_ip(ip_str: str) -> None:
    ip = ipaddress.ip_address(ip_str)
    if not ip.is_global or ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
        raise UnsafeURLError(f"Private/reserved IP not allowed: {ip_str}")


def _validate_safe_url(url: str, allowed_hosts) -> None:
    """Validate URL scheme, userinfo, port, host, DNS-resolved IPs and optional
    host allow-list.

    Blocks localhost, private/loopback/link-local/CGNAT/reserved targets (both
    IP literals — including decimal/hex encodings resolved via getaddrinfo — and
    hostnames resolving to non-public IPs), embedded credentials, non-80/443
    ports and non-http(s) schemes. Prevents SSRF to cloud metadata or internal
    services.
    """
    try:
        p = urlparse(url)
        port = p.port
    except ValueError as e:
        raise UnsafeURLError("Malformed URL") from e
    if (p.scheme or "").lower() not in ("http", "https"):
        raise UnsafeURLError(f"Unsupported URL scheme for fetch: {p.scheme!r}")
    if p.username is not None or p.password is not None:
        raise UnsafeURLError("Embedded URL credentials are not allowed")
    if port not in (None, 80, 443):
        raise UnsafeURLError(f"Non-standard port not allowed: {port}")
    host = (p.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain", "metadata") or host.endswith((".local", ".internal", ".lan", ".home")):
        raise UnsafeURLError(f"Host not allowed: {host!r}")
    is_literal = True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        is_literal = False
    if is_literal:
        _assert_public_ip(host)
    if allowed_hosts:
        ok = any(host == str(h).lower() or host.endswith("." + str(h).lower()) for h in allowed_hosts)
        if not ok:
            raise UnsafeURLError(f"Host outside allow-list: {host}")
    if not is_literal:
        ips = _resolved_ips(host)
        if not ips:
            raise UnsafeURLError(f"No DNS records for {host!r}")
        for ip_str in ips:
            _assert_public_ip(ip_str)


def _http_get_checked(
    url: str, *, timeout: float, request_headers: dict, verify_ctx, allowed_hosts
) -> httpx.Response:
    """GET with manual redirect hops validated on every hop (no SSRF via redirect)."""
    current = url
    for _hop in range(_MAX_SAFE_REDIRECTS + 1):
        _validate_safe_url(current, allowed_hosts)
        with httpx.Client(verify=verify_ctx, timeout=httpx.Timeout(timeout), follow_redirects=False) as client:
            resp = client.get(current, headers=request_headers)
        if resp.status_code in _REDIRECT_CODES:
            loc = resp.headers.get("location") or ""
            if not loc:
                return resp
            current = urljoin(current, loc)
            continue
        return resp
    raise httpx.HTTPError("Too many redirects while fetching URL")


def http_get(
    url: str,
    *,
    timeout: float | None = None,
    headers: dict[str, str] | None = None,
    retries: int = HTTP_GET_RETRIES,
    verify: bool = True,
    allowed_hosts=None,
) -> httpx.Response:
    """
    GET url with SSL verification via certifi and configurable timeout.
    Retries on transient SSL/connection errors (e.g. UNEXPECTED_EOF_WHILE_READING).
    Set verify=False to skip certificate verification (e.g. for hosts with bad chains).
    Caller should call response.raise_for_status() and use response.text as needed.
    """
    timeout = timeout if timeout is not None else DEFAULT_TIMEOUT
    request_headers = headers if headers is not None else {"User-Agent": DEFAULT_USER_AGENT}
    verify_ctx: bool | ssl.SSLContext = _SSL_CONTEXT if verify else False
    last_exc: BaseException | None = None
    for attempt in range(max(1, retries)):
        try:
            if allowed_hosts is not None:
                return _http_get_checked(
                    url, timeout=timeout, request_headers=request_headers,
                    verify_ctx=verify_ctx, allowed_hosts=allowed_hosts,
                )
            with httpx.Client(
                verify=verify_ctx,
                timeout=httpx.Timeout(timeout),
                follow_redirects=True,
            ) as client:
                return client.get(url, headers=request_headers)
        except UnsafeURLError:
            raise  # SSRF / policy rejections must never be retried
        except (httpx.HTTPError, OSError) as e:
            last_exc = e
            # httpx timeout exceptions stringify as "timed out"; always retryable
            retryable = isinstance(e, httpx.TimeoutException) or _is_retryable_ssl_error(e)
            if attempt < retries - 1 and retryable:
                delay = HTTP_GET_RETRY_DELAY * (attempt + 1) + random.uniform(0, 0.5)
                logger.warning("HTTP GET %s failed (attempt %s/%s): %s. Retrying in %.1fs.", url, attempt + 1, retries, e, delay)
                time.sleep(delay)
            else:
                raise
    raise last_exc or RuntimeError("http_get failed")
