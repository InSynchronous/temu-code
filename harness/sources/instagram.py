#!/usr/bin/env python3
"""Read-only Instagram DM poller through a dedicated Playwright profile."""

import logging
from datetime import datetime, timezone

from sources import BrowserSessionLost, is_closed_error, require_open_page
from store import get_state

log = logging.getLogger("harness.instagram")

JS = """
async (args) => {
  const csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";
  const dtsg = typeof window.fb_dtsg === "string" ? window.fb_dtsg : "";
  if (!csrf || !dtsg) return { login: false, error: "no session" };
  const jazoest = "2" + [...dtsg].reduce((a, c) => a + c.charCodeAt(0), 0);
  const headers = {
    "Content-Type": "application/x-www-form-urlencoded",
    "X-IG-App-ID": "936619743392459",
    "X-CSRFToken": csrf,
    "X-Requested-With": "XMLHttpRequest"
  };
  async function gql(doc, friendly, variables) {
    const body = new URLSearchParams({
      doc_id: doc,
      variables: JSON.stringify(variables),
      fb_api_req_friendly_name: friendly,
      fb_api_caller_class: "RelayModern",
      server_timestamps: "true",
      fb_dtsg: dtsg,
      jazoest
    });
    const r = await fetch("/api/graphql", { method: "POST", headers, body, credentials: "include" });
    const text = await r.text();
    try { return JSON.parse(text); } catch { return { error: text.slice(0, 200) }; }
  }
  const inbox = await gql("30045970898424867", "PolarisDirectInboxQuery", {
    device_id_for_iris_subscription: "faaf5405-be59-4c82-9e65-c12efdf0c201",
    __relay_internal__pv__IGDIsProfessionalAccountGKrelayprovider: false,
    __relay_internal__pv__IGDPinnedThreadsRenderEnabledGKrelayprovider: true,
    __relay_internal__pv__IGDMaxUnreadMessagesCountrelayprovider: 5,
    __relay_internal__pv__IGDThreadListActionsEnabledGKrelayprovider: true
  });
  if (!inbox || !inbox.data) return { login: false, error: (inbox && inbox.error) || "inbox failed" };

  const seen = new Set();
  const threads = [];
  function walk(x) {
    if (!x || typeof x !== "object" || seen.has(x)) return;
    seen.add(x);
    if (Array.isArray(x)) { for (const y of x) walk(y); return; }
    if (x.thread_id && (x.thread_fbid || x.users)) {
      threads.push({
        id: x.thread_id,
        fbid: x.thread_fbid || x.id,
        title: x.thread_title || "",
        viewer_id: x.viewer_id || "",
        users: (x.users || []).map(u => ({ username: u.username, full_name: u.full_name })),
        last: Number(x.last_activity_timestamp_ms || 0)
      });
    }
    for (const k of Object.keys(x)) walk(x[k]);
  }
  walk(inbox.data);
  threads.sort((a, b) => b.last - a.last);
  const wanted = threads.filter(t => t.fbid).slice(0, args.max);
  const out = [];
  for (const t of wanted) {
    const detail = await gql("29293392310330710", "IGDThreadDetailQuery", {
      min_uq_seq_id: null,
      thread_fbid: t.fbid,
      __relay_internal__pv__IGDEnableOffMsysChatThemesQErelayprovider: false,
      __relay_internal__pv__IGDInitialMessagePageCountrelayprovider: 20,
      __relay_internal__pv__IGDStoryReplyGroupingEnabledrelayprovider: false,
      __relay_internal__pv__IGDHideSeenWhenReadReceiptsOffGKrelayprovider: false,
      __relay_internal__pv__IGDSafetyNoticesWebEnabledrelayprovider: false
    });
    const th = detail && detail.data && detail.data.get_slide_thread_nullable && detail.data.get_slide_thread_nullable.as_ig_direct_thread;
    if (!th) { await new Promise(r => setTimeout(r, 900 + Math.random() * 1100)); continue; }
    const viewer = th.viewer_id || t.viewer_id;
    const edges = (th.slide_messages && th.slide_messages.edges) || [];
    const messages = [];
    for (const edge of edges) {
      const node = edge.node || {};
      let text = node.text_body || "";
      if (!text && node.content_type === "MESSAGE_INLINE_SHARE") {
        const xma = (node.content && node.content.xma) || {};
        const creator = xma.header_title_text || "unknown";
        const body = xma.xma_text_body || "";
        text = `[reel by @${creator}]${body ? " " + body : ""}`;
      }
      if (!text && node.content_type) text = `[${node.content_type.toLowerCase()}]`;
      const senderId = node.sender_fbid || "";
      messages.push({
        id: node.id,
        ts: node.timestamp_ms ? new Date(Number(node.timestamp_ms)).toISOString() : "",
        text,
        sender_id: senderId,
        sender: senderId === viewer ? "me" : (t.title || "them")
      });
    }
    out.push({
      id: t.id,
      fbid: t.fbid,
      name: t.title || t.users.map(u => u.full_name || u.username).filter(Boolean).join(", "),
      viewer_id: viewer,
      last: t.last,
      messages
    });
    await new Promise(r => setTimeout(r, 900 + Math.random() * 1100));
  }
  return { login: true, threads: out };
}
"""


