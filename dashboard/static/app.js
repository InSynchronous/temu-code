if ("scrollRestoration" in history) {
  history.scrollRestoration = "manual";
}

const state = {
  status: null,
  lanes: [],
  lanesKey: "",
  items: [],
  needs: [],
  lane: "",
  kind: "",
  q: "",
  firstId: null,
  nearTop: true,
  busy: false,
  openThread: null,
  threads: [],
  threadsKey: "",
  conversation: null,
  convKey: null,
  proactive: null,
  standingItems: [],
  feedKey: "",
  followOpen: false,
  deepLinkDone: false,
  reloadPending: false,
  feedLimit: 40,
  confirmSend: false,
  at: null,
  navToken: 0,
  threadFromApp: false,
  returnScroll: null,
  returnFocus: null,
  pendingFocus: null,
  goalDrafts: {},
  goalEdit: null,
  booted: false,
  view: "board",
  settingsLane: null,
  profileKey: null,
  scanQuestions: [],
  personas: [],
  personaActive: null,
  personaSources: [],
  personaLoaded: false,
  personaKey: null,
  clone: null,
  cloneStep: 1,
  advice: [],
  needsForce: null,
  needsAll: false,
  needsKey: "",
  loadError: "",
  loadFailedAt: 0,
};

const LANE_NAMES = {
  roger: "Roger",
  mynameisegg: "MyNameIsEgg",
  pivonka: "pivonka",
  tomatofu: "Tomatofu",
  imnotthatsmart: "Nimish",
  kaida: "Kaida",
};

function laneName(key) {
  const lane = (state.lanes || []).find((item) => item.key === key);
  return lane ? lane.name : LANE_NAMES[key] || key || "";
}

const SKIP_TEXT = {
  "user replied": "you answered first",
  superseded: "a newer message replaced it",
  stale: "too old",
  "thread gap": "answered too recently",
  "hourly cap": "hourly limit",
  "links disabled": "links are off",
  paused: "harness paused",
  "reply to you": "a reply to you",
  "human active": "you sent something here",
  "you're in the thread": "you were in the thread",
  "question for you": "a question for you",
  "thread stopped": "thread paused",
  "lane off": "lane off",
  "group thread": "group thread",
  closer: "it was a closer",
  "already replied": "already answered",
  "not discord": "not Discord",
  handled: "you marked it handled",
};

const $ = (selector) => document.querySelector(selector);

function esc(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}


function avatarFor(name) {
  const text = String(name || "?").trim();
  const clean = text.replace(/[^\p{L}\p{N}]/gu, "");
  const initials = (clean.slice(0, 2) || "?").toUpperCase();
  let hue = 7;
  for (const ch of text) hue = (hue * 31 + ch.codePointAt(0)) % 360;
  return { initials, hue };
}

function avatarMarkup(name, extra = "") {
  const parts = avatarFor(name);
  return `<span class="avatar${extra ? ` ${extra}` : ""}" style="--hue:${parts.hue}" aria-hidden="true">${esc(parts.initials)}</span>`;
}

