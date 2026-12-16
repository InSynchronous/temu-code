#!/usr/bin/env python3
"""Read links that show up in a chat before the clone replies.

Supports generic articles, Hacker News items, X/Twitter oEmbed, YouTube oEmbed,
GitHub pages, images, and PDFs. Text only: images are identified, not described.
All fetching is local and SSRF-guarded.
"""

import base64
import html
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

URL_RE = re.compile(r"https?://[^\s<>\"']+")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
MAX_BYTES = 2_000_000
TIMEOUT = 7
TEXT_LIMIT = 1400


def extract_urls(texts, limit=3):
    seen, urls = set(), []
    for text in texts:
        for raw in URL_RE.findall(text or ""):
            url = raw.rstrip(").,;:!?'\"")
            if url in seen:
                continue
            seen.add(url)
            urls.append(url)
            if len(urls) >= limit:
                return urls
    return urls


def safe_url(url):
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in ("localhost", "localhost.localdomain", "0.0.0.0"):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False
    return True


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not safe_url(newurl):
            raise urllib.error.HTTPError(newurl, code, "blocked redirect", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SafeRedirect)


def fetch_bytes(url, headers=None, limit=MAX_BYTES):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        **(headers or {}),
    })
    with OPENER.open(req, timeout=TIMEOUT) as response:
        if not safe_url(response.geturl()):
            raise ValueError("blocked final url")
        content_type = response.headers.get_content_type()
        raw = response.read(limit)
        return content_type, raw, response.geturl()


def read_image_data(url, limit=4_000_000):
    if not safe_url(url):
        return None
    try:
        content_type, raw, _ = fetch_bytes(url, limit=limit)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if not content_type.startswith("image/") or not raw or len(raw) > limit:
        return None
    return f"data:{content_type};base64,{base64.b64encode(raw).decode()}"


def strip_tags(text):
    text = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def meta(html_text, key):
    patterns = [
        rf'<meta[^>]+property=["\']{re.escape(key)}["\'][^>]+content=["\']([^"\']*)["\']',
        rf'<meta[^>]+name=["\']{re.escape(key)}["\'][^>]+content=["\']([^"\']*)["\']',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+property=["\']{re.escape(key)}["\']',
    ]
    for pattern in patterns:
        match = re.search(pattern, html_text, re.I)
        if match:
            return html.unescape(match.group(1)).strip()
    return ""


def article_text(html_text):
    body = re.sub(r"(?is)<(script|style|noscript|nav|footer|header|aside).*?</\1>", " ", html_text)
    paragraphs = re.findall(r"(?is)<p[^>]*>(.*?)</p>", body)
    text = " ".join(strip_tags(p) for p in paragraphs)
    if len(text) < 160:
        text = strip_tags(body)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:TEXT_LIMIT]


def base_result(url):
    return {"url": url, "ok": False, "title": "", "site": "", "description": "", "text": "", "image": "", "error": ""}


def read_html(url, raw, content_type, final_url):
    text = raw.decode("utf-8", errors="replace")
    title = meta(text, "og:title") or meta(text, "twitter:title")
    if not title:
        match = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
        title = strip_tags(match.group(1)) if match else ""
    description = meta(text, "og:description") or meta(text, "description") or meta(text, "twitter:description")
    site = meta(text, "og:site_name") or urllib.parse.urlparse(final_url).hostname
    image = meta(text, "og:image") or meta(text, "twitter:image")
    return {
        "ok": True,
        "title": title[:200],
        "site": (site or "")[:100],
        "description": description[:400],
        "text": article_text(text),
        "image": image,
        "error": "",
    }


def read_tweet(url):
    endpoint = "https://publish.twitter.com/oembed?" + urllib.parse.urlencode({"url": url, "omit_script": "true"})
    _, raw, _ = fetch_bytes(endpoint)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    text = strip_tags(data.get("html") or "")
    return {
        "ok": True,
        "title": f"Tweet by {data.get('author_name', '')}".strip(),
        "site": "x.com",
        "description": "",
        "text": text[:TEXT_LIMIT],
        "image": "",
        "error": "",
    }


