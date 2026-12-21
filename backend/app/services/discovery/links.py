"""Turns a pasted careers link into (provider, board, region).

A Greenhouse or Lever link is read directly. Any other page is downloaded once and searched for a link
or embed pointing at one of those boards; nothing else is scraped from it.

The URL is user input fetched by the server, so only public http(s) addresses on default ports are
allowed, checked again on every redirect.
"""
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlsplit

import httpx

from app.services.discovery.sources import SourceError

MAX_BYTES = 2_000_000
MAX_REDIRECTS = 3

_END = r"(?![A-Za-z0-9._-])"
_PATTERNS = [
    ("greenhouse", r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/embed/job_(?:board(?:/js)?|app)\?(?:[^\"'\s<>]*?&(?:amp;)?)?for="),
    ("greenhouse", r"boards-api\.greenhouse\.io/v1/boards/"),
    ("greenhouse", r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?!embed" + _END + ")"),
    ("lever", r"jobs(?P<eu>\.eu)?\.lever\.co/"),
    ("lever", r"api(?P<eu>\.eu)?\.lever\.co/v0/postings/"),
]
_BOARDS = [(p, re.compile(r"(?<![A-Za-z0-9-])" + rx + r"(?P<board>[A-Za-z0-9_-]+)", re.I)) for p, rx in _PATTERNS]

UNSUPPORTED = ("No Greenhouse or Lever job board found at that link. "
               "Only companies that use one of these two can be followed.")


class LinkError(SourceError):
    pass


class NoBoard(LinkError):
    """The page opened, but it doesn't use Greenhouse or Lever."""


# These forbid automated collection in their terms.
JOB_PORTALS = ("linkedin.", "naukri.", "indeed.")


def is_job_portal(url: str) -> bool:
    host = (urlsplit(url if "://" in url else f"https://{url}").hostname or "").removeprefix("www.")
    return any(host.startswith(p) or f".{p}" in host for p in JOB_PORTALS)


def find_board(text: str) -> tuple[str, str, str] | None:
    for provider, rx in _BOARDS:
        m = rx.search(text)
        if m:
            region = "eu" if m.groupdict().get("eu") else "us"
            return provider, m["board"].lower(), region
    return None


def _check_public(url: str) -> None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise LinkError("That link isn't valid.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise LinkError("That link isn't valid.")
    if port not in (None, 80, 443) or parts.username or parts.password:
        raise LinkError("That link isn't allowed.")
    try:
        infos = socket.getaddrinfo(parts.hostname, None)
    except (OSError, UnicodeError) as exc:
        raise LinkError("Couldn't find that website. Check the link.") from exc
    if not all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise LinkError("That link isn't allowed.")


def _download(client: httpx.Client, url: str) -> tuple[str, str]:
    """Returns (final_url, text)."""
    for _ in range(MAX_REDIRECTS + 1):
        _check_public(url)
        try:
            with client.stream("GET", url, follow_redirects=False) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    if found := find_board(url):
                        return url, ""
                    continue
                if r.status_code >= 400:
                    raise LinkError(f"The website refused the request (HTTP {r.status_code}).")
                data = bytearray()
                for chunk in r.iter_bytes():
                    data += chunk
                    if len(data) >= MAX_BYTES:
                        break
                return url, data[:MAX_BYTES].decode("utf-8", errors="replace")
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise LinkError("Couldn't open that website. Check the link.") from exc
    raise LinkError("That link redirects too many times.")


def resolve(client: httpx.Client, link: str) -> tuple[str, str, str]:
    url = link if "://" in link else f"https://{link}"
    try:
        host_and_rest = url.split("://", 1)[1]
        direct = find_board(host_and_rest) if ".greenhouse.io" in (urlsplit(url).hostname or "") \
            or ".lever.co" in (urlsplit(url).hostname or "") else None
    except ValueError as exc:
        raise LinkError("That link isn't valid.") from exc
    if direct:
        return direct
    final, text = _download(client, url)
    found = find_board(final) or find_board(text.replace("\\/", "/"))
    if not found:
        raise NoBoard(UNSUPPORTED)
    return found