async function api(path, options) {
  const response = await fetch(path, options);
  let body = null;
  try {
    body = await response.json();
  } catch (error) {
    body = null;
  }
  if (!response.ok) {
    const error = new Error((body && body.error) || `request failed (${response.status})`);
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return body;
}

function kindOf(item) {
  if (item.priority === "important") return "held";
  if (item.reply_status === "error") return "error";
  if (item.reply_status === "sent") return "replied";
  if (item.skip) return "skipped";
  if (!item.priority) return "pending";
  return "logged";
}

function ago(iso) {
  if (!iso) return "—";
  const then = new Date(iso).getTime();
  if (!Number.isFinite(then)) return "—";
  const seconds = Math.max(0, Math.round((Date.now() - then) / 1000));
  if (seconds < 10) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

function clock(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

function dayKey(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "unknown";
  return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}

function dayLabel(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Undated";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (dayKey(iso) === dayKey(today.toISOString())) return "Today";
  if (dayKey(iso) === dayKey(yesterday.toISOString())) return "Yesterday";
  return date.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
}

function rangeLabel(start, end) {
  const s = new Date(start);
  const e = new Date(end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return "";
  const time = (date) =>
    date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  const short = (date) => date.toLocaleDateString([], { month: "short", day: "numeric" });
  if (dayKey(start) === dayKey(end)) {
    const today = dayKey(new Date().toISOString());
    return `${dayKey(start) === today ? "" : short(s) + " "}${time(s)}–${time(e)}`;
  }
  return `${short(s)}–${short(e)}`;
}

function displayThread(item) {
  return laneName(item.lane) || item.thread || "DM";
}

function showError(message) {
  const box = $("#error");
  if (!message) {
    box.hidden = true;
    box.textContent = "";
    return;
  }
  box.textContent = message;
  box.hidden = false;
}

function prefersReducedMotion() {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch (error) {
    return false;
  }
}

function preferredScrollBehavior() {
  return prefersReducedMotion() ? "auto" : "smooth";
}

function clonedVoice() {
  const voice = state.status && state.status.persona;
  return voice && voice.kind !== "self" && voice.name ? voice : null;
}

function aiVoiceName() {
  const voice = clonedVoice();
  return voice ? voice.name : "Ahsan";
}

function renderStatus() {
  const status = state.status;
  const loadFailed = Boolean(state.loadFailedAt);
  if (!status && !loadFailed) return;

  const marker = $("#state");
  const label = $("#state-text");
  const titleBits = [];
  let key = "live";
  let text = "live";

  if (loadFailed) {
    key = "error";
    text = "error";
    titleBits.push(
      `load failed ${ago(new Date(state.loadFailedAt).toISOString())}: ${state.loadError || "request failed"}`
    );
  } else if (status) {
    const pollAge = status.last_poll ? (Date.now() - new Date(status.last_poll).getTime()) / 60000 : Infinity;
    if (status.missing) {
      key = "offline";
      text = "no database";
    } else if (!status.running) {
      key = "offline";
      text = "offline";
    } else if (status.paused) {
      key = "paused";
      text = "paused";
    } else if (pollAge > 10) {
      key = "stale";
      text = "stale";
    }
  }

  marker.dataset.state = key;
  label.textContent = text;

  if (!status) {
    const title = titleBits.join(" · ");
    marker.title = title;
    marker.setAttribute("aria-label", `status ${text}${title ? `: ${title}` : ""}`);
    return;
  }

  const pollText = status.last_poll ? `last poll ${ago(status.last_poll)}` : "last poll —";
  const modeText = status.missing ? "—" : status.send ? "send ready" : "dry run";
  $("#last-poll").textContent = pollText;
  $("#platforms").textContent = (status.platforms || []).join(", ") || "—";
  $("#mode").textContent = modeText;
  const enabled = (status.reply_lanes || []).map((key) => laneName(key)).filter(Boolean);
  $("#lane-note").textContent = enabled.length
    ? `Armed for ${enabled.join(", ")}${status.paused ? " · harness paused" : ""}.`
    : "All lanes disarmed.";

  const activeVoice = status.persona || null;
  const pill = $("#voice-pill");
  if (pill) pill.textContent = `voice: ${activeVoice ? activeVoice.name : "Ahsan"}`;
  if (pill) pill.dataset.kind = activeVoice ? activeVoice.kind : "self";
  const banner = $("#voice-banner");
  const cloned = Boolean(activeVoice && activeVoice.kind !== "self");
  banner.hidden = !cloned;
  if (cloned) {
    banner.innerHTML = `Replying as <strong>${esc(activeVoice.name)}</strong> <span>·</span> change voice`;
  }

  const pause = $("#pause");
  pause.disabled = !status.running;
  pause.textContent = status.paused ? "resume" : "pause";
  pause.setAttribute("aria-pressed", String(Boolean(status.paused)));

  const failedCount = Number(status.counts && status.counts.errors) || 0;
  const failedEl = $("#log-failed");
  if (failedEl) {
    failedEl.hidden = !failedCount;
    failedEl.textContent = failedCount ? `${failedCount} failed` : "";
    failedEl.dataset.state = failedCount ? "error" : "";
    failedEl.title = failedCount
      ? `${failedCount} failed send${failedCount === 1 ? "" : "s"}`
      : "";
  }

  titleBits.push(pollText, modeText);
  if (activeVoice) titleBits.push(`voice ${activeVoice.name}${cloned ? " (cloned)" : ""}`);
  if (status.last_error) {
    const errorBits = [`last error: ${status.last_error}`];
    if (status.last_error_at) errorBits.push(ago(status.last_error_at));
    if (Number(status.error_streak) > 0) errorBits.push(`${status.error_streak} in a row`);
    titleBits.push(errorBits.join(", "));
  }
  if (status.source_state) {
    titleBits.push(
      `source: ${typeof status.source_state === "string" ? status.source_state : "reported"}`
    );
  }
  if (Number(status.browser_restarts) > 0) {
    titleBits.push(`browser restarts: ${status.browser_restarts}`);
  }
  if (status.heartbeat) {
    const heartbeat = status.heartbeat;
    if (typeof heartbeat === "string") {
      const age = ago(heartbeat);
      titleBits.push(`heartbeat ${age === "—" ? heartbeat : age}`);
    } else if (typeof heartbeat === "object") {
      const heartbeatAt = heartbeat.last_seen || heartbeat.time || heartbeat.ts || heartbeat.at || null;
      if (heartbeatAt) {
        const age = ago(heartbeatAt);
        titleBits.push(`heartbeat ${age === "—" ? heartbeatAt : age}`);
      } else if (heartbeat.ok === false) {
        titleBits.push("heartbeat failing");
      }
    }
  }
  const title = titleBits.join(" · ");
  marker.title = title;
  marker.setAttribute("aria-label", `status ${text}: ${title}`);
  $("#last-poll").title = title;
}

function renderLanes() {
  const list = $("#lane-list");
  const total = state.lanes.reduce((sum, lane) => sum + lane.count, 0);
  const visible = state.lanes.filter(
    (lane) => (lane.key !== "group" && lane.key !== "other") || lane.count > 0
  );
  const rows = [{ key: "", name: "All lanes", count: total }, ...visible];
  const signature = `${state.lane}\n${rows.map((lane) => {
    const off = lane.key && lane.replies === false;
    const thread = lane.key ? currentLaneThread(lane.key) : null;
    const goals = thread
      ? (state.standingItems || []).filter((g) => g.thread_id === thread.thread_id)
      : [];
    const goal = goals.some((g) => g.status !== "done") ? "goal" : goals.length ? "done" : "";
    return `${lane.key}|${lane.name}|${lane.count}|${off ? 1 : 0}|${goal}`;
  }).join("\n")}`;
  if (signature === state.lanesKey) return;
  state.lanesKey = signature;

  list.innerHTML = rows
    .map((lane) => {
      const pressed = state.lane === lane.key;
      const off = lane.key && lane.replies === false;
      const thread = lane.key ? currentLaneThread(lane.key) : null;
      const goals = thread
        ? (state.standingItems || []).filter((g) => g.thread_id === thread.thread_id)
        : [];
      const goal = goals.some((g) => g.status !== "done") ? "goal" : goals.length ? "done" : "";
      const button = `<button class="lane" type="button" data-lane="${esc(lane.key)}" data-replies="${off ? "off" : "on"}" aria-pressed="${pressed}">
        <span class="lane-name">${esc(lane.name)}</span>
        ${goal ? `<span class="lane-goal" data-state="${goal}">${goal}</span>` : ""}
        ${off ? '<span class="lane-off">off</span>' : ""}
        <span class="lane-count">${lane.count}</span>
      </button>`;
      if (!lane.key || lane.key === "group" || lane.key === "other") return button;
      return `<div class="lane-row">${button}</div>`;
    })
    .join("");
}

function entryFor(item) {
  const kind = kindOf(item);
  const thread = displayThread(item);
  const sender = item.group && item.sender ? `<span class="sender">${esc(item.sender)}</span>` : "";
  let verdict = "";

  if (kind === "replied") {
    verdict = `<span class="chip" data-kind="replied">replied</span>
      <span class="verdict-text">${esc(item.reply)}</span>`;
  } else if (kind === "held") {
    verdict = `<span class="chip" data-kind="held">needs you</span>
      <span class="verdict-text quiet">no reply sent</span>`;
  } else if (kind === "error") {
    verdict = `<span class="chip" data-kind="error">send failed</span>
      <span class="verdict-text quiet">nothing went out</span>`;
  } else if (kind === "skipped") {
    verdict = `<span class="chip">skipped</span>
      <span class="verdict-text quiet">${esc(SKIP_TEXT[item.skip] || item.skip)}</span>`;
  } else if (kind === "pending") {
    verdict = `<span class="chip">pending</span>
      <span class="verdict-text quiet">not triaged yet</span>`;
  } else {
    verdict = `<span class="chip">logged</span>
      <span class="verdict-text quiet">no reply sent</span>`;
  }

  const linkable = Boolean(item.thread_id);
  return `<article class="entry" data-kind="${kind}" data-thread="${esc(item.thread_id || "")}" data-ts="${esc(item.ts || "")}"${linkable ? ' tabindex="0" role="button"' : ""}>
    <time datetime="${esc(item.ts || item.received_at || "")}">${clock(item.ts || item.received_at)}</time>
    <div>
      <div class="entry-meta">
        <span class="entry-thread">${esc(thread)}</span>
        ${sender}
      </div>
      <p class="entry-text">${esc(item.text)}</p>
      ${item.reason && kind !== "skipped" && kind !== "pending" ? `<p class="entry-reason">${esc(item.reason)}</p>` : ""}
      <div class="verdict">${verdict}</div>
    </div>
  </article>`;
}

function renderFeed() {
  const feed = $("#feed");
  const empty = $("#empty");
  feed.setAttribute("aria-busy", "false");
  const rows = (state.items || []).slice(0, state.feedLimit);
  const signature = [
    state.openThread || "",
    state.feedLimit,
    state.q || "",
    state.kind || "",
    state.lane || "",
    state.items ? state.items.length : 0,
    state.status ? state.status.missing : "",
    state.status && state.status.counts ? state.status.counts.messages : "",
    rows.map((item) => `${item.id}|${item.ts || ""}|${item.received_at || ""}|${item.text || ""}|${item.thread_id || ""}|${item.thread_name || ""}|${item.sender || ""}|${item.group ? 1 : 0}|${item.priority || ""}|${item.reason || ""}|${item.reply || ""}|${item.reply_status || ""}|${item.skip || ""}`).join("\n"),
  ].join("\n");
  if (signature === state.feedKey) return;
  state.feedKey = signature;

  if (state.openThread) {
    feed.innerHTML = "";
    empty.hidden = true;
    return;
  }

  if (!rows.length) {
    feed.innerHTML = "";
    $("#log-count").textContent = state.items.length ? String(state.items.length) : "";
    $("#feed-more").hidden = true;
    empty.hidden = false;
    if (state.status && state.status.missing) {
      empty.textContent = `No database at ${state.status.database}. Start the harness first: harness/.venv/bin/python harness/run.py --send`;
    } else if (state.q || state.lane || state.kind) {
      empty.textContent = "Nothing matches. Clear the search or pick another lane.";
    } else if (state.status && state.status.counts && state.status.counts.messages === 0) {
      empty.textContent = "No messages yet. The next poll lands new DMs here.";
    } else {
      empty.textContent = "No entries yet.";
    }
    return;
  }

  empty.hidden = true;
  const chunks = [];
  let lastDay = null;
  for (const item of rows) {
    const key = dayKey(item.ts || item.received_at);
    if (key !== lastDay) {
      chunks.push(`<div class="day"><span>${esc(dayLabel(item.ts || item.received_at))}</span></div>`);
      lastDay = key;
    }
    chunks.push(entryFor(item));
  }
  feed.innerHTML = chunks.join("");
  $("#log-count").textContent = state.items.length ? String(state.items.length) : "";
  const more = $("#feed-more");
  more.hidden = state.items.length <= state.feedLimit;
  if (!more.hidden) {
    more.textContent = `show ${Math.min(40, state.items.length - state.feedLimit)} more`;
  }
}

function threadRow(thread) {
  const laneOn = ((state.status && state.status.reply_lanes) || []).includes(thread.lane);
  const globalPaused = Boolean(state.status && state.status.paused);
  const stateName = thread.paused
    ? "paused"
    : globalPaused
      ? "idle"
      : thread.ai || laneOn
        ? "ai"
        : thread.active
          ? "active"
          : "idle";
  const stateLabel = thread.paused
    ? "paused"
    : globalPaused
      ? "held"
      : thread.ai || laneOn
        ? "AI"
        : thread.active
          ? "active"
          : "";
  const goal = (state.standingItems || []).find((g) => g.thread_id === thread.thread_id);
  const goalLabel = goal ? (goal.status === "done" ? "done" : "goal") : "";
  const laneLabel = thread.lane && laneName(thread.lane) && laneName(thread.lane) !== thread.name
    ? laneName(thread.lane)
    : "";
  return `<button class="thread" type="button" data-thread="${esc(thread.thread_id)}" data-start="${esc(thread.start || "")}" data-state="${stateName}">
    <span class="avatar-wrap">${avatarMarkup(thread.name)}<span class="thread-mark" data-state="${stateName}" aria-hidden="true"></span></span>
    <span class="thread-main">
      <span class="thread-top">
        <span class="thread-name">${esc(thread.name)}</span>
        ${laneLabel ? `<span class="thread-lane">${esc(laneLabel)}</span>` : ""}
        ${stateLabel ? `<span class="thread-state" data-state="${stateName}">${stateLabel}</span>` : ""}
        ${goalLabel ? `<span class="thread-goal" data-done="${goal.status === "done"}">${goalLabel}</span>` : ""}
      </span>
      <span class="thread-preview">${esc(thread.last_text || "No messages")}</span>
    </span>
    <span class="thread-meta">${ago(thread.last_ts)}</span>
  </button>`;
}

function renderNeeds() {
  const all = (state.needs || []).filter(
    (item) => item.priority === "important" && !item.reply && !item.skip
  );
  const rows = state.needsAll ? all : all.slice(0, 3);
  const signature = `${state.needsAll}\n${all.map((item) => `${item.id}|${item.ts || ""}|${item.thread_id || ""}|${item.text || ""}`).join("\n")}`;
  if (signature === state.needsKey) {
    document.querySelectorAll("#needs-list .need-row").forEach((node, index) => {
      const item = rows[index];
      const time = node.querySelector(".need-time");
      if (item && time) time.textContent = ago(item.ts);
    });
    return;
  }
  state.needsKey = signature;
  $("#needs").hidden = !rows.length;
  $("#needs-count").textContent = all.length ? String(all.length) : "";
  $("#needs-list").innerHTML = rows.map((item) => `<div class="need-row">
    <button class="need" type="button" data-thread="${esc(item.thread_id)}" data-ts="${esc(item.ts || "")}">
      ${avatarMarkup(displayThread(item), "avatar-sm")}
      <span class="need-name">${esc(displayThread(item))}</span>
      <span class="need-text">${esc(item.text)}</span>
      <span class="need-time">${ago(item.ts)}</span>
    </button>
    <button class="need-done quiet-link" type="button" data-handled="${esc(item.id)}" aria-label="Mark handled">done</button>
  </div>`).join("");
  const more = $("#needs-more");
  more.hidden = all.length <= 3;
  more.textContent = state.needsAll ? "fewer" : `${Math.max(0, all.length - 3)} more`;
}

function renderThreads() {
  const all = state.threads.filter(
    (thread) => !state.lane || thread.bucket === state.lane
  );
  const old = all.filter((thread) => thread.stale);
  const rows = state.showStale ? all : all.filter((thread) => !thread.stale);
  const pausedThreads = all.filter(
    (thread) => thread.paused && thread.bucket !== "group"
  ).length;
  const signature = [
    state.lane,
    state.showStale,
    state.status ? state.status.paused : "",
    state.status ? (state.status.reply_lanes || []).join(",") : "",
    pausedThreads,
    old.length,
    rows.length,
    rows.map((thread) => {
      const goal = (state.standingItems || []).find((g) => g.thread_id === thread.thread_id);
      return `${thread.thread_id}|${thread.start || ""}|${thread.last_ts || ""}|${thread.last_text || ""}|${thread.count || 0}|${thread.paused ? 1 : 0}|${thread.ai ? 1 : 0}|${thread.active ? 1 : 0}|${thread.lane || ""}|${thread.name || ""}|${goal ? `${goal.status}:${goal.stage || ""}` : ""}`;
    }).join("\n"),
  ].join("\n");
  if (signature === state.threadsKey) {
    document.querySelectorAll("#thread-list .thread").forEach((node) => {
      const thread = rows.find((item) => item.thread_id === node.dataset.thread);
      const meta = node.querySelector(".thread-meta");
      if (thread && meta) meta.textContent = ago(thread.last_ts);
    });
    return;
  }
  state.threadsKey = signature;
  $("#threads-count").textContent = rows.length ? String(rows.length) : "";
  const clear = $("#thread-clear");
  clear.hidden = !pausedThreads;
  clear.textContent = pausedThreads === 1
    ? "clear the pause"
    : `clear all ${pausedThreads} pauses`;
  const toggle = $("#show-old");
  toggle.hidden = !old.length;
  toggle.textContent = state.showStale
    ? "hide old threads"
    : `show ${old.length} old thread${old.length === 1 ? "" : "s"}`;
  if (!rows.length) {
    $("#thread-list").innerHTML = '<p class="empty">No thread for this lane.</p>';
    return;
  }
  $("#thread-list").innerHTML = rows.map(threadRow).join("");
}

function convMessage(msg, index = 0) {
  const who = msg.who || "them";
  const label = who === "ai" ? aiVoiceName() : who === "them" ? (msg.author || "them") : "you";
  let note = "";
  let noteKind = "";
  if (who === "them") {
    if (msg.priority === "important") {
      note = `held · ${msg.reason || "needs you"}`;
      noteKind = "held";
    } else if (msg.reply_status === "error") {
      note = "send failed";
      noteKind = "error";
    } else if (msg.skip) {
      note = `skipped · ${SKIP_TEXT[msg.skip] || msg.skip}`;
      noteKind = "skip";
    } else if (msg.reason) {
      note = msg.reason;
      noteKind = "skip";
    }
  }
  const skipNote = Boolean(note && noteKind === "skip");
  const noteId = `msg-note-${index}`;
  const skipToggle = skipNote
    ? `<button class="msg-skip-toggle" type="button" aria-expanded="false" aria-controls="${noteId}" aria-label="Why was this message skipped?">why?</button>`
    : "";
  const noteMarkup = skipNote
    ? `<p class="msg-note" id="${noteId}" data-note-kind="skip" hidden>${esc(note)}</p>`
    : note
      ? `<p class="msg-note" data-note-kind="${noteKind}">${esc(note)}</p>`
      : "";
  const text = (msg.text || "").replace(/<@!?\d+>/g, "@you");
  const media = msg.media || {};
  const attachment = (media.attachments || []).find(
    (item) => (item.type || "").startsWith("image/") && (item.local || item.url)
  ) || {};
  const image = attachment.local || attachment.url;
  return `<article class="msg" data-who="${who}" data-ts="${esc(msg.ts || "")}">
    <div class="msg-head">
      <span class="msg-author">${esc(label)}</span>
      <time datetime="${esc(msg.ts || "")}">${clock(msg.ts)}</time>
      ${msg.is_ai ? '<span class="chip" data-kind="ai">AI</span>' : ""}
      ${skipToggle}
    </div>
    ${text ? `<p class="msg-text">${esc(text)}</p>` : ""}
    ${image ? `<a class="msg-image-link" href="${esc(image)}" target="_blank" rel="noreferrer" title="Open full image"><img class="msg-image" src="${esc(image)}" alt="attachment" loading="lazy" onerror="this.hidden=true;this.parentElement.nextElementSibling.hidden=false"></a>` : ""}
    ${image ? '<span class="msg-media-fallback" hidden>image unavailable</span>' : ""}
    ${noteMarkup}
  </article>`;
}

function renderHyperBar(conv, { isGroup, current }) {
  const hyper = conv.hyper || {};
  const bar = $("#hyper-bar");
  if (!bar) return;
  bar.hidden = !current || isGroup || conv.paused;
  if (bar.hidden) return;
  const button = $("#conv-hyper");
  button.textContent = hyper.enabled ? "stop hyper" : "start hyper";
  button.dataset.on = hyper.enabled ? "true" : "false";
  if (hyper.enabled) {
    const left = Math.max(0, Math.ceil((hyper.remaining_seconds || 0) / 60));
    const nudges = `${hyper.followups || 0}/${hyper.max_followups || 6} nudges`;
    $("#hyper-meta").textContent = `${hyper.turns || 0}/${hyper.max_turns || 24} turns · ${left}m left · ${nudges}`;
  } else {
    $("#hyper-meta").textContent = "fast replies until you message or hit a limit";
  }
}

function renderConversation(options = {}) {
  const conv = state.conversation;
  if (!conv) return;
  const last = conv.messages.length ? conv.messages[conv.messages.length - 1].id : "";
  const proactiveKey = state.proactive
    ? `${state.proactive.id}:${state.proactive.status}:${state.proactive.revision || 1}`
    : "";
  let messageHash = conv.messages.length;
  for (const item of conv.messages) {
    const text = `${item.id}|${item.who || ""}|${item.text || ""}|${item.ts || ""}`;
    for (let i = 0; i < text.length; i += 1) {
      messageHash = (messageHash * 31 + text.charCodeAt(i)) | 0;
    }
  }
  const isGroup = conv.bucket === "group";
  const current = Boolean(conv.current);
  const voice = clonedVoice();
  const voiceKey = voice ? `${voice.key || ""}:${voice.name}` : "self";
  renderHyperBar(conv, { isGroup, current });
  const key = `${conv.messages.length}|${last}|${messageHash}|${conv.paused}|${conv.active}|${conv.ai}|${proactiveKey}|${state.confirmSend}|${voiceKey}`;
  if (key === state.convKey) return;
  state.convKey = key;

  const laneOn = ((state.status && state.status.reply_lanes) || []).includes(conv.lane);
  const aiControlled = Boolean(conv.ai) || laneOn;
  const hyper = conv.hyper || {};

  $("#conv-title").textContent = conv.name || "Thread";
  const convAvatar = $("#conv-avatar");
  const convParts = avatarFor(conv.name || "Thread");
  convAvatar.textContent = convParts.initials;
  convAvatar.style.setProperty("--hue", convParts.hue);
  const bits = [];
  const lane = laneName(conv.lane);
  if (lane && lane !== conv.name) bits.push(lane);
  if (voice) bits.push(`voice: ${voice.name}`);
  bits.push(`${conv.count} message${conv.count === 1 ? "" : "s"}`);
  const range = rangeLabel(conv.start, conv.end);
  if (range) bits.push(range);
  const globalPaused = Boolean(state.status && state.status.paused);
  if (conv.paused) bits.push(conv.paused_source === "human" ? "paused · you sent a message" : "paused");
  else if (globalPaused) bits.push("harness paused");
  else if (hyper.enabled) bits.push(`hyper ${hyper.turns || 0}/${hyper.max_turns || 24}`);
  else if (conv.ai) bits.push("AI on");
  else if (laneOn) bits.push("AI lane");
  else if (!isGroup) bits.push("AI off for this lane");
  const latest = conv.messages[conv.messages.length - 1];
  const latestAge = latest && latest.ts ? (Date.now() - new Date(latest.ts).getTime()) / 1000 : 0;
  const maxAge = 900;
  if (
    current &&
    !conv.paused &&
    aiControlled &&
    latest &&
    latest.who === "them" &&
    latestAge > maxAge
  ) {
    bits.push("last message too old to answer");
  }
  $("#conv-meta").textContent = bits.join(" · ");
  $("#conv-meta").title = voice ? `Replying as ${voice.name}` : "";

  const ai = $("#conv-ai");
  const pause = $("#conv-stop");
  const takeover = $("#conv-takeover");
  if (!current || isGroup) {
    ai.hidden = true;
    takeover.hidden = true;
    pause.hidden = true;
  } else if (conv.paused) {
    ai.hidden = false;
    ai.textContent = "resume + reply";
    takeover.hidden = true;
    pause.hidden = true;
  } else if (conv.ai || hyper.enabled) {
    ai.hidden = true;
    takeover.hidden = true;
    pause.hidden = false;
    pause.textContent = "pause AI";
  } else if (laneOn) {
    ai.hidden = true;
    takeover.hidden = false;
    pause.hidden = false;
    pause.textContent = "pause AI";
  } else {
    ai.hidden = false;
    ai.textContent = "AI take over";
    takeover.hidden = true;
    pause.hidden = true;
  }

  renderProactive(conv, { isGroup, laneOn, current });
  renderConvGoal(conv);

  const chunks = [];
  let currentDay = null;
  let messageIndex = 0;
  for (const msg of conv.messages) {
    const day = dayKey(msg.ts);
    if (day !== currentDay) {
      chunks.push(`<p class="conv-day"><span>${esc(dayLabel(msg.ts))}</span></p>`);
      currentDay = day;
    }
    chunks.push(convMessage(msg, messageIndex));
    messageIndex += 1;
  }
  $("#conv-body").innerHTML = chunks.join("");

  const body = $("#conv-body");
  if (options.scroll && !state.at && body) {
    body.scrollTop = body.scrollHeight;
  }
}

function renderProactive(conv, { isGroup, current }) {
  const card = $("#proactive-card");
  const note = $("#proactive-note");
  const actions = $("#proactive-actions");
  const item = state.proactive;
  const busy = item && ["draft", "queued", "sent"].includes(item.status);

  card.hidden = !busy;
  note.hidden = true;
  note.textContent = "";

  if (busy) {
    $("#proactive-plan").textContent = item.plan || "opener";
    $("#proactive-message").textContent = item.message || "";
    const steps = item.steps || [];
    const step = Number(item.step || 0);
    const stepEl = $("#proactive-step");
    if (steps.length) {
      const index = Math.min(step, steps.length - 1);
      stepEl.hidden = false;
      stepEl.textContent = `step ${index + 1}/${steps.length} · ${steps[index]}`;
    } else {
      stepEl.hidden = true;
      stepEl.textContent = "";
    }
    $("#proactive-regen").hidden = item.status !== "draft";
    const hyperHint = $("#proactive-hyper-hint");
    hyperHint.hidden = item.status !== "draft";
    hyperHint.textContent = item.status === "draft" ? "queue starts a hyper session" : "";
    if (item.status === "draft") {
      if (conv.paused) {
        actions.innerHTML = `<span class="proactive-state">thread paused</span>
          <button class="quiet-link" type="button" data-act="discard">discard</button>`;
        note.hidden = false;
        note.textContent = "resume before queueing this opener";
      } else if (state.needsForce) {
        actions.innerHTML = `<span class="confirm-text">thread active ${esc(state.needsForce.last_age_minutes)}m ago. queue anyway?</span>
          <button class="button" type="button" data-act="send-force">send anyway</button>
          <button class="quiet-link" type="button" data-act="back">back</button>`;
      } else if (state.confirmSend) {
        actions.innerHTML = `<span class="confirm-text">queue this for ${esc(conv.name)}?</span>
          <button class="button" type="button" data-act="send">queue</button>
          <button class="quiet-link" type="button" data-act="back">back</button>`;
      } else {
        actions.innerHTML = `<button class="button" type="button" data-act="ask">queue</button>
          <button class="quiet-link" type="button" data-act="discard">discard</button>`;
      }
    } else if (item.status === "queued") {
      if (conv.paused) {
        actions.innerHTML = `<span class="proactive-state">thread paused</span>
          <button class="quiet-link" type="button" data-act="cancel">cancel</button>`;
      } else {
        const held = item.force_send
          ? " · sending now"
          : item.error
            ? ` · held: ${esc(item.error)}`
            : " · sends on the next poll";
        actions.innerHTML = `<span class="proactive-state">queued${held}</span>
          <button class="quiet-link" type="button" data-act="send-now">send now</button>
          <button class="quiet-link" type="button" data-act="cancel">cancel</button>`;
      }
    } else {
      actions.innerHTML = `<span class="proactive-state">sent</span>`;
    }
    if (item.status === "draft" && item.error) {
      note.hidden = false;
      note.textContent = `held · ${item.error}`;
    }
    return;
  }

  $("#proactive-regen").hidden = true;
  $("#proactive-step").hidden = true;
  if (item && item.status === "draft" && item.error) {
    note.hidden = false;
    note.textContent = `held · ${item.error}`;
    return;
  }
  if (item && item.status === "error") {
    note.hidden = false;
    note.textContent = `send failed: ${item.error || "unknown"}`;
    return;
  }

}

function currentLaneThread(lane) {
  return (state.threads || []).find((t) => t.lane === lane && t.current) || null;
}

function renderConvGoal(conv) {
  const goal = (state.standingItems || []).find((g) => g.thread_id === conv.thread_id);
  const button = $("#conv-goal");
  const laneOn = ((state.status && state.status.reply_lanes) || []).includes(conv.lane);
  const canSet = Boolean(conv.current) && !conv.paused && conv.bucket !== "group" && (conv.ai || laneOn);
  button.hidden = !canSet;
  if (goal) {
    const ctx = conv.goal_context;
    const plan = ctx && ctx.steps && ctx.steps.length
      ? ` · step ${Math.min(ctx.step + 1, ctx.steps.length)}/${ctx.steps.length}`
      : "";
    button.textContent = `goal: ${goal.goal}${plan}${goal.status === "done" ? " · done" : " · edit"}`;
  } else if (canSet) {
    button.textContent = "set a goal";
  }
}

function adviceForLane(laneKey, threadId) {
  return (state.advice || []).filter(
    (item) =>
      item.lane === laneKey ||
      (threadId && item.thread_id === threadId) ||
      (!item.lane && !item.thread_id)
  );
}

function renderGoals() {
  const lanes = (state.lanes || []).filter(
    (lane) => lane.key && lane.key !== "group" && lane.key !== "other"
  );
  const infos = lanes.map((lane) => {
    const thread = currentLaneThread(lane.key);
    const goal = thread
      ? (state.standingItems || []).find((g) => g.thread_id === thread.thread_id)
      : null;
    const enabled = lane.replies !== false;
    const canSet = Boolean(thread) && enabled;
    const isDone = Boolean(goal && goal.status === "done");
    const stage = goal ? (goal.stage || "") : "";
    const held = stage === "queued" && Boolean(goal.stage_error);
    const statusText = !thread
      ? "no thread"
      : !enabled
      ? "off"
      : isDone
        ? "done"
        : held
          ? "held"
          : stage === "queued"
            ? "queued"
            : stage === "sent"
              ? "running"
              : stage === "draft"
                ? "draft"
                : goal
                  ? "idle"
                  : "set";
    const statusKind = !thread
      ? "off"
      : !enabled
      ? "off"
      : isDone
        ? "done"
        : held
          ? "held"
          : stage === "sent"
            ? "running"
            : stage === "queued" || stage === "draft"
              ? "active"
              : "none";
    const hasRun = ["draft", "queued", "sent"].includes(stage);
    const primaryLabel = goal ? (hasRun ? "save goal" : "start goal") : "set goal";
    return { lane, thread, goal, enabled, canSet, isDone, stage, held, statusText, statusKind, primaryLabel };
  });

  const signature = infos.map((info) => {
    return `${info.lane.key}:${info.enabled ? 1 : 0}:${info.thread ? info.thread.thread_id : ""}:${info.thread ? info.thread.start : ""}:${info.thread ? info.thread.count : 0}:${info.goal ? info.goal.goal : ""}:${info.goal ? info.goal.status : ""}:${info.goal ? info.goal.stage : ""}:${info.goal ? info.goal.stage_error : ""}`;
  }).join("|") + `|${state.goalEdit}|${(state.advice || []).map((a) => a.id).join(",")}`;
  if (signature === state.goalsKey) return;
  const active = document.activeElement;
  if (active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA") && $("#goal-list").contains(active)) {
    return;
  }
  state.goalsKey = signature;
  $("#goals").hidden = !infos.length;
  const goalCount = infos.filter((info) => info.goal).length;
  $("#goals-count").textContent = goalCount ? String(goalCount) : "";

  const currentIds = new Set(infos.map((info) => info.thread ? info.thread.thread_id : ""));
  const done = (state.standingItems || [])
    .filter((goal) => goal.status === "done" && currentIds.has(goal.thread_id))
    .sort((a, b) => String(b.done_at || "").localeCompare(String(a.done_at || "")))[0];
  const banner = $("#goal-done");
  banner.hidden = !done;
  if (done) {
    const doneInfo = infos.find((info) => info.thread && info.thread.thread_id === done.thread_id);
    const name = doneInfo ? doneInfo.lane.name : done.name;
    banner.textContent = `done · ${name}: ${done.goal} · ${done.done_reason === "call" ? "call detected" : done.done_reason || "marked done"}`;
  }

  const rows = infos.map((info) => {
    const expanded = state.goalEdit === info.lane.key;
    return `<div class="goal-row" data-lane="${esc(info.lane.key)}" data-empty="${info.goal ? "false" : "true"}" data-selected="${expanded}">
      <button class="goal-line" type="button" data-edit="${esc(info.lane.key)}" aria-expanded="${expanded}">
        <span class="goal-name">${esc(info.lane.name)}${info.isDone ? ' <span class="goal-done-mark">done</span>' : ""}</span>
        <span class="goal-text">${info.goal ? esc(info.goal.goal) : "No goal"}</span>
        <span class="goal-status" data-state="${info.statusKind}">${info.statusText}</span>
      </button>
    </div>`;
  }).join("");

  const editing = infos.find((info) => info.lane.key === state.goalEdit);
  let editor = "";
  if (editing) {
    const advice = editing.thread
      ? adviceForLane(editing.lane.key, editing.thread.thread_id)
      : [];
    const draftLabel = "new opener";
    const draft = state.goalDrafts[editing.lane.key];
    const goalValue = draft !== undefined
      ? draft
      : (editing.goal ? editing.goal.goal : "");
    const adviceLabel = `Advice for ${editing.lane.name}`;
    editor = `<form class="goal-form goal-editor" data-lane="${esc(editing.lane.key)}" data-thread="${esc(editing.thread ? editing.thread.thread_id : "")}" data-start="${esc(editing.thread ? editing.thread.start : "")}">
      <div class="goal-editor-head">
        <div>
          <span class="goal-editor-lane">${esc(editing.lane.name)}</span>
          <span class="goal-editor-status" data-state="${editing.statusKind}">${editing.statusText}</span>
        </div>
        <button class="quiet-link" type="button" data-close-editor>close</button>
      </div>
      <label class="visually-hidden" for="goal-${esc(editing.lane.key)}">Goal for ${esc(editing.lane.name)}</label>
      <div class="goal-main">
        <input id="goal-${esc(editing.lane.key)}" type="text" value="${esc(goalValue)}" placeholder="${!editing.thread ? "no thread to plan" : editing.enabled ? "convince him to come over today at 5" : "AI is off for this lane"}" autocomplete="off" required${editing.canSet ? "" : " disabled"}>
      </div>
      <div class="goal-actions">
        <button class="button" type="submit" data-label="${editing.primaryLabel}"${editing.canSet ? "" : " disabled"}>${editing.primaryLabel}</button>
        <button class="quiet-link" type="button" data-clear${editing.goal && editing.canSet ? "" : " hidden"}${editing.canSet ? "" : " disabled"}>clear</button>
        ${editing.goal && editing.canSet && !editing.isDone ? `<button class="quiet-link" type="button" data-draft>${draftLabel}</button>` : ""}
        ${editing.goal && editing.canSet && !editing.isDone ? '<button class="quiet-link" type="button" data-done>done</button>' : ""}
        ${editing.thread ? `<button class="quiet-link goal-open" type="button" data-open="${esc(editing.thread.thread_id)}" data-start="${esc(editing.thread.start)}">open</button>` : ""}
      </div>
      <div class="goal-advice-row">
        <input name="advice" aria-label="${esc(adviceLabel)}" placeholder="advice (optional)" autocomplete="off"${editing.canSet ? "" : " disabled"}>
        <button class="quiet-link" type="button" data-advice-save${editing.canSet ? "" : " disabled"}>save advice</button>
      </div>
      ${advice.length ? `<div class="advice-chips">${advice.map((item) => `<span class="advice-chip">${esc(item.text)}<button type="button" data-remove-advice="${item.id}" aria-label="forget this advice">×</button></span>`).join("")}</div>` : ""}
    </form>`;
  }

  $("#goal-list").innerHTML = rows + editor;
}

function syncUrl(push = true) {
  const params = new URLSearchParams();
  if (state.openThread) {
    params.set("thread", state.openThread);
    if (state.at) params.set("at", state.at);
  } else if (state.view === "lanes") {
    params.set("view", "lanes");
    if (state.settingsLane) params.set("lane", state.settingsLane);
  } else if (state.view === "personas") {
    params.set("view", "personas");
    if (state.personaKey) params.set("persona", state.personaKey);
  } else {
    if (state.lane) params.set("lane", state.lane);
    if (state.kind) params.set("kind", state.kind);
    if (state.q) params.set("q", state.q);
  }
  const query = params.toString();
  const next = query ? `?${query}` : location.pathname;
  if (next === location.pathname + location.search) return;
  if (push) history.pushState({}, "", next);
  else history.replaceState({}, "", next);
}

async function openConversation(threadId, start, at, push = true) {
  const token = ++state.navToken;
  state.pendingFocus = null;
  if (push && !state.openThread) {
    const origin = document.activeElement && document.activeElement.closest("[data-thread]");
    if (origin) {
      const thread = origin.dataset.thread;
      const ts = origin.dataset.ts || "";
      state.returnFocus = {
        threadId: thread,
        selector: origin.classList.contains("need")
          ? `.need[data-thread="${CSS.escape(thread)}"][data-ts="${CSS.escape(ts)}"]`
          : origin.classList.contains("entry")
            ? `.entry[data-thread="${CSS.escape(thread)}"][data-ts="${CSS.escape(ts)}"]`
            : `#thread-list .thread[data-thread="${CSS.escape(thread)}"]`,
      };
    } else {
      state.returnFocus = null;
    }
    state.returnScroll = { x: window.scrollX, y: window.scrollY };
  }
  const known = (state.threads || []).find((item) => item.thread_id === threadId);
  state.openThread = threadId;
  state.at = at || null;
  state.threadFromApp = push;
  syncUrl(push);
  state.conversation = null;
  state.convKey = null;
  state.proactive = null;
  state.confirmSend = false;
  state.needsForce = null;
  state.followOpen = false;
  $("#board").hidden = true;
  $("#lane-settings").hidden = true;
  $("#persona-settings").hidden = true;
  $("#viewbar").hidden = true;
  $("#conversation").hidden = false;
  document.body.classList.add("thread-open");
  $("#conv-title").textContent = known ? known.name : "Thread";
  const loadingAvatar = avatarFor(known ? known.name : "?");
  $("#conv-avatar").textContent = loadingAvatar.initials;
  $("#conv-avatar").style.setProperty("--hue", loadingAvatar.hue);
  $("#conv-meta").textContent = "loading";
  $("#hyper-bar").hidden = true;
  $("#hyper-setup").hidden = true;
  $("#proactive-card").hidden = true;
  $("#proactive-note").hidden = true;
  $("#conv-ai").hidden = true;
  $("#conv-stop").hidden = true;
  $("#conv-goal").hidden = true;
  $("#conv-body").innerHTML = '<p class="empty">Loading thread…</p>';
  window.scrollTo(0, 0);
  try {
    const params = [];
    if (at) params.push(`at=${encodeURIComponent(at)}`);
    else if (start) params.push(`start=${encodeURIComponent(start)}`);
    const suffix = params.length ? `?${params.join("&")}` : "";
    const data = await api(`/api/thread/${encodeURIComponent(threadId)}${suffix}`);
    if (token !== state.navToken) return;
    state.conversation = data;
    try {
      const proactive = await api(
        `/api/proactive?episode_id=${encodeURIComponent(state.conversation.episode_id)}`
      );
      if (token !== state.navToken) return;
      state.proactive = proactive.item;
    } catch (error) {
      if (token !== state.navToken) return;
      state.proactive = null;
    }
    state.followOpen = Boolean(state.conversation.current) && !at;
    showError("");
    renderConversation({ scroll: true });
    const back = $("#conv-back");
    if (back) back.focus({ preventScroll: true });
    if (at) {
      const target = [...document.querySelectorAll("#conv-body .msg")].find(
        (node) => node.dataset.ts === at
      );
      if (target) {
        target.classList.add("is-target");
        const body = $("#conv-body");
        const centerTarget = () => {
          if (!document.body.contains(target)) return;
          const bodyRect = body.getBoundingClientRect();
          const targetRect = target.getBoundingClientRect();
          const delta = targetRect.top - bodyRect.top
            + targetRect.height / 2 - body.clientHeight / 2;
          body.scrollTop = Math.max(
            0,
            Math.min(body.scrollHeight - body.clientHeight, body.scrollTop + delta)
          );
        };
        centerTarget();
        requestAnimationFrame(centerTarget);
        window.setTimeout(centerTarget, 300);
      }
    }
  } catch (error) {
    if (token !== state.navToken) return;
    const message = (error && error.message) || "Could not load this thread.";
    showError(message);
    $("#conv-meta").textContent = "could not load";
    $("#conv-body").innerHTML = `<div class="empty">${esc(message)} <button id="conv-retry" class="quiet-link" type="button">try again</button></div>`;
    $("#conv-retry").addEventListener("click", () => openConversation(threadId, start, at, false));
    const back = $("#conv-back");
    if (back) back.focus({ preventScroll: true });
  }
}

function focusReturnTarget(returnFocus) {
  if (!returnFocus) return false;
  const target = document.querySelector(returnFocus.selector)
    || document.querySelector(`#thread-list .thread[data-thread="${CSS.escape(returnFocus.threadId)}"]`);
  if (!target) return false;
  const panel = target.closest("details");
  if (panel) panel.open = true;
  target.focus({ preventScroll: true });
  return true;
}

function focusSelector(selector, attempts = 0) {
  requestAnimationFrame(() => {
    const target = document.querySelector(selector);
    if (target) {
      target.focus({ preventScroll: true });
      return;
    }
    if (attempts < 2) window.setTimeout(() => focusSelector(selector, attempts + 1), 0);
  });
}

function focusProactiveAction(preferred = []) {
  requestAnimationFrame(() => {
    for (const act of preferred) {
      const button = document.querySelector(`#proactive-actions [data-act="${CSS.escape(act)}"]`);
      if (button && !button.hidden) {
        button.focus({ preventScroll: true });
        return;
      }
    }
    const card = $("#proactive-card");
    if (card && !card.hidden) {
      const first = card.querySelector("button, input");
      if (first) {
        first.focus({ preventScroll: true });
        return;
      }
    }
    const back = $("#conv-back");
    if (back) back.focus({ preventScroll: true });
  });
}

function closeConversation(refresh = true, push = true) {
  state.navToken += 1;
  state.openThread = null;
  state.threadFromApp = false;
  state.at = null;
  state.conversation = null;
  state.convKey = null;
  state.confirmSend = false;
  $("#conversation").hidden = true;
  document.body.classList.remove("thread-open");
  const laneStrip = document.querySelector(".lanes");
  if (laneStrip) laneStrip.hidden = state.view !== "board";
  $("#viewbar").hidden = false;
  $("#board").hidden = state.view !== "board";
  $("#lane-settings").hidden = state.view !== "lanes";
  $("#persona-settings").hidden = state.view !== "personas";
  const returnFocus = state.returnFocus;
  state.returnFocus = null;
  if (returnFocus && state.view === "board") {
    state.pendingFocus = returnFocus;
    requestAnimationFrame(() => focusReturnTarget(returnFocus));
  }
  const restoreScroll = state.returnScroll;
  state.returnScroll = null;
  if (restoreScroll && state.view === "board") {
    requestAnimationFrame(() => window.scrollTo(restoreScroll.x, restoreScroll.y));
  }
  if (state.view === "lanes") {
    state.profileKey = null;
    renderSettings(true);
  }
  if (state.view === "personas") {
    renderPersonaList();
    renderPersonaDetail(true);
  }
  syncUrl(push);
  if (refresh) load();
}

async function loadEarlier() {
  const conv = state.conversation;
  if (!conv || !conv.messages.length) return;
  const before = conv.messages[0].ts;
  const body = $("#conv-body");
  const height = body ? body.scrollHeight : 0;
  try {
    const data = await api(
      `/api/thread/${encodeURIComponent(conv.thread_id)}?limit=200&before=${encodeURIComponent(before)}`
    );
    conv.messages = data.messages.concat(conv.messages);
    conv.has_more = data.has_more;
    state.convKey = null;
    renderConversation();
    if (body) body.scrollTop = body.scrollHeight - height;
  } catch (error) {
    showError(error.message);
  }
}

function renderAll() {
  renderStatus();
  renderLanes();
  renderGoals();
  renderNeeds();
  renderThreads();
  renderFeed();
}

async function load() {
  if (state.busy) {
    state.reloadPending = true;
    return true;
  }
  state.busy = true;
  let ok = true;
  try {
    if (!state.booted) {
      const boot = new URLSearchParams(location.search);
      const view = boot.get("view");
      state.view = ["board", "lanes", "personas"].includes(view) ? view : "board";
      if (state.view === "lanes") {
        state.settingsLane = boot.get("lane") || null;
      } else if (state.view === "personas") {
        state.personaKey = boot.get("persona") || null;
      } else {
        state.lane = boot.get("lane") || "";
        state.kind = boot.get("kind") || "";
        state.q = boot.get("q") || "";
        state.goalEdit = null;
      }
      state.booted = true;
      paintFilters();
      $("#decisions").open = Boolean(state.q || state.kind);
    }
    const params = new URLSearchParams();
    if (state.lane) params.set("lane", state.lane);
    if (state.kind) params.set("kind", state.kind);
    if (state.q) params.set("q", state.q);
    params.set("limit", "400");

    const [status, lanes, activity, threads, standing, advice, needs] = await Promise.all([
      api("/api/status"),
      api("/api/lanes"),
      api(`/api/activity?${params.toString()}`),
      api("/api/threads"),
      api("/api/standing"),
      api("/api/advice"),
      api("/api/needs"),
    ]);

    state.status = status;
    state.lanes = lanes.items || [];
    state.threads = threads.items || [];
    state.standingItems = standing.items || [];
    state.advice = advice.items || [];
    state.needs = needs.items || [];
    state.loadError = "";
    state.loadFailedAt = 0;
    if (
      state.view === "personas" &&
      state.personaLoaded &&
      state.personaActive &&
      status.persona &&
      status.persona.key !== state.personaActive.key
    ) {
      loadPersonas();
    }

    const firstId = (activity.items && activity.items[0] && activity.items[0].id) || null;
    const changed = firstId && firstId !== state.firstId;
    state.firstId = firstId;

    if (state.view === "lanes" && !state.settingsLane) {
      const choices = state.lanes.filter((lane) => lane.key !== "group" && lane.key !== "other");
      state.settingsLane = (choices[0] || {}).key || null;
    }
    renderStatus();
    renderLanes();
    renderGoals();
    renderNeeds();
    renderThreads();
    if (!state.openThread) renderView();
    if (state.view === "lanes" && state.settingsLane && state.profileKey !== state.settingsLane) {
      state.profileKey = state.settingsLane;
      renderSettings(true);
    }
    if (state.view === "lanes" && state.settingsLane) {
      const currentLane = new URLSearchParams(location.search).get("lane");
      if (currentLane !== state.settingsLane) syncUrl(false);
    }

    if (state.view === "personas" && !state.personaLoaded) {
      loadPersonas();
    }

    if (!state.deepLinkDone) {
      state.deepLinkDone = true;
      const boot = new URLSearchParams(location.search);
      const wanted = boot.get("thread");
      if (wanted) openConversation(wanted, null, boot.get("at"), false);
    }

    if (state.openThread && state.followOpen) {
      try {
        const threadUrl = `/api/thread/${encodeURIComponent(state.openThread)}`;
        state.conversation = await api(threadUrl);
        try {
          const proactive = await api(
            `/api/proactive?episode_id=${encodeURIComponent(state.conversation.episode_id)}`
          );
          state.proactive = proactive.item;
        } catch (error) {
          state.proactive = null;
        }
        state.followOpen = Boolean(state.conversation.current);
        const messageBody = $("#conv-body");
        const nearBottom = messageBody
          ? messageBody.scrollHeight - messageBody.scrollTop - messageBody.clientHeight < 180
          : false;
        const previousScroll = messageBody ? messageBody.scrollTop : 0;
        renderConversation({ scroll: nearBottom });
        if (!nearBottom && messageBody) messageBody.scrollTop = previousScroll;
        renderConvGoal(state.conversation);
      } catch (error) {
        showError(error.message);
      }
    }

    if (state.nearTop || !changed) {
      state.items = activity.items || [];
      renderNeeds();
      renderFeed();
      $("#newbar").hidden = true;
    } else {
      $("#newbar").hidden = false;
    }

    if (state.pendingFocus) {
      const pending = state.pendingFocus;
      const active = document.activeElement;
      const target = document.querySelector(pending.selector)
        || document.querySelector(`#thread-list .thread[data-thread="${CSS.escape(pending.threadId)}"]`);
      const keep = !active || active === document.body || active === document.documentElement
        || (target && target.contains(active));
      state.pendingFocus = null;
      if (keep) requestAnimationFrame(() => focusReturnTarget(pending));
    }

    showError("");
  } catch (error) {
    ok = false;
    const message = (error && error.message) || "request failed";
    state.loadError = message;
    state.loadFailedAt = Date.now();
    showError(message);
    renderStatus();
  } finally {
    state.busy = false;
    if (state.reloadPending) {
      state.reloadPending = false;
      load();
    }
  }
  return ok;
}

function applyFilter(mutate) {
  state.returnScroll = null;
  state.returnFocus = null;
  state.pendingFocus = null;
  if (state.openThread) closeConversation(false, false);
  mutate();
  state.nearTop = true;
  state.feedLimit = 40;
  $("#newbar").hidden = true;
  renderLanes();
  renderThreads();
  syncUrl();
  load();
  window.scrollTo(0, 0);
}

function applyLogFilter(mutate) {
  mutate();
  state.nearTop = true;
  state.feedLimit = 40;
  $("#newbar").hidden = true;
  syncUrl(false);
  load();
}

function paintFilters() {
  const search = $("#search");
  if (search) search.value = state.q || "";
  document.querySelectorAll(".filter").forEach((button) => {
    button.setAttribute("aria-pressed", String((button.dataset.kind || "") === (state.kind || "")));
  });
}

$("#lane-list").addEventListener("click", (event) => {
  const button = event.target.closest("[data-lane]");
  if (!button) return;
  const key = button.dataset.lane;
  applyFilter(() => {
    state.lane = key;
    state.showStale = false;
    state.needsAll = false;
  });
  requestAnimationFrame(() => {
    const next = document.querySelector(`#lane-list .lane[data-lane="${CSS.escape(key)}"]`);
    if (next) next.focus({ preventScroll: true });
  });
});

document.querySelectorAll(".filter").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".filter").forEach((other) => other.setAttribute("aria-pressed", "false"));
    button.setAttribute("aria-pressed", "true");
    applyLogFilter(() => {
      state.kind = button.dataset.kind;
    });
  });
});