def read_hn(url):
    parsed = urllib.parse.urlparse(url)
    item_id = urllib.parse.parse_qs(parsed.query).get("id", [""])[0]
    if not item_id.isdigit():
        return None
    _, raw, _ = fetch_bytes(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json")
    item = json.loads(raw.decode("utf-8", errors="replace"))
    title = item.get("title") or ""
    text = strip_tags(item.get("text") or "")
    target = item.get("url")
    result = {
        "ok": True,
        "title": title[:200],
        "site": "news.ycombinator.com",
        "description": f"Hacker News item by {item.get('by', '')}, {item.get('descendants', 0)} comments",
        "text": text[:TEXT_LIMIT],
        "image": "",
        "error": "",
    }
    if target:
        try:
            article = read_link(target, nested=True)
            if article.get("ok"):
                result["title"] = result["title"] or article.get("title", "")
                result["text"] = (result["text"] + " " + article.get("description", "") + " " + article.get("text", "")).strip()[:TEXT_LIMIT]
                result["image"] = article.get("image", "")
                result["description"] += f" | article: {article.get('site', '')}"
        except Exception:
            pass
    return result


def read_youtube(url):
    endpoint = "https://www.youtube.com/oembed?" + urllib.parse.urlencode({"url": url, "format": "json"})
    _, raw, _ = fetch_bytes(endpoint)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    return {
        "ok": True,
        "title": data.get("title", "")[:200],
        "site": "youtube.com",
        "description": f"by {data.get('author_name', '')}",
        "text": "YouTube video. No transcript available.",
        "image": data.get("thumbnail_url", ""),
        "error": "",
    }


def read_instagram(url):
    canonical = re.sub(r"/reels/", "/reel/", url)
    endpoint = "https://www.instagram.com/api/v1/oembed/?" + urllib.parse.urlencode({"url": canonical})
    _, raw, _ = fetch_bytes(endpoint)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    author = data.get("author_name", "")
    caption = (data.get("title") or "").strip()
    label = f"Reel by @{author}" if author else "Instagram reel"
    if caption:
        label += f": {caption}"
    return {
        "ok": True,
        "title": caption[:200] or f"Reel by @{author}",
        "site": "instagram.com",
        "description": f"by @{author}" if author else "",
        "text": label[:TEXT_LIMIT],
        "image": data.get("thumbnail_url", ""),
        "error": "",
    }


def read_link(url, nested=False):
    result = base_result(url)
    if not safe_url(url):
        result["error"] = "blocked or invalid url"
        return result
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    try:
        if host in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"):
            return {**result, **read_tweet(url)}
        if host in ("news.ycombinator.com",) and "item?id=" in url:
            hn = read_hn(url)
            if hn:
                return {**result, **hn}
        if host in ("youtube.com", "www.youtube.com", "youtu.be", "m.youtube.com"):
            return {**result, **read_youtube(url)}
        if host in ("instagram.com", "www.instagram.com", "instagr.am", "www.instagr.am") and re.search(r"/(reel|reels|p|tv)/", url):
            return {**result, **read_instagram(url)}
        content_type, raw, final_url = fetch_bytes(url)
        if content_type.startswith("image/"):
            return {
                **result,
                "ok": True,
                "title": urllib.parse.unquote(url.rsplit("/", 1)[-1])[:200],
                "site": host,
                "description": f"image ({content_type})",
                "text": "Image link. The model cannot see the pixels.",
            }
        if content_type == "application/pdf":
            return {
                **result,
                "ok": True,
                "title": urllib.parse.unquote(url.rsplit("/", 1)[-1])[:200],
                "site": host,
                "description": "PDF document",
                "text": "PDF link. Text extraction is not enabled.",
            }
        if "html" in content_type or "xml" in content_type or not content_type:
            return {**result, **read_html(url, raw, content_type, final_url)}
        return {
            **result,
            "ok": True,
            "title": urllib.parse.unquote(url.rsplit("/", 1)[-1])[:200],
            "site": host,
            "description": content_type,
            "text": raw.decode("utf-8", errors="replace")[:TEXT_LIMIT],
        }
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)[:200]
        return result


def read_many(urls, limit=3):
    urls = urls[:limit]
    if not urls:
        return []
    results = []
    with ThreadPoolExecutor(max_workers=len(urls)) as pool:
        futures = {pool.submit(read_link, url): url for url in urls}
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001
                results.append({**base_result(futures[future]), "error": str(exc)[:200]})
    order = {url: i for i, url in enumerate(urls)}
    results.sort(key=lambda item: order.get(item["url"], 99))
    return results


def format_links(links):
    if not links:
        return ""
    lines = ["Links in the conversation. Read them before replying."]
    for index, link in enumerate(links, 1):
        lines.append(f"[{index}] {link['url']}")
        if not link.get("ok"):
            lines.append(f"Could not read: {link.get('error') or 'unknown error'}")
            continue
        if link.get("title"):
            lines.append(f"Title: {link['title']}")
        if link.get("site"):
            lines.append(f"Site: {link['site']}")
        if link.get("description"):
            lines.append(f"Description: {link['description'][:300]}")
        if link.get("text"):
            lines.append(f"Text: {link['text'][:1200]}")
        if link.get("image"):
            lines.append(f"Image: {link['image']}")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    urls = sys.argv[1:] or ["https://news.ycombinator.com/item?id=1"]
    links = read_many(urls)
    print(format_links(links))
    print(json.dumps(links, indent=2)[:2000])
