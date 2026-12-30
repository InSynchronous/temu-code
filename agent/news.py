"""Live news RSS access for on-demand search and proactive breaking alerts."""

from __future__ import annotations

import email.utils
import hashlib
import html
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

DEFAULT_FEEDS = [
    ("google-us", "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"),
    ("google-world", "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en"),
    ("npr", "https://feeds.npr.org/1001/rss.xml"),
    ("bbc-world", "https://feeds.bbci.co.uk/news/world/rss.xml"),
]
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
MAX_FEED_BYTES = 1_500_000


class NewsError(RuntimeError):
    pass


def _clean(value, limit=300):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _parse_time(value):
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def item_id(link="", guid="", title="", source=""):
    basis = str(link or guid or "").strip()
    if not basis:
        basis = f"{source}|{title}"
    return hashlib.sha1(basis.encode("utf-8", errors="replace")).hexdigest()[:20]


def _local_tag(tag):
    text = str(tag or "")
    if "}" in text:
        return text.rsplit("}", 1)[1]
    return text


def _find_child(element, *names):
    wanted = set(names)
    for child in element:
        if _local_tag(child.tag) in wanted:
            return child
    return None


def _child_text(element, *names):
    for name in names:
        node = _find_child(element, name)
        if node is not None:
            if node.text and node.text.strip():
                return node.text
            href = node.attrib.get("href")
            if href:
                return href
    return ""


def _item_from_element(element, feed_label):
    title = _clean(_child_text(element, "title"), 320)
    if not title:
        return None
    link = ""
    link_node = _find_child(element, "link")
    if link_node is not None:
        link = (link_node.attrib.get("href") or link_node.text or "").strip()
    if not link:
        guid_node = _find_child(element, "guid", "id")
        if guid_node is not None and str(guid_node.text or "").startswith("http"):
            link = str(guid_node.text).strip()
    guid = _child_text(element, "guid", "id").strip()
    published_raw = _child_text(element, "pubDate", "published", "updated").strip()
    published = _parse_time(published_raw)
    snippet = _clean(_child_text(element, "description", "summary", "content"), 500)
    source = _clean(_child_text(element, "source"), 80) or feed_label
    return {
        "id": item_id(link=link, guid=guid, title=title, source=source),
        "title": title,
        "link": link,
        "source": source,
        "feed": feed_label,
        "published": published.astimezone(timezone.utc).isoformat() if published else "",
        "snippet": snippet,
    }


def parse_feed(raw, feed_label=""):
    if isinstance(raw, str):
        raw = raw.encode("utf-8", errors="replace")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise NewsError(f"bad feed xml: {str(exc)[:120]}") from exc
    items = []
    for element in root.iter():
        if _local_tag(element.tag) in ("item", "entry"):
            item = _item_from_element(element, feed_label)
            if item:
                items.append(item)
    return items


def fetch_feed(url, label="", timeout=12.0):
    request = urllib.request.Request(
        str(url),
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_FEED_BYTES + 1)
    except Exception as exc:  # noqa: BLE001
        raise NewsError(f"feed fetch failed: {str(exc)[:180]}") from exc
    if len(raw) > MAX_FEED_BYTES:
        raw = raw[:MAX_FEED_BYTES]
    return parse_feed(raw, label or urllib.parse.urlparse(str(url)).hostname or "news")


def search_feed_url(query):
    encoded = urllib.parse.quote_plus(str(query or "").strip())
    return (
        "https://news.google.com/rss/search?q="
        f"{encoded}&hl=en-US&gl=US&ceid=US:en"
    )


def fetch_all(feeds, timeout=12.0):
    """Fetch feeds and return (items, errors). Duplicate links are folded."""
    items = []
    errors = []
    seen = set()
    for label, url in feeds:
        try:
            batch = fetch_feed(url, label=label, timeout=timeout)
        except NewsError as exc:
            errors.append(f"{label or url}: {exc}")
            continue
        for item in batch:
            key = item.get("link") or item.get("id")
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
    return items, errors


def configured_feeds(extra_feeds=None, queries=None):
    feeds = list(extra_feeds or DEFAULT_FEEDS)
    for query in queries or []:
        text = " ".join(str(query or "").split())
        if text:
            feeds.append((f"search:{text[:50]}", search_feed_url(text)))
    return feeds


def search_news(query, limit=8, timeout=12.0):
    text = " ".join(str(query or "").split())
    if text:
        items = fetch_feed(search_feed_url(text), label="Google News", timeout=timeout)
    else:
        items, _errors = fetch_all(DEFAULT_FEEDS, timeout=timeout)
    items = sorted(
        items,
        key=lambda item: _parse_time(item.get("published")) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    out = []
    for item in items[: max(1, min(int(limit or 8), 20))]:
        out.append({
            "title": item["title"],
            "source": item["source"],
            "url": item["link"],
            "published": item["published"],
            "snippet": item["snippet"][:300],
        })
    return out