let searchTimer = null;
$("#search").addEventListener("input", (event) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    applyLogFilter(() => {
      state.q = event.target.value.trim();
    });
  }, 250);
});

const themeButton = $("#theme");
function paintTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeButton.textContent = theme === "dark" ? "light" : "dark";
  themeButton.setAttribute("aria-label", theme === "dark" ? "Switch to light theme" : "Switch to dark theme");
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = theme === "dark" ? "#0f1013" : "#f3f3ef";
}

themeButton.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  try {
    localStorage.setItem("dispatch-theme", next);
  } catch (error) {
    // storage can be unavailable; the toggle still works for this session
  }
  paintTheme(next);
});

try {
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", (event) => {
    if (!localStorage.getItem("dispatch-theme")) {
      paintTheme(event.matches ? "dark" : "light");
    }
  });
} catch (error) {
  // older browsers keep the boot theme
}

paintTheme(document.documentElement.dataset.theme || "dark");

$("#pause").addEventListener("click", async () => {
  if (!state.status || !state.status.running) return;
  const pause = $("#pause");
  pause.disabled = true;
  try {
    const next = !state.status.paused;
    state.status = await api("/api/pause", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paused: next }),
    });
    renderStatus();
    showError("");
  } catch (error) {
    showError(error.message);
  } finally {
    pause.disabled = false;
  }
});