def parse_ms(ms):
    try:
        return float(ms) / 1000
    except (TypeError, ValueError):
        return 0.0


def parse_iso(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


class InstagramSource:
    name = "instagram"

    def __init__(self, context, lookback_minutes=30):
        self.context = context
        self.page = context.pages[0] if context.pages else context.new_page()
        self.page.set_default_timeout(45000)
        self.lookback = lookback_minutes * 60

    def start(self):
        require_open_page(self)
        if "instagram.com" not in self.page.url:
            log.info("navigate %s", self.page.url)
            self.page.goto("https://www.instagram.com/direct/inbox/", wait_until="domcontentloaded")
            self.page.wait_for_timeout(3000)
        ok = self.logged_in()
        log.info("session instagram=%s url=%s", "yes" if ok else "no", self.page.url[:120])
        return ok

    def logged_in(self):
        require_open_page(self)
        try:
            return bool(self.page.evaluate("() => Boolean(window.fb_dtsg) && !location.pathname.includes('/accounts/login')"))
        except BrowserSessionLost:
            raise
        except Exception as exc:  # noqa: BLE001
            if is_closed_error(exc):
                raise BrowserSessionLost(str(exc)) from exc
            return False

    def poll(self):
        if not self.start():
            log.warning("poll skipped: no session")
            return {"login": False, "messages": []}
        require_open_page(self)
        try:
            data = self.page.evaluate(JS, {"max": 6})
        except Exception as exc:  # noqa: BLE001
            if is_closed_error(exc):
                raise BrowserSessionLost(str(exc)) from exc
            raise
        if not data.get("login"):
            return {"login": False, "messages": []}

        now = datetime.now(timezone.utc).timestamp()
        messages = []
        cursors = {}
        for thread in data.get("threads", []):
            key = f"instagram:{thread.get('fbid') or thread.get('id')}"
            since = get_state(key)
            since_ts = parse_iso(since) if since else now - self.lookback * 60
            rows = sorted(thread.get("messages") or [], key=lambda m: parse_iso(m.get("ts")))
            recent = [{
                "who": "me" if m.get("sender_id") == thread.get("viewer_id") else m.get("sender"),
                "text": (m.get("text") or "")[:500],
            } for m in rows[-8:]]
            newest = since_ts
            for m in rows:
                ts = parse_iso(m.get("ts"))
                newest = max(newest, ts)
                if m.get("sender_id") == thread.get("viewer_id"):
                    continue
                if ts <= since_ts:
                    continue
                text = (m.get("text") or "").strip()
                if not text:
                    continue
                messages.append({
                    "id": f"instagram:{m.get('id')}",
                    "platform": "instagram",
                    "thread_id": key,
                    "thread_name": thread.get("name") or "DM",
                    "sender": m.get("sender") or "?",
                    "sender_id": m.get("sender_id") or "",
                    "text": text,
                    "ts": m.get("ts"),
                    "recent": recent,
                })
            if newest > since_ts:
                cursors[key] = datetime.fromtimestamp(newest, tz=timezone.utc).isoformat()
        log.info("poll threads=%s messages=%s", len(data.get("threads", [])), len(messages))
        return {"login": True, "messages": messages, "cursors": cursors}
