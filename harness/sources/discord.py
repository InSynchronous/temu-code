#!/usr/bin/env python3
"""Read-only Discord DM poller through a dedicated Playwright profile."""

import hashlib
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from datetime import datetime, timezone
from pathlib import Path

from notify import send as notify_send
from sources import BrowserSessionLost, is_closed_error, require_open_page
from store import ai_ids, complete_goal, get_state, hot_thread, paused_source, save_thread_messages, set_hot, set_thread_paused, standing_goal, thread_paused

log = logging.getLogger("harness.discord")
MEDIA = Path(__file__).resolve().parent.parent / "media"
CALL_GOAL_RE = re.compile(r"\b(call|phone|facetime|ring|dial|pick up)\b", re.I)
DISCORD_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/142.0.0.0 Safari/537.36"
)
TYPING_TIMEOUT = 2.0


RASTER_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}
RASTER_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def raster_ext(data):
    """Identify a safe raster image by magic bytes, never SVG or HTML."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def cache_image(item):
    url = item.get("url") or ""
    ctype = (item.get("type") or "").split(";", 1)[0].strip().lower()
    if ctype not in RASTER_IMAGE_TYPES or not url:
        return ""
    raw_id = str(item.get("id") or hashlib.sha1(url.encode()).hexdigest()[:16])
    ident = re.sub(r"[^A-Za-z0-9_-]", "_", raw_id)[:80] or hashlib.sha1(url.encode()).hexdigest()[:16]
    for ext in RASTER_EXTENSIONS:
        path = MEDIA / f"{ident}{ext}"
        if path.exists() and path.stat().st_size > 0:
            return f"/media/{path.name}"
    MEDIA.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as response:
            data = response.read(8_000_000)
        if not data:
            return ""
        ext = raster_ext(data)
        if not ext:
            log.warning("media cache skipped non-raster image type=%s", ctype)
            return ""
        name = f"{ident}{ext}"
        path = MEDIA / name
        path.write_bytes(data)
        return f"/media/{name}"
    except Exception as exc:  # noqa: BLE001
        log.warning("media cache failed: %s", str(exc)[:120])
        return ""

JS = """
async (args) => {
  const token = args.token || "";
  if (!token) return { login: false, error: "no token" };
  const headers = { Authorization: token };
  const fetchT = async (url, opts = {}, ms = 12000) => {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), ms);
    try {
      return await fetch(url, { ...opts, signal: ctl.signal });
    } finally {
      clearTimeout(timer);
    }
  };
  const mapMsg = (m) => ({
    id: m.id,
    ts: m.timestamp,
    text: m.content || "",
    sender_id: (m.author || {}).id || "",
    sender: (m.author || {}).global_name || (m.author || {}).username || "?",
    type: m.type || 0,
    call: m.call ? {
      participants: (m.call.participants || []).length,
      ended: m.call.ended_timestamp || null
    } : null,
    reply_to_id: (m.message_reference || {}).message_id || "",
    reply_to_author_id: ((m.referenced_message || {}).author || {}).id || "",
    reply_to_author: ((m.referenced_message || {}).author || {}).global_name
      || ((m.referenced_message || {}).author || {}).username || "",
    reply_to_text: ((m.referenced_message || {}).content || "").slice(0, 300),
    attachments: (m.attachments || []).map(a => ({
      id: a.id || "",
      url: a.url || "",
      proxy: a.proxy_url || "",
      type: a.content_type || "",
      name: a.filename || "",
      width: a.width || 0,
      height: a.height || 0,
      size: a.size || 0
    })),
    embeds: (m.embeds || []).map(e => ({
      type: e.type || "",
      title: e.title || "",
      description: e.description || "",
      url: e.url || "",
      image: ((e.image || {}).url) || "",
      thumbnail: ((e.thumbnail || {}).url) || "",
      video: ((e.video || {}).url) || ""
    }))
  });
  try {
    const ids = Array.isArray(args.channels) ? args.channels : [];
    if (args.me && ids.length) {
      const out = [];
      for (const id of ids) {
        const messages = await fetchT(`/api/v9/channels/${id}/messages?limit=${args.limit}`, { headers }).then(r => r.json());
        if (!Array.isArray(messages)) {
          const error = JSON.stringify(messages).slice(0, 200);
          if (/401|unauthor/i.test(error)) return { login: false, error };
          out.push({
            id,
            type: 1,
            name: (args.names || {})[id] || "",
            messages: [],
            error
          });
          continue;
        }
        out.push({
          id,
          type: 1,
          name: (args.names || {})[id] || "",
          messages: messages.map(mapMsg)
        });
      }
      return { login: true, me: { id: args.me }, channels: out };
    }
    const me = await fetchT("/api/v9/users/@me", { headers }).then(r => r.json());
    if (!me || !me.id) return { login: false, error: "bad token" };
    let channels = await fetchT("/api/v9/users/@me/channels", { headers }).then(r => r.json());
    if (!Array.isArray(channels)) return { login: false, error: "channels failed" };
    channels = channels.filter(c => c.type === 1 || c.type === 3);
    channels.sort((a, b) => String(b.last_message_id || "").localeCompare(String(a.last_message_id || "")));
    const slice = channels.slice(0, args.max);
    const out = [];
    for (const c of slice) {
      const rawMessages = await fetchT(`/api/v9/channels/${c.id}/messages?limit=${args.limit}`, { headers }).then(r => r.json()).catch(e => ({ message: String(e) }));
      const messages = Array.isArray(rawMessages) ? rawMessages : [];
      const channelError = Array.isArray(rawMessages) ? "" : JSON.stringify(rawMessages).slice(0, 200);
      if (channelError && /401|unauthor/i.test(channelError)) return { login: false, error: channelError };
      const recipients = (c.recipients || [])
        .filter(u => u.id !== me.id)
        .map(u => u.global_name || u.username)
        .filter(Boolean);
      const recipientIds = (c.recipients || [])
        .filter(u => u.id && u.id !== me.id)
        .map(u => String(u.id));
      out.push({
        id: c.id,
        type: c.type,
        name: c.name || recipients.join(", "),
        recipients,
        recipient_ids: recipientIds,
        messages: messages.map(mapMsg),
        ...(channelError ? { error: channelError } : {})
      });
      await new Promise(r => setTimeout(r, 700 + Math.random() * 1100));
    }
    return { login: true, me: { id: me.id, username: me.username }, channels: out };
  } catch (e) {
    return { login: false, error: String(e) };
  }
}
"""


def parse_ts(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return 0.0


def should_complete_on_call(goal, rows, since_ts):
    """Only a new call can complete a goal that asks for a call."""
    if not goal or goal.get("status") != "active" or not goal.get("enabled"):
        return False
    if not CALL_GOAL_RE.search(goal.get("goal") or ""):
        return False
    created = parse_ts(goal.get("created_at")) or 0.0
    for item in rows:
        if not (item.get("type") == 3 or item.get("call")):
            continue
        when = parse_ts(item.get("ts"))
        if when > since_ts and when > created:
            return True
    return False


SEND_JS = """
async (args) => {
  const token = args.token || "";
  if (!token) return { ok: false, error: "no token" };
  try {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 15000);
    const r = await fetch(`/api/v9/channels/${args.channel}/messages`, {
      method: "POST",
      headers: { Authorization: token, "Content-Type": "application/json" },
      signal: ctl.signal,
      body: JSON.stringify({
        content: args.text.slice(0, 2000),
        tts: false,
        nonce: String(Date.now()) + Math.floor(Math.random() * 1000),
        ...(args.reply_to ? {
          message_reference: {
            message_id: args.reply_to,
            channel_id: args.channel,
            fail_if_not_exists: false
          }
        } : {})
      })
    }).finally(() => clearTimeout(timer));
    const body = await r.json().catch(() => null);
    return { ok: r.ok, status: r.status, id: body && body.id, error: body && body.message };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
}
"""


PRESENCE_JS = r"""
(args) => {
  const token = args.token || "";
  if (!token) return { ready: false, status: "error", error: "no token", updated_at: null, presences: [] };
  const key = "__dispatchPresence";
  let ctl = window[key];
  if (!ctl) {
    ctl = (() => {
      const state = {
        token: "", ws: null, seq: null, sessionId: null, resumeUrl: null,
        heartbeatTimer: null, reconnectTimer: null, reconnectDelay: 3000,
        ready: false, error: "", updatedAt: 0,
        failedToken: "", failedAt: 0,
        presences: new Map(), users: new Map(), relationships: new Map(),
      };
      const nowIso = () => (state.updatedAt ? new Date(state.updatedAt).toISOString() : null);
      const rememberUser = (u) => {
        if (!u) return;
        const id = String(u.id || u.user_id || "");
        if (!id) return;
        const prev = state.users.get(id) || {};
        state.users.set(id, Object.assign({}, prev, u, { id }));
      };
      const applyPresence = (p) => {
        if (!p) return;
        const user = p.user || {};
        const id = String(user.id || p.user_id || "");
        if (!id) return;
        if (p.user) rememberUser(user);
        const prev = state.presences.get(id) || {};
        const rawStatus = String(p.status || prev.status || "offline").toLowerCase();
        const status = ["online", "idle", "dnd", "offline"].includes(rawStatus) ? rawStatus : "offline";
        const activities = status === "offline"
          ? []
          : (Array.isArray(p.activities)
              ? p.activities.map((a) => a && (a.name || a.type || "")).filter(Boolean).slice(0, 4)
              : (prev.activities || []));
        state.presences.set(id, {
          id,
          status,
          activities,
          client_status: p.client_status || (status === "offline" ? {} : (prev.client_status || {})),
          updated_at: Date.now(),
        });
        state.updatedAt = Date.now();
      };
      const snapshot = () => {
        const out = new Map();
        const userInfo = (id) => state.users.get(id) || state.relationships.get(id) || {};
        for (const [id, p] of state.presences.entries()) {
          const u = userInfo(id);
          const rel = state.relationships.get(id) || {};
          out.set(id, {
            id,
            username: u.username || "",
            global_name: u.global_name || u.display_name || "",
            name: u.global_name || u.display_name || u.username || rel.nickname || id,
            nickname: rel.nickname || "",
            status: p.status || "offline",
            activities: p.activities || [],
            client_status: p.client_status || {},
            updated_at: new Date(p.updated_at || Date.now()).toISOString(),
          });
        }
        for (const [id, rel] of state.relationships.entries()) {
          if (out.has(id)) continue;
          const type = Number(rel && rel.type);
          if (type !== 1 && type !== 5) continue;
          const u = state.users.get(id) || (rel && rel.user) || {};
          out.set(id, {
            id,
            username: u.username || "",
            global_name: u.global_name || u.display_name || "",
            name: u.global_name || u.display_name || u.username || rel.nickname || id,
            nickname: rel.nickname || "",
            status: "offline",
            activities: [],
            client_status: {},
            updated_at: nowIso(),
          });
        }
        const rank = { online: 0, idle: 1, dnd: 2, offline: 3 };
        const presences = [...out.values()].sort((a, b) => {
          const d = (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
          return d || String(a.name).localeCompare(String(b.name));
        });
        return {
          ready: Boolean(state.ready),
          status: state.error ? "error" : state.ready ? "ok" : "connecting",
          error: state.error || "",
          updated_at: nowIso(),
          presences,
        };
      };
      const send = (payload) => {
        if (state.ws && state.ws.readyState === 1) {
          try { state.ws.send(JSON.stringify(payload)); } catch (e) {}
        }
      };
      const heartbeat = () => send({ op: 1, d: state.seq });
      const startHeartbeat = (ms) => {
        if (state.heartbeatTimer) clearInterval(state.heartbeatTimer);
        const interval = Math.max(10000, Number(ms) || 41250);
        state.heartbeatTimer = setInterval(heartbeat, interval);
        setTimeout(heartbeat, 1000 + Math.random() * 2000);
      };
      const stopHeartbeat = () => {
        if (state.heartbeatTimer) clearInterval(state.heartbeatTimer);
        state.heartbeatTimer = null;
      };
      const scheduleReconnect = (delay) => {
        if (state.reconnectTimer) return;
        const wait = Math.max(1000, Number(delay) || state.reconnectDelay);
        state.reconnectDelay = Math.min(60000, Math.max(3000, state.reconnectDelay * 2));
        state.reconnectTimer = setTimeout(() => {
          state.reconnectTimer = null;
          state.ws = null;
          connect();
        }, wait);
      };
      const identify = () => {
        send({
          op: 2,
          d: {
            token: state.token,
            intents: 0,
            properties: { os: "Mac OS X", browser: "Chrome", device: "desktop" },
            compress: false,
            presence: { activities: [], status: "unknown", since: 0, afk: false },
            client_state: { guild_versions: {}, api_code_version: 0 },
          },
        });
      };
      const handleReady = (data) => {
        state.ready = true;
        state.error = "";
        state.reconnectDelay = 3000;
        state.updatedAt = Date.now();
        state.sessionId = data.session_id || "";
        const resume = String(data.resume_gateway_url || "").replace(/^wss:\/\//, "");
        state.resumeUrl = resume ? `wss://${resume}/?v=10&encoding=json` : null;
        for (const u of (Array.isArray(data.users) ? data.users : [])) rememberUser(u);
        for (const rel of (Array.isArray(data.relationships) ? data.relationships : [])) {
          if (!rel) continue;
          const u = rel.user || {};
          const id = String(rel.id || rel.user_id || u.id || "");
          if (!id) continue;
          rememberUser(Object.assign({ id }, u));
          state.relationships.set(id, rel);
        }
        const readyPresences = [];
        if (Array.isArray(data.presences)) readyPresences.push(...data.presences);
        if (data.merged_presences && Array.isArray(data.merged_presences.friends)) {
          readyPresences.push(...data.merged_presences.friends);
        }
        for (const p of readyPresences) applyPresence(p);
      };
      const handleTemuBot = (type, data) => {
        if (type === "READY") {
          handleReady(data || {});
        } else if (type === "PRESENCE_UPDATE") {
          if (data && (data.user || data.user_id)) {
            if (data.user) rememberUser(data.user);
            applyPresence(data);
          }
        } else if (type === "RELATIONSHIP_ADD" || type === "RELATIONSHIP_UPDATE") {
          if (data) {
            const u = data.user || {};
            const id = String(data.id || data.user_id || u.id || "");
            if (id) {
              rememberUser(Object.assign({ id }, u));
              state.relationships.set(id, data);
            }
          }
        } else if (type === "RELATIONSHIP_REMOVE") {
          const id = String((data && (data.id || data.user_id)) || "");
          if (id) state.relationships.delete(id);
        }
      };
      const connect = () => {
        if (!state.token) return;
        if (state.ws && (state.ws.readyState === 0 || state.ws.readyState === 1)) return;
        let url = "wss://gateway.discord.gg/?v=10&encoding=json";
        if (state.sessionId && state.seq != null && state.resumeUrl) url = state.resumeUrl;
        let ws;
        try { ws = new WebSocket(url); } catch (e) { state.error = String(e); scheduleReconnect(5000); return; }
        state.ws = ws;
        ws.onopen = () => { state.error = ""; state.reconnectDelay = 3000; };
        ws.onmessage = (event) => {
          let payload;
          try { payload = JSON.parse(event.data); } catch (e) { return; }
          if (payload.s != null) state.seq = payload.s;
          if (payload.op === 10) {
            startHeartbeat(payload.d && payload.d.heartbeat_interval);
            if (state.sessionId && state.seq != null) {
              send({ op: 6, d: { token: state.token, session_id: state.sessionId, seq: state.seq } });
            } else {
              identify();
            }
          } else if (payload.op === 1) {
            heartbeat();
          } else if (payload.op === 7) {
            state.ready = false;
            try { ws.close(4000, "reconnect"); } catch (e) {}
          } else if (payload.op === 9) {
            if (!payload.d) { state.sessionId = null; state.seq = null; state.resumeUrl = null; }
            state.ready = false;
            try { ws.close(4000, "invalid session"); } catch (e) {}
          } else if (payload.op === 0) {
            handleTemuBot(payload.t, payload.d);
          }
        };
        ws.onerror = () => { state.error = "gateway socket error"; };
        ws.onclose = (ev) => {
          stopHeartbeat();
          if (state.ws === ws) state.ws = null;
          state.ready = false;
          const code = ev && ev.code ? ev.code : 0;
          if (code === 4004) {
            state.error = "gateway auth failed";
            state.failedToken = state.token;
            state.failedAt = Date.now();
            state.token = "";
            return;
          }
          if (code === 4014) state.error = "gateway intent error";
          else if (!state.error || state.error === "gateway socket error") {
            state.error = code ? `gateway closed ${code}` : "gateway closed";
          }
          scheduleReconnect(0);
        };
      };
      return {
        ensure(token) {
          if (token) {
            const blocked = state.failedToken === token && Date.now() - state.failedAt < 300000;
            if (!blocked) {
              if (state.failedToken === token) state.failedToken = "";
              state.token = token;
            }
          }
          if (state.token && !state.ws && !state.reconnectTimer) connect();
          return snapshot();
        },
        snapshot,
      };
    })();
    window[key] = ctl;
  }
  return ctl.ensure(token);
}
"""


class DiscordSource:
    name = "discord"

    def __init__(self, context, lookback_minutes=30):
        self.context = context
        self.page = context.pages[0] if context.pages else context.new_page()
        self.page.set_default_timeout(45000)
        self.lookback = lookback_minutes * 60
        self._token = None
        self._me = None
        self._channels = {}
        self._typing_error = ""

    def auth(self):
        """Return a user token for the logged-in session.

        This Chromium build hides window.localStorage on discord.com, so the
        token cannot be read from storage. The app still sends it on its own
        API calls, so capture the Authorization header with CDP.
        """
        if self._token:
            return self._token
        require_open_page(self)
        try:
            raw = self.page.evaluate(
                "() => { try { return localStorage.getItem('token'); } catch (e) { return null; } }"
            )
        except Exception:
            raw = None
        if raw:
            self._token = str(raw).strip('"')
            log.info("token from storage len=%s", len(self._token))
            return self._token

        found = {}

        def on_request(event):
            if found:
                return
            request = event.get("request") or {}
            if "discord.com/api/v9" not in request.get("url", ""):
                return
            for key, value in (request.get("headers") or {}).items():
                if key.lower() == "authorization" and value and not value.startswith(("Bot ", "MFA ")):
                    found["token"] = value

        cdp = self.context.new_cdp_session(self.page)
        try:
            cdp.send("Network.enable")
            cdp.on("Network.requestWillBeSent", on_request)
            for attempt in range(2):
                if "discord.com" in self.page.url:
                    self.page.reload(wait_until="domcontentloaded")
                else:
                    self.page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded")
                for _ in range(24):
                    self.page.wait_for_timeout(500)
                    if found:
                        break
                if found:
                    break
                log.warning("token capture attempt %s found nothing", attempt + 1)
        finally:
            try:
                cdp.send("Network.disable")
            except Exception:
                pass
            try:
                cdp.detach()
            except Exception:
                pass
        self._token = found.get("token")
        if self._token:
            log.info("token captured from traffic len=%s", len(self._token))
            try:
                self.page.wait_for_load_state("domcontentloaded")
                self.page.wait_for_timeout(3000)
            except Exception:
                pass
        else:
            log.warning("no token captured from traffic")
        return self._token

    def start(self):
        require_open_page(self)
        if "discord.com" not in self.page.url:
            log.info("navigate %s", self.page.url[:80])
            self.page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded")
            try:
                self.page.wait_for_load_state("load")
            except Exception:
                pass
            self.page.wait_for_timeout(2500)
        ok = self.logged_in()
        log.info("session discord=%s url=%s", "yes" if ok else "no", self.page.url[:120])
        return ok

    def logged_in(self):
        require_open_page(self)
        try:
            return bool(self.auth())
        except BrowserSessionLost:
            raise
        except Exception as exc:  # noqa: BLE001
            if is_closed_error(exc):
                raise BrowserSessionLost(str(exc)) from exc
            return False

    def _warn_typing(self, channel, status, error):
        message = f"status={status} error={str(error)[:160]}"
        if message == self._typing_error:
            return
        self._typing_error = message
        log.warning("typing ping failed channel=%s %s", channel, message)

    def typing(self, thread_id):
        """Ping Discord's typing endpoint without touching the Playwright page.

        Called from a worker thread while the model generates, so it uses the
        captured token over plain HTTPS. Playwright sync calls are thread-bound
        and fail from another thread.
        """
        token = self._token
        if not token:
            return {"ok": False, "error": "no token"}
        channel = str(thread_id or "").split(":", 1)[-1].strip()
        if not channel:
            return {"ok": False, "error": "no channel"}
        req = urllib.request.Request(
            f"https://discord.com/api/v9/channels/{quote(channel, safe='')}/typing",
            data=b"",
            method="POST",
            headers={
                "Authorization": token,
                "User-Agent": DISCORD_UA,
                "Accept": "*/*",
                "Origin": "https://discord.com",
                "Referer": "https://discord.com/channels/@me",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=TYPING_TIMEOUT) as response:
                status = int(getattr(response, "status", 0) or 0)
        except urllib.error.HTTPError as exc:
            status = int(getattr(exc, "code", 0) or 0)
            if status == 401:
                self._token = None
            reason = str(getattr(exc, "reason", "") or exc)
            try:
                exc.close()
            except Exception:  # noqa: BLE001
                pass
            self._warn_typing(channel, status, reason)
            return {"ok": False, "status": status, "error": reason}
        except Exception as exc:  # noqa: BLE001
            self._warn_typing(channel, 0, f"{type(exc).__name__}: {exc}")
            return {"ok": False, "error": str(exc)}
        if self._typing_error:
            log.info("typing ping recovered channel=%s", channel)
            self._typing_error = ""
        return {"ok": True, "status": status}

    def send(self, thread_id, text, reply_to=None):
        if not self.start():
            return {"ok": False, "error": "login"}
        token = self.auth()
        if not token:
            return {"ok": False, "error": "no token"}
        channel = thread_id.split(":", 1)[-1]
        args = {"channel": channel, "text": text, "token": token, "reply_to": reply_to or ""}
        try:
            result = self.page.evaluate(SEND_JS, args)
        except Exception as exc:  # noqa: BLE001
            if is_closed_error(exc):
                raise BrowserSessionLost(str(exc)) from exc
            raise
        if not result.get("ok") and result.get("status") == 401:
            self._token = None
            token = self.auth()
            if token:
                args["token"] = token
                try:
                    result = self.page.evaluate(SEND_JS, args)
                except Exception as exc:  # noqa: BLE001
                    if is_closed_error(exc):
                        raise BrowserSessionLost(str(exc)) from exc
                    raise
        log.info("send channel=%s ok=%s status=%s id=%s", channel, result.get("ok"),
                 result.get("status"), result.get("id"))
        return result

    def presence(self, timeout=None):
        """Read friend/DM presence from the user Gateway session in the page."""
        require_open_page(self)
        if not self._token or "discord.com" not in self.page.url:
            if not self.start():
                return {"ok": False, "status": "error", "error": "login", "presences": []}
        token = self.auth()
        if not token:
            return {"ok": False, "status": "error", "error": "no token", "presences": []}
        if timeout is None:
            try:
                timeout = float(os.environ.get("HARNESS_PRESENCE_TIMEOUT", "15"))
            except ValueError:
                timeout = 15.0
        deadline = time.time() + max(1.0, timeout)
        snapshot = {}
        while time.time() < deadline:
            require_open_page(self)
            try:
                snapshot = self.page.evaluate(PRESENCE_JS, {"token": token}) or {}
            except Exception as exc:  # noqa: BLE001
                if is_closed_error(exc):
                    raise BrowserSessionLost(str(exc)) from exc
                log.warning("presence evaluate failed: %s", str(exc)[:160])
                time.sleep(0.5)
                continue
            if snapshot.get("ready") or snapshot.get("error"):
                break
            time.sleep(0.5)
        ready = bool(snapshot.get("ready"))
        presences = snapshot.get("presences")
        if not isinstance(presences, list):
            presences = []
        now_iso = datetime.now(timezone.utc).isoformat()
        return {
            "ok": ready,
            "status": "ok" if ready else "error",
            "error": "" if ready else (snapshot.get("error") or "presence timeout"),
            "updated_at": snapshot.get("updated_at") or now_iso,
            "presences": presences,
            "source": "discord",
        }

    def poll(self):
        if not self.start():
            log.warning("poll skipped: no session")
            return {"login": False, "messages": []}
        token = self.auth()
        if not token:
            return {"login": False, "messages": []}
        data = {}
        args = {"limit": 25, "max": 10, "token": token}
        hot = hot_thread()
        if hot and hot.startswith("discord:") and self._me:
            cid = hot.split(":", 1)[1]
            if cid in self._channels:
                args["channels"] = [cid]
                args["me"] = self._me
                args["names"] = {cid: self._channels[cid]}
                args["limit"] = 40
        for attempt in range(3):
            require_open_page(self)
            try:
                data = self.page.evaluate(JS, args)
            except Exception as exc:  # noqa: BLE001
                if is_closed_error(exc):
                    raise BrowserSessionLost(str(exc)) from exc
                log.warning("poll evaluate failed (%s): %s", attempt + 1, str(exc)[:120])
                data = {"login": False, "error": str(exc)}
            if data.get("login"):
                break
            if "401" in str(data.get("error", "")):
                self._token = None
                token = self.auth()
                if not token:
                    break
            time.sleep(3)
        if not data.get("login"):
            log.warning("poll unauthorized: %s", data.get("error"))
            return {"login": False, "messages": []}

        me = data.get("me", {}).get("id")
        if me:
            self._me = me
        now = datetime.now(timezone.utc).timestamp()
        messages = []
        cursors = {}
        channel_recipients = {}
        for channel in data.get("channels", []):
            chan = channel.get("id")
            if not chan:
                continue
            if channel.get("error"):
                log.warning("channel %s poll error: %s", chan, str(channel.get("error"))[:140])
            key = f"discord:{chan}"
            recipient_ids = channel.get("recipient_ids") or []
            if isinstance(recipient_ids, list) and recipient_ids:
                channel_recipients[key] = [str(uid) for uid in recipient_ids if uid]
            if channel.get("name"):
                self._channels[chan] = channel.get("name")
            since = get_state(key)
            since_ts = parse_ts(since) if since else now - self.lookback
            rows = sorted(channel.get("messages") or [], key=lambda m: parse_ts(m.get("ts")))
            log.debug("channel %s since=%r cutoff=%s rows=%s newest=%s", key, since, since_ts,
                      len(rows), max((parse_ts(m.get("ts")) for m in rows), default=0))
            ai_seen = ai_ids(key)
            def media_for(m):
                attachments = []
                for item in m.get("attachments") or []:
                    copy = dict(item)
                    local = cache_image(copy)
                    if local:
                        copy["local"] = local
                    attachments.append(copy)
                media = {
                    "attachments": attachments,
                    "embeds": m.get("embeds") or [],
                }
                return media if (media["attachments"] or media["embeds"]) else {}
            def display_text(m):
                text = m.get("text") or ""
                if not text.strip() and (m.get("type") == 3 or m.get("call")):
                    return "[call]"
                return text

            save_thread_messages([{
                "id": m.get("id"),
                "thread_id": key,
                "thread_name": channel.get("name") or "DM",
                "author_id": m.get("sender_id"),
                "author": m.get("sender"),
                "text": display_text(m),
                "ts": m.get("ts"),
                "is_me": m.get("sender_id") == me,
                "is_ai": m.get("id") in ai_seen,
                "media": media_for(m),
            } for m in rows])
            if any(
                m.get("sender_id") == me
                and m.get("id") not in ai_seen
                and parse_ts(m.get("ts")) > since_ts
                for m in rows
            ):
                if not thread_paused(key) or paused_source(key) != "human":
                    set_thread_paused(key, True, "human")
                    log.info("human message: paused AI in %s", key)
            goal = standing_goal(key)
            if should_complete_on_call(goal, rows, since_ts):
                if complete_goal(key, "call"):
                    row = standing_goal(key)
                    label = channel.get("name") or "DM"
                    notify_send("Goal complete", label, (row or {}).get("goal") or "call detected")
                    log.info("goal complete: %s (call)", key)
            recent = [{
                "who": "me" if m.get("sender_id") == me else m.get("sender"),
                "text": (m.get("text") or "")[:500],
                "ts": m.get("ts"),
                "ai": m.get("id") in ai_seen,
                "media": bool(media_for(m)),
            } for m in rows[-8:]]
            newest = since_ts
            for m in rows:
                ts = parse_ts(m.get("ts"))
                newest = max(newest, ts)
                if m.get("sender_id") == me:
                    continue
                if m.get("type") == 3 or m.get("call"):
                    continue
                if ts <= since_ts:
                    continue
                text = (m.get("text") or "").strip()
                if not text:
                    continue
                set_hot(key)
                messages.append({
                    "is_group": channel.get("type") == 3,
                    "id": f"discord:{m.get('id')}",
                    "platform": "discord",
                    "thread_id": key,
                    "thread_name": channel.get("name") or "DM",
                    "sender": m.get("sender") or "?",
                    "sender_id": m.get("sender_id") or "",
                    "text": text,
                    "ts": m.get("ts"),
                    "recent": recent,
                    "reply_to_me": 1 if m.get("reply_to_author_id") == me else 0,
                    "reply_to_ai": 1 if m.get("reply_to_id") in ai_seen else 0,
                    "reply_to_author": m.get("reply_to_author") or "",
                    "reply_to_text": m.get("reply_to_text") or "",
                    "media": media_for(m),
                    "has_media": bool(media_for(m)),
                })
            if newest > since_ts:
                cursors[key] = datetime.fromtimestamp(newest, tz=timezone.utc).isoformat()
        log.info("poll channels=%s messages=%s", len(data.get("channels", [])), len(messages))
        return {
            "login": True,
            "messages": messages,
            "cursors": cursors,
            "channel_recipients": channel_recipients,
        }
