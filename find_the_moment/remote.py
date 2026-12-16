"""Public HTTP transport shared by previews, feeds, captions and media downloads."""

import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit

import urllib3


def resolve(url):
    if any(ord(c) < 33 or c == "\\" for c in url) or len(url) > 8192:
        raise ValueError("Invalid URL.")
    p = urlsplit(url)
    if (
        p.scheme not in {"http", "https"}
        or not p.hostname
        or p.username is not None
        or "%" in p.netloc
        or p.port not in {None, 80, 443}
    ):
        raise ValueError("Use public HTTP(S) links without credentials on standard ports.")
    addresses = [
        ipaddress.ip_address(row[4][0])
        for row in socket.getaddrinfo(
            p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
    ]
    if not addresses or any(
        not a.is_global
        or a.is_multicast
        or a.is_reserved
        or a.is_loopback
        or a.is_link_local
        or getattr(a, "ipv4_mapped", None)
        for a in addresses
    ):
        raise ValueError("Only public network addresses are allowed.")
    # Prefer IPv4 on dual-stack hosts. Some systems resolve AAAA without a usable route.
    return p, str(min(addresses, key=lambda address: address.version))


def public_url(url):
    return resolve(url)[0]


def fetch(url, limit, *, output=None, method="GET", data=None, headers=None, youtube=False):
    """Connect to the checked IP. Preserve TLS hostname validation and recheck every hop."""
    deadline = time.monotonic() + 300
    for _ in range(6):
        p, ip = resolve(url)
        host = p.hostname.encode("idna").decode()
        if youtube and (
            p.scheme != "https"
            or not any(
                host == d or host.endswith("." + d)
                for d in (
                    "youtube.com",
                    "youtu.be",
                    "googlevideo.com",
                    "youtubei.googleapis.com",
                    "ytimg.com",
                )
            )
        ):
            raise ValueError("Unsupported YouTube host.")
        kwargs = {
            "host": ip,
            # Explicit ports keep IPv6 literals out of HTTPConnection's host:port parser.
            "port": p.port or (443 if p.scheme == "https" else 80),
            "timeout": urllib3.Timeout(connect=8, read=25),
            "retries": False,
        }
        pool = (
            urllib3.HTTPSConnectionPool(**kwargs, server_hostname=host, assert_hostname=host)
            if p.scheme == "https"
            else urllib3.HTTPConnectionPool(**kwargs)
        )
        with pool:
            request_headers = {
                k: v
                for k, v in (headers or {}).items()
                if k.lower()
                in {
                    "user-agent",
                    "accept",
                    "content-type",
                    "origin",
                    "referer",
                    "x-youtube-client-name",
                    "x-youtube-client-version",
                }
            }
            request_headers.update({"Host": p.netloc, "Accept-Encoding": "identity"})
            with pool.urlopen(
                method,
                (p.path or "/") + ("?" + p.query if p.query else ""),
                headers=request_headers,
                body=data,
                redirect=False,
                preload_content=False,
                decode_content=False,
            ) as response:
                if response.status in {301, 302, 303, 307, 308}:
                    if data or not response.headers.get("Location"):
                        raise ValueError("Unsupported redirect.")
                    url = urljoin(url, response.headers["Location"])
                    continue
                if not 200 <= response.status < 300:
                    raise ValueError(f"Source returned HTTP {response.status}.")
                if method == "HEAD":
                    return response.headers, b""
                if int(response.headers.get("Content-Length") or 0) > limit:
                    raise ValueError("Download exceeds size limit.")
                buf = bytearray()
                size = 0
                for chunk in response.stream(65536, decode_content=False):
                    size += len(chunk)
                    if size > limit or time.monotonic() > deadline:
                        raise ValueError("Download exceeded size or time limit.")
                    if output is None:
                        buf.extend(chunk)
                    else:
                        output.write(chunk)
                return response.headers, bytes(buf)
    raise ValueError("Too many redirects.")