$("#thread-list").addEventListener("click", (event) => {
  const row = event.target.closest("[data-thread]");
  if (row) openConversation(row.dataset.thread, row.dataset.start);
});

function laneByKey(key) {
  return (state.lanes || []).find((lane) => lane.key === key) || null;
}

function renderView() {
  if (state.openThread) return;
  const laneStrip = document.querySelector(".lanes");
  if (laneStrip) laneStrip.hidden = state.view !== "board";
  $("#viewbar").hidden = false;
  $("#board").hidden = state.view !== "board";
  $("#lane-settings").hidden = state.view !== "lanes";
  $("#persona-settings").hidden = state.view !== "personas";
  document.querySelectorAll(".viewtab").forEach((tab) => {
    tab.setAttribute("aria-pressed", String(tab.dataset.view === state.view));
  });
}

function switchView(view) {
  state.returnScroll = null;
  state.returnFocus = null;
  if (view !== "board") {
    state.goalEdit = null;
    state.goalDrafts = {};
  }
  state.view = view;
  if (view === "lanes") {
    const choices = state.lanes.filter((lane) => lane.key !== "group" && lane.key !== "other");
    if (state.lane && choices.some((lane) => lane.key === state.lane)) {
      state.settingsLane = state.lane;
    } else if (!state.settingsLane || !choices.some((lane) => lane.key === state.settingsLane)) {
      state.settingsLane = (choices[0] || {}).key || null;
    }
    state.profileKey = null;
    renderLanes();
    renderSettings(true);
  } else if (view === "personas") {
    if (!state.personaLoaded) {
      loadPersonas();
    } else {
      renderPersonaList();
      renderPersonaDetail(true);
      renderVoice();
    }
  }
  renderView();
  syncUrl();
  window.scrollTo(0, 0);
}

