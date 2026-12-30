"""Read-only web search and page fetch tools."""

from __future__ import annotations

import html
import ipaddress
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

DEFAULT_SEARCH_URL = "https://www.bing.com/search?format=rss&q={query}"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
MAX_FETCH_BYTES = 600_000
MAX_TEXT_CHARS = 6000


class WebError(RuntimeError):
    pass


def _clean_text(value, limit=500):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _allow_private():
    return os.environ.get("DISPATCH_WEB_ALLOW_PRIVATE", "").strip().lower() in ("1", "true", "yes")


def assert_public_url(url):
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise WebError("only http and https URLs are allowed")
    if _allow_private():
        return
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebError(f"could not resolve host: {str(exc)[:120]}") from exc
    for info in infos:
        address = str(info[4][0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise WebError("host did not resolve to a valid address")
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise WebError("private or local URLs are not allowed")
    return


def _search_url(query):
    template = os.environ.get("DISPATCH_WEB_SEARCH_URL") or DEFAULT_SEARCH_URL
    if "{query}" in template:
        return template.format(query=urllib.parse.quote_plus(query))
    sep = "&" if "?" in template else "?"
    return template + sep + "q=" + urllib.parse.quote_plus(query)


def _parse_rss(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    results = []
    for item in root.iter("item"):
        title = _clean_text(item.findtext("title"), 220)
        link = _clean_text(item.findtext("link"), 600)
        snippet = _clean_text(item.findtext("description"), 450)
        if title or link:
            results.append({"title": title, "url": link, "snippet": snippet})
    return results


def _parse_html_results(text):
    anchor = re.compile(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
    results = []
    for href, title in anchor.findall(text)[:10]:
        url = html.unescape(href)
        parsed = urllib.parse.urlparse(url)
        if parsed.netloc.endswith("duckduckgo.com") and parsed.query:
            target = urllib.parse.parse_qs(parsed.query).get("uddg")
            if target:
                url = urllib.parse.unquote(target[0])
        results.append({"title": _clean_text(title, 220), "url": url[:600], "snippet": ""})
    return results


def search(query, limit=5):
    query = " ".join(str(query or "").split())
    if not query:
        raise WebError("query is required")
    if len(query) > 400:
        raise WebError("query is too long")
    try:
        limit = max(1, min(int(limit or 5), 10))
    except (TypeError, ValueError):
        limit = 5
    url = _search_url(query)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/xml, text/xml, text/html;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read(MAX_FETCH_BYTES)
            content_type = response.headers.get("Content-Type") or ""
    except urllib.error.HTTPError as exc:
        raise WebError(f"search http {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise WebError(f"search failed: {str(exc)[:160]}") from exc
    text = raw.decode("utf-8", "replace")
    lowered = text[:300].lower()
    if "xml" in content_type.lower() or "<rss" in lowered or lowered.lstrip().startswith("<?xml"):
        results = _parse_rss(text)
    else:
        results = _parse_html_results(text)
    return {"query": query, "results": results[:limit]}


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        assert_public_url(target)
        return super().redirect_request(req, fp, code, msg, headers, target)


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "canvas"}
    BLOCK = {"p", "div", "section", "article", "main", "header", "footer", "h1", "h2", "h3", "h4", "li", "br", "tr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_title = False
        self.title_parts = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag == "title":
            self.in_title = True
        elif tag in self.BLOCK and not self.skip_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag == "title":
            self.in_title = False
        elif tag in self.BLOCK and not self.skip_depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        if self.skip_depth:
            return
        text = re.sub(r"\s+", " ", data or "").strip()
        if text:
            self.parts.append(text + " ")


def fetch(url):
    url = str(url or "").strip()
    assert_public_url(url)
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html, text/plain;q=0.9, application/xhtml+xml;q=0.8"})
    try:
        with opener.open(request, timeout=15) as response:
            raw_ct = response.headers.get("Content-Type") or ""
            content_type = raw_ct.split(";", 1)[0].strip().lower()
            charset_match = re.search(r"charset=([A-Za-z0-9._-]+)", raw_ct, re.I)
            charset = charset_match.group(1) if charset_match else "utf-8"
            final_url = response.geturl()
            raw = response.read(MAX_FETCH_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise WebError(f"fetch http {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise WebError(f"fetch failed: {str(exc)[:160]}") from exc
    if content_type and not (content_type.startswith("text/") or content_type in ("application/xhtml+xml", "application/xml", "application/json")):
        raise WebError(f"unsupported content type: {content_type}")
    truncated = len(raw) > MAX_FETCH_BYTES
    raw = raw[:MAX_FETCH_BYTES]
    try:
        text = raw.decode(charset, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    title = ""
    if content_type in ("", "text/html", "application/xhtml+xml") and "<" in text[:2000]:
        parser = _TextExtractor()
        try:
            parser.feed(text)
            parser.close()
        except Exception:  # noqa: BLE001
            pass
        title = _clean_text(" ".join(parser.title_parts), 200)
        body = "".join(parser.parts)
        body = re.sub(r"[ \t]+", " ", body)
        body = re.sub(r"\n\s*\n+", "\n", body).strip()
    else:
        body = re.sub(r"\s+", " ", text).strip()
    if len(body) > MAX_TEXT_CHARS:
        body = body[:MAX_TEXT_CHARS].rstrip()
        truncated = True
    return {"url": final_url, "title": title, "text": body, "truncated": truncated}