async function setLaneEnabled(laneKey, enabled, button = null) {
  if (button) button.disabled = true;
  try {
    const data = await api("/api/lane", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lane: laneKey, enabled }),
    });
    if (state.status) state.status.reply_lanes = data.reply_lanes;
    state.lanes = state.lanes.map((lane) =>
      lane.key === laneKey ? { ...lane, replies: enabled } : lane
    );
    state.goalsKey = null;
    renderStatus();
    renderLanes();
    renderGoals();
    if (state.view === "lanes" && state.settingsLane === laneKey) {
      const lane = laneByKey(laneKey);
      const sw = $("#profile-switch");
      sw.setAttribute("aria-checked", String(enabled));
      sw.textContent = enabled ? "arm" : "off";
      $("#profile-status").textContent = `${lane && lane.onboarded ? "lane saved · " : ""}${enabled ? "lane armed" : "lane off"}`;
    }
    load();
  } catch (error) {
    showError(error.message);
  } finally {
    if (button) button.disabled = false;
  }
}

function renderTagPreview(field, value) {
  const el = document.querySelector(`.tag-preview[data-preview="${field}"]`);
  if (!el) return;
  const tags = (value || "").split(",").map((part) => part.trim()).filter(Boolean);
  el.innerHTML = tags.map((tag) => `<span class="tag">${esc(tag)}</span>`).join("");
}

function renderQuestions(questions) {
  state.scanQuestions = questions || [];
  const box = $("#scan-questions");
  box.hidden = !state.scanQuestions.length;
  $("#scan-question-list").innerHTML = state.scanQuestions.map((question, index) => `<label class="scan-question">
    <span>${esc(question)}</span>
    <input data-q="${index}" placeholder="your answer" autocomplete="off">
  </label>`).join("");
}


function personaByKey(key) {
  return (state.personas || []).find((item) => item.key === key) || null;
}

function slugify(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

function statChips(stats) {
  if (!stats || !stats.messages) return "";
  return [
    `${stats.messages} messages`,
    `${stats.words_median} word median`,
    `${stats.under6}% under 6`,
    `${stats.lowercase_start}% lowercase`,
    `${stats.question}% questions`,
    `${stats.emoji}% emoji`,
  ].map((text) => `<span class="stat-chip">${esc(text)}</span>`).join("");
}

function renderSampleLines(target, lines, limit = 18) {
  const box = document.querySelector(target);
  if (!box) return;
  const picked = (lines || []).filter(Boolean).slice(0, limit);
  box.innerHTML = picked.length
    ? picked.map((line) => `<p class="sample-line">${esc(line)}</p>`).join("")
    : '<p class="empty">No samples.</p>';
}

function sourceText(item) {
  if (!item || item.kind === "self") return "the original voice";
  if (item.source === "export") return "Discord";
  if (item.source === "thread") return "thread";
  if (item.source === "text") return "pasted";
  return "built by hand";
}

function renderVoice() {
  const active = state.personaActive || { name: "Ahsan", kind: "self", key: "ahsan" };
  $("#voice-name").textContent = active.name;
  $("#voice-meta").textContent = active.kind === "self"
    ? "the original voice"
    : `${(active.stats && active.stats.messages) || 0} messages · ${sourceText(active)}`;
  const reset = $("#voice-default");
  reset.hidden = active.kind === "self";
  reset.disabled = false;
  reset.textContent = "back to Ahsan";
}

function renderPersonaList() {
  const list = $("#persona-list");
  if (!state.personas.length) {
    list.innerHTML = '<p class="empty">No voices yet.</p>';
    return;
  }
  list.innerHTML = state.personas.map((item) => {
    const count = item.kind === "self"
      ? "default voice"
      : `${(item.stats && item.stats.messages) || 0} msgs · ${sourceText(item)}`;
    return `<button class="persona-row" type="button" data-persona="${esc(item.key)}" aria-pressed="${item.key === state.personaKey}">
      ${avatarMarkup(item.name, "avatar-sm")}
      <span class="persona-row-main">
        <span class="persona-row-name">${esc(item.name)}</span>
        <span class="persona-row-meta">${esc(count)}</span>
      </span>
      ${item.active ? '<span class="persona-badge">active</span>' : ""}
    </button>`;
  }).join("");
}

function renderPersonaDetail(force = false) {
  const active = document.activeElement;
  if (
    force
    && active
    && (active.tagName === "INPUT" || active.tagName === "TEXTAREA")
    && $("#persona-form").contains(active)
  ) {
    force = false;
  }
  let item = personaByKey(state.personaKey);
  if (!item) item = state.personaActive || state.personas[0] || null;
  state.personaKey = item ? item.key : null;
  const form = $("#persona-form");
  const note = $("#persona-self-note");
  if (!item) {
    $("#persona-name").textContent = "—";
    $("#persona-meta").textContent = "Pick a voice.";
    form.hidden = true;
    note.hidden = true;
    $("#persona-stats").innerHTML = "";
    renderSampleLines("#persona-samples", []);
    $("#persona-active").disabled = true;
    $("#persona-delete").hidden = true;
    return;
  }
  $("#persona-name").textContent = item.name;
  $("#persona-meta").textContent = item.kind === "self"
    ? "default voice · Ahsan"
    : `${(item.stats && item.stats.messages) || 0} messages · ${sourceText(item)}`;
  $("#persona-active").disabled = Boolean(item.active);
  $("#persona-active").textContent = item.active ? "in use" : "use this voice";
  $("#persona-delete").hidden = item.kind === "self";
  $("#persona-stats").innerHTML = statChips(item.stats);
  $("#persona-stats").hidden = !item.stats || !item.stats.messages;
  renderSampleLines("#persona-samples", item.samples || []);
  note.hidden = item.kind !== "self";
  $("#persona-samples-block").hidden = item.kind === "self";
  $("#persona-test-block").hidden = item.kind === "self";
  $("#persona-test-lines").hidden = true;
  $("#persona-test-lines").innerHTML = "";
  form.hidden = item.kind === "self";
  if (item.kind === "self") return;
  if (state.profileKey === `persona:${item.key}` && !force) return;
  state.profileKey = `persona:${item.key}`;
  form.elements.name.value = item.name || "";
  form.elements.source.value = item.source_ref || item.source || "";
  form.elements.card.value = item.card || "";
  form.elements.tone.value = item.tone || "";
  form.elements.avoid.value = item.avoid || "";
  form.elements.traits.value = item.traits || "";
  form.elements.interests.value = item.interests || "";
  form.elements.keywords.value = item.keywords || "";
  form.elements.notes.value = item.notes || "";
  renderTagPreview("persona-traits", item.traits || "");
  renderTagPreview("persona-interests", item.interests || "");
  renderTagPreview("persona-keywords", item.keywords || "");
  $("#persona-message").textContent = "";
}

async function loadPersonas() {
  try {
    const data = await api("/api/personas");
    state.personas = data.items || [];
    state.personaActive = data.active || state.personas[0] || null;
    state.personaSources = data.sources || [];
    state.personaLoaded = true;
    if (!state.personaKey && state.personaActive) state.personaKey = state.personaActive.key;
    if (!personaByKey(state.personaKey)) {
      state.personaKey = state.personaActive ? state.personaActive.key : (state.personas[0] || {}).key || null;
    }
    renderVoice();
    renderPersonaList();
    renderPersonaDetail(true);
    renderCloneSources();
    if (state.status && state.personaActive) {
      state.status.persona = {
        key: state.personaActive.key,
        name: state.personaActive.name,
        kind: state.personaActive.kind,
      };
      renderStatus();
    }
    syncUrl(false);
  } catch (error) {
    showError(error.message);
  }
}

async function activatePersona(key, button = null) {
  if (!key) return;
  if (button) button.disabled = true;
  try {
    const data = await api("/api/personas/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key }),
    });
    state.personas = data.items || state.personas;
    state.personaActive = data.active || null;
    if (state.status && state.personaActive) {
      state.status.persona = {
        key: state.personaActive.key,
        name: state.personaActive.name,
        kind: state.personaActive.kind,
      };
    }
    renderVoice();
    renderPersonaList();
    renderPersonaDetail(true);
    renderStatus();
  } catch (error) {
    showError(error.message);
  } finally {
    if (button) button.disabled = false;
  }
}

async function deletePersona(key) {
  const item = personaByKey(key);
  if (!item || item.kind === "self") return;
  if (!window.confirm(`Delete ${item.name}? The messages stay.`)) return;
  try {
    const data = await api("/api/personas/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key }),
    });
    state.personas = data.items || [];
    state.personaActive = data.active || null;
    state.personaKey = state.personaActive ? state.personaActive.key : null;
    state.profileKey = null;
    if (state.status && state.personaActive) {
      state.status.persona = {
        key: state.personaActive.key,
        name: state.personaActive.name,
        kind: state.personaActive.kind,
      };
      renderStatus();
    }
    renderVoice();
    renderPersonaList();
    renderPersonaDetail(true);
  } catch (error) {
    showError(error.message);
  }
}

/* clone onboarding */

function cloneSource() {
  const value = $("#clone-source").value || "";
  const index = value.indexOf(":");
  return {
    source: index > 0 ? value.slice(0, index) : "text",
    ref: index > 0 ? value.slice(index + 1) : "",
    value,
  };
}

function renderCloneSources() {
  const select = $("#clone-source");
  const current = select.value;
  let html = '<optgroup label="Discord exports">';
  for (const item of state.personaSources || []) {
    html += `<option value="export:${esc(item.ref)}" data-name="${esc(item.name)}">${esc(item.name)} · ${item.messages} messages</option>`;
  }
  html += '</optgroup><optgroup label="Live threads">';
  const seen = new Set();
  for (const thread of state.threads || []) {
    if (!thread.lane || thread.lane === "group" || thread.lane === "other") continue;
    if (seen.has(thread.lane)) continue;
    seen.add(thread.lane);
    html += `<option value="thread:${esc(thread.thread_id)}" data-name="${esc(thread.name)}">${esc(thread.name)} · ${thread.count} recent</option>`;
  }
  html += '</optgroup><option value="text:" data-name="">Paste messages</option>';
  select.innerHTML = html;
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  const picked = select.selectedOptions[0];
  const paste = $("#clone-paste");
  paste.hidden = cloneSource().source !== "text";
  const name = $("#clone-form").elements.name;
  if (!name.value && picked && picked.dataset.name) name.value = picked.dataset.name;
}

function setCloneStep(step) {
  state.cloneStep = step;
  document.querySelectorAll(".clone-step").forEach((node) => {
    node.hidden = Number(node.dataset.step) !== step;
  });
  document.querySelectorAll("#clone-steps li").forEach((node) => {
    if (Number(node.dataset.step) === step) node.setAttribute("aria-current", "step");
    else node.removeAttribute("aria-current");
  });
}

function openClone() {
  const form = $("#clone-form");
  form.hidden = false;
  $("#persona-new").hidden = true;
  form.reset();
  state.clone = null;
  state.cloneStep = 1;
  $("#clone-status").textContent = "";
  $("#clone-voice-message").textContent = "";
  $("#clone-save-status").textContent = "";
  $("#clone-stats").hidden = true;
  $("#clone-preview-lines").hidden = true;
  $("#clone-scanline").hidden = true;
  $("#clone-questions").hidden = true;
  $("#clone-question-list").innerHTML = "";
  renderCloneSources();
  setCloneStep(1);
  form.scrollIntoView({ behavior: preferredScrollBehavior(), block: "start" });
  form.elements.name.focus();
}

function closeClone() {
  $("#clone-form").hidden = true;
  $("#persona-new").hidden = false;
  $("#persona-new").focus({ preventScroll: true });
  $("#clone-status").textContent = "";
  $("#clone-save-status").textContent = "";
  state.clone = null;
}

function cloneFormValues() {
  const form = $("#clone-form");
  return {
    name: form.elements.name.value.trim(),
    text: form.elements.text.value,
    card: form.elements.card.value.trim(),
    traits: form.elements.traits.value.trim(),
    interests: form.elements.interests.value.trim(),
    keywords: form.elements.keywords.value.trim(),
    tone: form.elements.tone.value.trim(),
    avoid: form.elements.avoid.value.trim(),
  };
}

function renderCloneQuestions(questions) {
  const box = $("#clone-questions");
  const list = $("#clone-question-list");
  const rows = (questions || []).filter(Boolean).slice(0, 4);
  box.hidden = !rows.length;
  list.innerHTML = rows.map((question, index) => `<label class="scan-question">
    <span>${esc(question)}</span>
    <input data-q="${index}" placeholder="your answer" autocomplete="off">
  </label>`).join("");
}

function fillClone(result) {
  const form = $("#clone-form");
  form.elements.name.value = result.name || form.elements.name.value;
  form.elements.card.value = result.card || "";
  form.elements.tone.value = result.tone || "";
  form.elements.avoid.value = result.avoid || "";
  form.elements.traits.value = (result.traits || []).join(", ");
  form.elements.interests.value = (result.interests || []).join(", ");
  form.elements.keywords.value = (result.keywords || []).join(", ");
  renderTagPreview("clone-traits", form.elements.traits.value);
  renderTagPreview("clone-interests", form.elements.interests.value);
  renderTagPreview("clone-keywords", form.elements.keywords.value);
  $("#clone-stats").innerHTML = statChips(result.stats);
  $("#clone-stats").hidden = !result.stats;
  renderCloneQuestions(result.questions || []);
  renderSampleLines("#clone-samples", result.samples || [], 20);
}

async function scanClone() {
  const started = cloneSource();
  const values = cloneFormValues();
  if (!values.name) {
    $("#clone-status").textContent = "Name the voice first.";
    $("#clone-form").elements.name.focus();
    return;
  }
  const button = $("#clone-scan");
  const status = $("#clone-status");
  const scanline = $("#clone-scanline");
  button.disabled = true;
  button.textContent = "reading…";
  status.textContent = "";
  $("#clone-save-status").textContent = "";
  scanline.hidden = false;
  try {
    const scan = await api("/api/personas/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...started, name: values.name, text: values.text }),
    });
    state.clone = { ...scan };
    $("#clone-stats").innerHTML = statChips(scan.stats);
    $("#clone-stats").hidden = false;
    renderSampleLines("#clone-samples", scan.samples || [], 20);
    status.textContent = `read ${scan.messages} messages · drafting the voice card…`;
    button.textContent = "drafting…";
    const draft = await api("/api/personas/draft", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...started, name: values.name, text: values.text }),
    });
    state.clone = { ...scan, ...draft };
    fillClone(state.clone);
    setCloneStep(2);
    status.textContent = `read ${scan.messages} messages · card drafted`;
  } catch (error) {
    status.textContent = error.message;
    if (state.clone) {
      fillClone(state.clone);
      setCloneStep(2);
    }
  } finally {
    button.disabled = false;
    button.textContent = "scan + draft";
    scanline.hidden = true;
  }
}

async function previewClone() {
  const values = cloneFormValues();
  const message = $("#clone-test-text").value.trim();
  const box = $("#clone-preview-lines");
  const button = $("#clone-preview");
  if (!message) {
    box.hidden = false;
    box.innerHTML = '<p class="empty">Write something first.</p>';
    return;
  }
  button.disabled = true;
  button.textContent = "writing…";
  box.hidden = false;
  box.innerHTML = '<p class="empty">thinking…</p>';
  try {
    const data = await api("/api/personas/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...values,
        stats: (state.clone && state.clone.stats) || {},
        samples: (state.clone && state.clone.samples) || [],
        message,
        recipient: "you",
      }),
    });
    const lines = data.lines || [];
    box.innerHTML = lines.length
      ? `<p class="clone-preview-label">${esc(values.name)} would say</p>` +
        lines.map((line) => `<p class="clone-line">${esc(line)}</p>`).join("")
      : '<p class="empty">No reply. It read that as a closed thread.</p>';
  } catch (error) {
    box.innerHTML = `<p class="empty">${esc(error.message)}</p>`;
  } finally {
    button.disabled = false;
    button.textContent = "test reply";
  }
}

async function saveClone(event) {
  event.preventDefault();
  const values = cloneFormValues();
  const status = $("#clone-save-status");
  const button = $("#clone-form").querySelector('button[type="submit"]');
  if (!values.name) {
    status.textContent = "Name required.";
    return;
  }
  if (!values.card) {
    status.textContent = "The voice card is empty.";
    return;
  }
  button.disabled = true;
  status.textContent = "saving…";
  const existing = personaByKey(slugify(values.name));
  const answers = [...document.querySelectorAll("#clone-question-list input")]
    .map((input, index) => {
      const answer = input.value.trim();
      const question = (state.clone && state.clone.questions && state.clone.questions[index]) || "";
      return answer ? `Q: ${question}\nA: ${answer}` : "";
    })
    .filter(Boolean);
  try {
    const payload = {
      key: existing && existing.kind !== "self" ? existing.key : "",
      name: values.name,
      card: values.card,
      traits: values.traits,
      interests: values.interests,
      keywords: values.keywords,
      tone: values.tone,
      avoid: values.avoid,
      source: (state.clone && state.clone.source) || cloneSource().source,
      ref: (state.clone && state.clone.ref) || cloneSource().ref,
      stats: (state.clone && state.clone.stats) || {},
      samples: (state.clone && state.clone.samples) || [],
      activate: $("#clone-activate").checked,
    };
    if (answers.length) payload.notes = answers.join("\n\n");
    const data = await api("/api/personas/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.personas = data.items || state.personas;
    state.personaActive = data.active || state.personaActive;
    state.personaKey = data.item ? data.item.key : state.personaKey;
    if (state.status && state.personaActive) {
      state.status.persona = {
        key: state.personaActive.key,
        name: state.personaActive.name,
        kind: state.personaActive.kind,
      };
    }
    closeClone();
    renderVoice();
    renderPersonaList();
    renderPersonaDetail(true);
    renderStatus();
    switchView("personas");
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

$("#thread-clear").addEventListener("click", async () => {
  const button = $("#thread-clear");
  if (!window.confirm("Clear the pauses in this view? The AI can answer in those threads again.")) {
    return;
  }
  button.disabled = true;
  try {
    const data = await api("/api/threads/resume", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lane: state.lane || "" }),
    });
    state.threads = data.items || state.threads;
    await load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
});

$("#voice-pill").addEventListener("click", () => switchView("personas"));
$("#voice-banner").addEventListener("click", () => switchView("personas"));
$("#voice-default").addEventListener("click", () => activatePersona("ahsan", $("#voice-default")));
$("#persona-new").addEventListener("click", openClone);
$("#clone-cancel").addEventListener("click", closeClone);
$("#clone-source").addEventListener("change", () => {
  const picked = $("#clone-source").selectedOptions[0];
  const name = $("#clone-form").elements.name;
  if (picked && picked.dataset.name) name.value = picked.dataset.name;
  $("#clone-paste").hidden = cloneSource().source !== "text";
});
$("#clone-scan").addEventListener("click", scanClone);
$("#clone-back").addEventListener("click", () => setCloneStep(1));
$("#clone-to-test").addEventListener("click", () => {
  setCloneStep(3);
  $("#clone-test-text").focus();
});
$("#clone-preview").addEventListener("click", previewClone);
$("#clone-test-text").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    previewClone();
  }
});
$("#clone-form").addEventListener("submit", (event) => {
  if (state.cloneStep !== 3) {
    event.preventDefault();
    return;
  }
  saveClone(event);
});

$("#persona-list").addEventListener("click", (event) => {
  const row = event.target.closest("[data-persona]");
  if (!row) return;
  state.personaKey = row.dataset.persona;
  renderPersonaList();
  renderPersonaDetail(true);
  syncUrl();
  focusSelector(`#persona-list .persona-row[data-persona="${CSS.escape(state.personaKey)}"]`);
});
$("#persona-active").addEventListener("click", () => activatePersona(state.personaKey, $("#persona-active")));
$("#persona-test").addEventListener("click", async () => {
  const item = personaByKey(state.personaKey);
  if (!item) return;
  const form = $("#persona-form");
  const message = $("#persona-test-text").value.trim();
  const box = $("#persona-test-lines");
  const button = $("#persona-test");
  if (!message) {
    box.hidden = false;
    box.innerHTML = '<p class="empty">Write something first.</p>';
    return;
  }
  button.disabled = true;
  button.textContent = "writing…";
  box.hidden = false;
  box.innerHTML = '<p class="empty">thinking…</p>';
  try {
    const data = await api("/api/personas/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: form.elements.name.value.trim() || item.name,
        card: form.elements.card.value.trim(),
        tone: form.elements.tone.value.trim(),
        avoid: form.elements.avoid.value.trim(),
        traits: form.elements.traits.value.trim(),
        interests: form.elements.interests.value.trim(),
        keywords: form.elements.keywords.value.trim(),
        stats: item.stats || {},
        samples: item.samples || [],
        message,
        recipient: "you",
      }),
    });
    const lines = data.lines || [];
    box.innerHTML = lines.length
      ? `<p class="clone-preview-label">${esc(item.name)} would say</p>` +
        lines.map((line) => `<p class="clone-line">${esc(line)}</p>`).join("")
      : '<p class="empty">No reply. It read that as a closed thread.</p>';
  } catch (error) {
    box.innerHTML = `<p class="empty">${esc(error.message)}</p>`;
  } finally {
    button.disabled = false;
    button.textContent = "test reply";
  }
});
$("#persona-test-text").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    $("#persona-test").click();
  }
});
$("#persona-delete").addEventListener("click", () => deletePersona(state.personaKey));
$("#persona-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const item = personaByKey(state.personaKey);
  if (!item || item.kind === "self") return;
  const form = event.target;
  const button = form.querySelector('button[type="submit"]');
  const message = $("#persona-message");
  const payload = { key: item.key };
  for (const field of ["name", "card", "tone", "avoid", "traits", "interests", "keywords", "notes"]) {
    payload[field] = form.elements[field].value.trim();
  }
  button.disabled = true;
  message.textContent = "saving…";
  try {
    const data = await api("/api/personas/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.personas = data.items || state.personas;
    state.personaActive = data.active || state.personaActive;
    state.profileKey = null;
    if (state.status && state.personaActive) {
      state.status.persona = {
        key: state.personaActive.key,
        name: state.personaActive.name,
        kind: state.personaActive.kind,
      };
      renderStatus();
    }
    renderVoice();
    renderPersonaList();
    renderPersonaDetail(true);
    $("#persona-message").textContent = "saved";
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

[["clone-traits", "clone-form", "traits"], ["clone-interests", "clone-form", "interests"],
 ["clone-keywords", "clone-form", "keywords"], ["persona-traits", "persona-form", "traits"],
 ["persona-interests", "persona-form", "interests"], ["persona-keywords", "persona-form", "keywords"]]
  .forEach(([preview, formId, field]) => {
    const input = document.querySelector(`#${formId} input[name="${field}"]`);
    if (input) input.addEventListener("input", () => renderTagPreview(preview, input.value));
  });

function renderSettings(force = false) {
  const picker = $("#settings-lane");
  const choices = state.lanes.filter(
    (item) => item.key && item.key !== "group" && item.key !== "other"
  );
  if (choices.length && !choices.some((item) => item.key === state.settingsLane)) {
    state.settingsLane = choices[0].key;
  }
  if (picker) {
    if (picker.options.length !== choices.length) {
      picker.innerHTML = choices
        .map((item) => `<option value="${esc(item.key)}"${item.key === state.settingsLane ? " selected" : ""}>${esc(item.name)}</option>`)
        .join("");
    } else {
      picker.value = state.settingsLane || "";
    }
  }
  const lane = laneByKey(state.settingsLane);
  const form = $("#profile-form");
  if (!lane) {
    $("#profile-name").textContent = "—";
    $("#profile-status").textContent = "Pick a lane.";
    form.hidden = true;
    return;
  }
  form.hidden = false;
  if (state.profileKey === lane.key && !force) return;
  state.profileKey = lane.key;
  $("#profile-name").textContent = lane.name;
  $("#profile-status").textContent = `${lane.onboarded ? "lane saved · " : ""}${lane.replies ? "lane armed" : "lane off"}`;
  const sw = $("#profile-switch");
  sw.setAttribute("aria-checked", String(Boolean(lane.replies)));
  sw.textContent = lane.replies ? "arm" : "off";
  for (const field of ["name", "aliases", "tone", "avoid", "traits", "interests", "keywords", "card", "notes"]) {
    form.elements[field].value = lane[field] || "";
  }
  for (const field of ["traits", "interests", "keywords"]) {
    renderTagPreview(field, form.elements[field].value);
  }
  $("#profile-message").textContent = "";
  $("#scan-questions").hidden = true;
  state.scanQuestions = [];
  $("#profile-scanline").hidden = true;
}

async function scanLane(threadId, name) {
  const button = $("#profile-scan");
  const line = $("#profile-scanline");
  const message = $("#profile-message");
  if (!threadId) {
    message.textContent = "no thread to scan";
    return;
  }
  button.disabled = true;
  button.textContent = "scanning…";
  line.hidden = false;
  message.textContent = "";
  try {
    const result = await api("/api/lane/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ thread_id: threadId, name }),
    });
    const form = $("#profile-form");
    for (const field of ["traits", "interests", "keywords"]) {
      const current = form.elements[field].value.split(",").map((part) => part.trim()).filter(Boolean);
      const merged = [...new Set([...current, ...(result[field] || [])])];
      form.elements[field].value = merged.join(", ");
      renderTagPreview(field, form.elements[field].value);
    }
    if (result.tone) form.elements.tone.value = result.tone;
    if (result.avoid) form.elements.avoid.value = result.avoid;
    renderQuestions(result.questions || []);
    message.textContent = `read ${result.messages} messages · ${result.interests.length} interests`;
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
    button.textContent = "scan thread";
    line.hidden = true;
  }
}

function renderOnboardThreads() {
  const select = $("#onboard-thread");
  const current = select.value;
  const options = ['<option value="">new name</option>'];
  for (const thread of state.threads || []) {
    if (thread.bucket === "group" || thread.lane) continue;
    options.push(`<option value="${esc(thread.thread_id)}">${esc(thread.name)} · ${thread.count}</option>`);
  }
  select.innerHTML = options.join("");
  if ([...select.options].some((option) => option.value === current)) {
    select.value = current;
  }
}

function openOnboard() {
  const form = $("#onboard-form");
  form.hidden = false;
  $("#onboard-toggle").hidden = true;
  $("#onboard-status").textContent = "";
  renderOnboardThreads();
  form.querySelector('input[name="name"]').focus();
  form.scrollIntoView({ behavior: preferredScrollBehavior(), block: "center" });
}

$("#viewbar").addEventListener("click", (event) => {
  const tab = event.target.closest("[data-view]");
  if (tab) switchView(tab.dataset.view);
});

$("#lane-add-shortcut").addEventListener("click", () => {
  switchView("lanes");
  openOnboard();
});
$("#settings-lane").addEventListener("change", (event) => {
  state.settingsLane = event.target.value;
  state.profileKey = null;
  renderSettings(true);
  syncUrl();
});
$("#onboard-toggle").addEventListener("click", openOnboard);
$("#onboard-cancel").addEventListener("click", () => {
  $("#onboard-form").hidden = true;
  $("#onboard-form").reset();
  $("#onboard-status").textContent = "";
  $("#onboard-toggle").hidden = false;
  $("#onboard-toggle").focus({ preventScroll: true });
});
$("#onboard-thread").addEventListener("change", (event) => {
  const thread = (state.threads || []).find((item) => item.thread_id === event.target.value);
  if (!thread) return;
  const form = $("#onboard-form");
  form.elements.name.value = thread.name;
  form.elements.aliases.value = thread.name;
  form.elements.key.value = "";
});

$("#onboard-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const button = form.querySelector('button[type="submit"]');
  const status = $("#onboard-status");
  const threadId = $("#onboard-thread").value;
  const payload = Object.fromEntries(new FormData(form));
  button.disabled = true;
  status.textContent = "creating…";
  try {
    const result = await api("/api/lane/new", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const item = result.item;
    state.lanes.push({ ...item, replies: false, count: 0, sent: 0, skipped: 0, held: 0, last: null });
    state.settingsLane = item.key;
    state.profileKey = null;
    form.hidden = true;
    form.reset();
    $("#onboard-toggle").hidden = false;
    renderLanes();
    renderSettings(true);
    syncUrl();
    await load();
    if (threadId) {
      await scanLane(threadId, item.name);
    } else {
      $("#profile-message").textContent = "Lane added. Add a style card or scan later.";
    }
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

$("#profile-scan").addEventListener("click", () => {
  const lane = laneByKey(state.settingsLane);
  if (!lane) return;
  const thread = currentLaneThread(lane.key);
  scanLane(thread ? thread.thread_id : "", lane.name);
});

$("#profile-switch").addEventListener("click", () => {
  const lane = laneByKey(state.settingsLane);
  if (!lane) return;
  setLaneEnabled(lane.key, !lane.replies, $("#profile-switch"));
});

$("#profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const lane = laneByKey(state.settingsLane);
  if (!lane) return;
  const form = event.target;
  const button = form.querySelector('button[type="submit"]');
  const message = $("#profile-message");
  const payload = { lane: lane.key, onboarded: true };
  for (const field of ["name", "aliases", "tone", "avoid", "traits", "interests", "keywords", "card", "notes"]) {
    payload[field] = form.elements[field].value.trim();
  }
  const answers = [...document.querySelectorAll("#scan-question-list input")]
    .map((input, index) => {
      const answer = input.value.trim();
      return answer ? `Q: ${state.scanQuestions[index]}\nA: ${answer}` : "";
    })
    .filter(Boolean);
  if (answers.length) {
    payload.notes = [payload.notes, ...answers].join("\n\n").trim();
  }
  button.disabled = true;
  message.textContent = "saving…";
  try {
    const data = await api("/api/lane/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.lanes = state.lanes.map((item) =>
      item.key === lane.key
        ? { ...item, ...data.item, count: item.count, replies: item.replies }
        : item
    );
    state.profileKey = null;
    state.goalsKey = null;
    renderLanes();
    renderGoals();
    renderThreads();
    renderSettings(true);
    $("#profile-message").textContent = "saved";
  } catch (error) {
    message.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

["traits", "interests", "keywords"].forEach((field) => {
  const input = document.querySelector(`#profile-form input[name="${field}"]`);
  input.addEventListener("input", () => renderTagPreview(field, input.value));
});

$("#feed").addEventListener("click", (event) => {
  const entry = event.target.closest(".entry[data-thread]");
  if (entry && entry.dataset.thread) openConversation(entry.dataset.thread, null, entry.dataset.ts);
});
$("#feed").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const entry = event.target.closest(".entry[data-thread]");
  if (!entry || !entry.dataset.thread) return;
  event.preventDefault();
  openConversation(entry.dataset.thread, null, entry.dataset.ts);
});

$("#needs-list").addEventListener("click", async (event) => {
  const done = event.target.closest("[data-handled]");
  if (done) {
    const messageId = done.dataset.handled;
    const row = done.closest(".need-row");
    const rowsBefore = [...document.querySelectorAll("#needs-list .need-row")];
    const rowIndex = row ? Math.max(0, rowsBefore.indexOf(row)) : 0;
    const threadLink = row ? row.querySelector(".need[data-thread]") : null;
    const threadId = threadLink ? threadLink.dataset.thread : "";
    done.disabled = true;
    try {
      await api("/api/needs/handled", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message_id: messageId }),
      });
      for (const list of [state.needs || [], state.items || []]) {
        const item = list.find((entry) => entry.id === messageId);
        if (item) item.skip = "handled";
      }
      renderNeeds();
      renderFeed();
      requestAnimationFrame(() => {
        const nextRows = [...document.querySelectorAll("#needs-list .need-row")];
        if (nextRows.length) {
          const nextRow = nextRows[Math.min(rowIndex, nextRows.length - 1)];
          const target = nextRow ? nextRow.querySelector(".need-done") : null;
          if (target) {
            target.focus({ preventScroll: true });
            return;
          }
        }
        const threadRow = threadId
          ? document.querySelector(`#thread-list .thread[data-thread="${CSS.escape(threadId)}"]`)
          : null;
        const fallback = threadRow
          || document.querySelector("#thread-list .thread")
          || $("#needs-more");
        if (fallback && !fallback.hidden) fallback.focus({ preventScroll: true });
      });
    } catch (error) {
      showError(error.message);
    }
    return;
  }
  const row = event.target.closest("[data-thread]");
  if (row) openConversation(row.dataset.thread, null, row.dataset.ts);
});

$("#conv-body").addEventListener("click", (event) => {
  const toggle = event.target.closest(".msg-skip-toggle");
  if (!toggle) return;
  const note = document.getElementById(toggle.getAttribute("aria-controls"));
  if (!note) return;
  const open = toggle.getAttribute("aria-expanded") !== "true";
  toggle.setAttribute("aria-expanded", String(open));
  note.hidden = !open;
});

$("#conv-back").addEventListener("click", () => {
  if (state.threadFromApp) {
    state.threadFromApp = false;
    history.back();
    return;
  }
  closeConversation(true, false);
});

$("#conv-stop").addEventListener("click", async () => {
  const conv = state.conversation;
  if (!conv) return;
  const button = $("#conv-stop");
  button.disabled = true;
  try {
    const next = !conv.paused;
    await api("/api/thread", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ thread_id: conv.thread_id, paused: next }),
    });
    conv.paused = next;
    conv.active = next ? false : conv.active;
    state.convKey = null;
    renderConversation();
    load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
});

$("#conv-takeover").addEventListener("click", async () => {
  const conv = state.conversation;
  if (!conv) return;
  const button = $("#conv-takeover");
  button.disabled = true;
  try {
    const data = await api("/api/thread", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ thread_id: conv.thread_id, ai: true }),
    });
    conv.ai = data.ai;
    state.convKey = null;
    renderConversation();
    load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
});

$("#conv-ai").addEventListener("click", async () => {
  const conv = state.conversation;
  if (!conv) return;
  const button = $("#conv-ai");
  button.disabled = true;
  try {
    const data = await api("/api/thread", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ thread_id: conv.thread_id, ai: true, paused: false }),
    });
    conv.ai = data.ai;
    conv.paused = data.paused;
    state.convKey = null;
    renderConversation();
    load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
});

function goalError(form, message) {
  let note = form.querySelector(".goal-row-note");
  if (!note) {
    note = document.createElement("p");
    note.className = "goal-row-note";
    form.append(note);
  }
  note.textContent = message;
}

$("#goal-list").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target.closest("form[data-lane]");
  if (!form) return;
  const input = form.querySelector("input");
  const goal = input.value.trim();
  const adviceInput = form.querySelector('input[name="advice"]');
  const advice = adviceInput ? adviceInput.value.trim() : "";
  const threadId = form.dataset.thread;
  const start = form.dataset.start;
  if (!goal || !threadId) return;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "setting…";
  try {
    const data = await api("/api/proactive/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        thread_id: threadId,
        start,
        goal,
        advice,
        mode: "watch",
        force: true,
        queue: true,
      }),
    });
    if (data.standing) {
      state.standingItems = (state.standingItems || []).filter(
        (g) => g.thread_id !== threadId
      );
      state.standingItems.push(data.standing);
    }
    if (data.note) {
      goalError(form, data.note);
      return;
    }
    delete state.goalDrafts[form.dataset.lane];
    state.proactive = data.item || null;
    await openConversation(threadId, start);
  } catch (error) {
    goalError(form, error.message);
  } finally {
    button.disabled = false;
    button.textContent = button.dataset.label || "set goal";
  }
});

$("#goal-list").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.target.name !== "advice") return;
  event.preventDefault();
  const form = event.target.closest("form[data-lane]");
  const save = form ? form.querySelector("[data-advice-save]") : null;
  if (save) save.click();
});

$("#goal-list").addEventListener("input", (event) => {
  const input = event.target.closest('form.goal-editor input[id^="goal-"]');
  if (!input) return;
  const form = input.closest("form[data-lane]");
  if (form) state.goalDrafts[form.dataset.lane] = input.value;
});

function closeGoalEditor() {
  const key = state.goalEdit;
  if (!key) return;
  const active = document.activeElement;
  if (
    active
    && (active.tagName === "INPUT" || active.tagName === "TEXTAREA")
    && $("#goal-list").contains(active)
  ) {
    active.blur();
  }
  delete state.goalDrafts[key];
  state.goalEdit = null;
  state.goalsKey = null;
  renderGoals();
  const row = document.querySelector(`#goal-list .goal-row[data-lane="${CSS.escape(key)}"] .goal-line`);
  if (row) row.focus({ preventScroll: true });
}

$("#goal-list").addEventListener("click", async (event) => {
  const close = event.target.closest("[data-close-editor]");
  if (close) {
    closeGoalEditor();
    return;
  }
  const edit = event.target.closest("[data-edit]");
  if (edit) {
    const key = edit.dataset.edit;
    if (state.goalEdit === key) {
      closeGoalEditor();
      return;
    }
    state.goalEdit = key;
    state.goalsKey = null;
    renderGoals();
    window.setTimeout(() => {
      const input = document.querySelector(`#goal-list form[data-lane="${state.goalEdit}"] input`);
      if (input) input.focus();
    }, 0);
    return;
  }
  const open = event.target.closest("[data-open]");
  if (open) {
    openConversation(open.dataset.open, open.dataset.start);
    return;
  }
  const draft = event.target.closest("[data-draft]");
  if (draft) {
    const form = draft.closest("form[data-lane]");
    if (!form) return;
    const input = form.querySelector("input");
    const threadId = form.dataset.thread;
    const start = form.dataset.start;
    const goal = input.value.trim();
    if (!goal || !threadId) return;
    draft.disabled = true;
    draft.textContent = "drafting…";
    try {
      const data = await api("/api/proactive/plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          thread_id: threadId,
          start,
          goal,
          mode: "watch",
          force: true,
        }),
      });
      if (data.standing) {
        state.standingItems = (state.standingItems || []).filter(
          (g) => g.thread_id !== threadId
        );
        state.standingItems.push(data.standing);
      }
      state.proactive = data.item || null;
      await openConversation(threadId, start);
    } catch (error) {
      goalError(form, error.message);
    } finally {
      draft.disabled = false;
      draft.textContent = "new opener";
    }
    return;
  }
  const saveAdvice = event.target.closest("[data-advice-save]");
  if (saveAdvice) {
    const form = saveAdvice.closest("form[data-lane]");
    if (!form) return;
    const input = form.querySelector('input[name="advice"]');
    const text = input ? input.value.trim() : "";
    if (!text) return;
    saveAdvice.disabled = true;
    try {
      const data = await api("/api/advice", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          lane: form.dataset.lane,
          thread_id: form.dataset.thread,
          text,
        }),
      });
      state.advice = data.items || state.advice;
      state.goalsKey = null;
      renderGoals();
    } catch (error) {
      goalError(form, error.message);
    } finally {
      saveAdvice.disabled = false;
    }
    return;
  }
  const removeAdvice = event.target.closest("[data-remove-advice]");
  if (removeAdvice) {
    removeAdvice.disabled = true;
    try {
      const data = await api("/api/advice/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: Number(removeAdvice.dataset.removeAdvice) }),
      });
      state.advice = data.items || state.advice;
      state.goalsKey = null;
      renderGoals();
    } catch (error) {
      showError(error.message);
    }
    return;
  }
  const done = event.target.closest("[data-done]");
  if (done) {
    const form = done.closest("form[data-lane]");
    if (!form) return;
    const laneKey = form.dataset.lane;
    done.disabled = true;
    try {
      const data = await api("/api/standing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ thread_id: form.dataset.thread, done: true }),
      });
      state.standingItems = (state.standingItems || []).filter(
        (goal) => goal.thread_id !== form.dataset.thread
      );
      state.goalDrafts[laneKey] = "";
      state.goalsKey = null;
      renderGoals();
      renderLanes();
      focusSelector(`#goal-list .goal-row[data-lane="${CSS.escape(laneKey)}"] .goal-line`);
    } catch (error) {
      goalError(form, error.message);
    } finally {
      done.disabled = false;
    }
    return;
  }
  const button = event.target.closest("[data-clear]");
  if (!button) return;
  const form = button.closest("form[data-lane]");
  if (!form) return;
  const threadId = form.dataset.thread;
  const laneKey = form.dataset.lane;
  button.disabled = true;
  try {
    await api("/api/standing", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ thread_id: threadId, delete: true }),
    });
    state.standingItems = (state.standingItems || []).filter(
      (g) => g.thread_id !== threadId
    );
    state.goalDrafts[laneKey] = "";
    renderGoals();
    renderLanes();
    focusSelector(`#goal-list .goal-row[data-lane="${CSS.escape(laneKey)}"] .goal-line`);
  } catch (error) {
    goalError(form, error.message);
  } finally {
    button.disabled = false;
  }
});

$("#show-old").addEventListener("click", () => {
  state.showStale = !state.showStale;
  renderThreads();
});

function goHome(keepLane = false) {
  state.returnScroll = null;
  state.returnFocus = null;
  state.goalDrafts = {};
  state.view = "board";
  if (!keepLane) state.lane = "";
  state.personaKey = null;
  state.goalEdit = null;
  state.kind = "";
  state.q = "";
  state.feedLimit = 40;
  closeConversation(false, false);
  paintFilters();
  $("#decisions").open = false;
  renderView();
  syncUrl(false);
  renderAll();
  load();
  window.scrollTo(0, 0);
}

$("#home").addEventListener("click", () => goHome());

$("#conv-goal").addEventListener("click", () => {
  const lane = state.conversation ? state.conversation.lane : "";
  goHome(true);
  if (!lane) return;
  state.goalEdit = lane;
  state.goalsKey = null;
  renderGoals();
  window.setTimeout(() => {
    const input = document.querySelector(`#goal-list form[data-lane="${lane}"] input`);
    if (input) {
      input.focus();
      input.scrollIntoView({ block: "center", behavior: preferredScrollBehavior() });
    }
  }, 350);
});

$("#proactive-card").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-act]");
  if (!button) return;
  const act = button.dataset.act;
  if (act === "ask") {
    state.confirmSend = true;
    state.convKey = null;
    renderConversation();
    focusProactiveAction(["send"]);
    return;
  }
  if (act === "back") {
    state.confirmSend = false;
    state.needsForce = null;
    state.convKey = null;
    renderConversation();
    focusProactiveAction(["ask"]);
    return;
  }
  const item = state.proactive;
  if (!item) return;
  button.disabled = true;
  try {
    if (act === "send" || act === "send-force" || act === "send-now") {
      const data = await api("/api/proactive/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: item.id,
          force: act === "send-force" || act === "send-now",
        }),
      });
      state.proactive = data.item;
      state.confirmSend = false;
      state.needsForce = null;
      state.convKey = null;
      renderConversation();
      focusProactiveAction(["send-now", "ask", "send-force", "back"]);
      load();
    } else if (act === "discard" || act === "cancel") {
      state.needsForce = null;
      const data = await api("/api/proactive/cancel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: item.id }),
      });
      state.proactive = data.item;
      state.confirmSend = false;
      state.convKey = null;
      renderConversation();
      focusProactiveAction([]);
    }
  } catch (error) {
    if (error.body && error.body.needs_force) {
      state.needsForce = error.body;
      state.confirmSend = false;
      state.convKey = null;
      renderConversation();
      focusProactiveAction(["send-force", "back"]);
    } else {
      showError(error.message);
    }
  } finally {
    button.disabled = false;
  }
});

$("#proactive-regen-button").addEventListener("click", async () => {
  const item = state.proactive;
  if (!item || item.status !== "draft") return;
  const advice = $("#proactive-advice").value.trim();
  const button = $("#proactive-regen-button");
  button.disabled = true;
  button.textContent = "rewriting…";
  try {
    const data = await api("/api/proactive/regenerate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: item.id,
        advice,
        remember: $("#proactive-remember").checked,
      }),
    });
    state.proactive = data.item;
    if (data.advice) state.advice = data.advice;
    $("#proactive-advice").value = "";
    $("#proactive-remember").checked = false;
    state.convKey = null;
    renderConversation();
    renderGoals();
  } catch (error) {
    const note = $("#proactive-note");
    note.hidden = false;
    note.textContent = error.message;
  } finally {
    button.disabled = false;
    button.textContent = "regenerate";
  }
});

$("#proactive-advice").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    $("#proactive-regen-button").click();
  }
});

$("#conv-hyper").addEventListener("click", async () => {
  const conv = state.conversation;
  const hyper = (conv && conv.hyper) || {};
  if (!conv) return;
  if (!hyper.enabled) {
    $("#hyper-setup").hidden = false;
    const input = $("#hyper-setup input[name='turns']");
    if (input) input.focus();
    return;
  }
  const button = $("#conv-hyper");
  button.disabled = true;
  try {
    const data = await api("/api/hyper", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ thread_id: conv.thread_id, enabled: false }),
    });
    conv.hyper = data.hyper;
    state.convKey = null;
    renderConversation();
    load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
});

$("#hyper-cancel").addEventListener("click", () => {
  $("#hyper-setup").hidden = true;
});

$("#hyper-setup").addEventListener("submit", async (event) => {
  event.preventDefault();
  const conv = state.conversation;
  if (!conv) return;
  const form = event.target;
  const button = form.querySelector('button[type="submit"]');
  const turns = Number(form.elements.turns.value) || 24;
  const minutes = Number(form.elements.minutes.value) || 30;
  const followupSeconds = Number(form.elements.followup_seconds.value) || 60;
  const maxFollowups = Number(form.elements.max_followups.value) || 6;
  button.disabled = true;
  button.textContent = "starting…";
  try {
    const data = await api("/api/hyper", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        thread_id: conv.thread_id,
        enabled: true,
        max_turns: turns,
        max_minutes: minutes,
        followup_seconds: followupSeconds,
        max_followups: maxFollowups,
      }),
    });
    conv.hyper = data.hyper;
    form.hidden = true;
    state.convKey = null;
    renderConversation();
    load();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "start";
  }
});

$("#needs-more").addEventListener("click", () => {
  state.needsAll = !state.needsAll;
  renderNeeds();
});

$("#feed-more").addEventListener("click", () => {
  state.feedLimit += 40;
  renderFeed();
});


$("#newbutton").addEventListener("click", () => {
  window.scrollTo({ top: 0, behavior: preferredScrollBehavior() });
  state.nearTop = true;
  state.items = [];
  load();
});

$("#logbox").addEventListener("toggle", async (event) => {
  if (!event.target.open) return;
  try {
    const data = await api("/api/log?lines=160");
    $("#logtail").textContent = (data.lines || []).join("\n");
    $("#logtail").scrollTop = $("#logtail").scrollHeight;
  } catch (error) {
    $("#logtail").textContent = error.message;
  }
});

window.addEventListener(
  "scroll",
  () => {
    state.nearTop = window.scrollY < 140;
    if (state.nearTop && !$("#newbar").hidden) {
      $("#newbar").hidden = true;
      load();
    }
  },
  { passive: true }
);

document.addEventListener("keydown", (event) => {
  const target = event.target;
  const typing = Boolean(
    target
    && (target.matches("input, textarea, select") || target.isContentEditable)
  );
  if (
    event.key === "/"
    && !typing
    && !event.ctrlKey
    && !event.metaKey
    && !event.altKey
    && !state.openThread
    && state.view === "board"
  ) {
    event.preventDefault();
    $("#decisions").open = true;
    const search = $("#search");
    if (search) search.focus();
    return;
  }
  if (event.key !== "Escape" || (target && target.matches("select"))) return;
  if (!$("#clone-form").hidden) {
    closeClone();
    return;
  }
  if (!$("#hyper-bar").hidden && !$("#hyper-setup").hidden) {
    $("#hyper-setup").hidden = true;
    $("#conv-hyper").focus({ preventScroll: true });
    return;
  }
  if (!$("#onboard-form").hidden) {
    $("#onboard-cancel").click();
    return;
  }
  if (state.goalEdit) closeGoalEditor();
});

window.addEventListener("popstate", () => {
  const params = new URLSearchParams(location.search);
  const thread = params.get("thread");
  const at = params.get("at");
  const lane = params.get("lane") || "";
  const view = params.get("view");
  const restoreScroll = state.returnScroll;
  if (!thread) state.returnScroll = null;
  state.view = ["board", "lanes", "personas"].includes(view) ? view : "board";
  state.goalEdit = null;
  state.goalDrafts = {};
  state.goalsKey = null;
  if (state.view === "lanes") {
    state.settingsLane = lane || null;
    state.profileKey = null;
    state.lane = "";
  } else if (state.view === "personas") {
    state.personaKey = params.get("persona") || null;
  } else {
    state.lane = lane;
    state.kind = params.get("kind") || "";
    state.q = params.get("q") || "";
  }
  if (state.view !== "board") {
    state.kind = "";
    state.q = "";
  }
  paintFilters();
  if (state.q || state.kind) $("#decisions").open = true;
  if (thread) {
    openConversation(thread, null, at, false);
    return;
  }
  closeConversation(false, false);
  renderView();
  if (state.view === "lanes") {
    renderLanes();
    renderSettings(true);
    if (state.settingsLane && params.get("lane") !== state.settingsLane) syncUrl(false);
  } else if (state.view === "personas") {
    if (!state.personaLoaded) {
      loadPersonas();
    } else {
      renderPersonaList();
      renderPersonaDetail(true);
      renderVoice();
    }
  } else {
    renderLanes();
  }
  if (restoreScroll) {
    window.scrollTo(restoreScroll.x, restoreScroll.y);
  } else {
    window.scrollTo(0, 0);
  }
  load();
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") load();
});

let pollDelay = 5000;
let pollTimer = null;
async function poll() {
  clearTimeout(pollTimer);
  const ok = await load();
  pollDelay = ok === false ? Math.min(pollDelay * 2, 30000) : 5000;
  pollTimer = setTimeout(poll, pollDelay);
}
poll();
