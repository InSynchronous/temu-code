(() => {
  "use strict";

  const TOKEN_KEY = "dispatch-agent-token";
  const THEME_KEY = "dispatch-theme";
  const LAST_CONV_KEY = "dispatch-last-conversation";
  const DRAFT_PREFIX = "dispatch-draft:";
  const POLL_MS = 2500;
  const VIEWS = ["chat", "approvals", "runs", "jobs", "tools", "memory", "automations"];
  const VIEW_LABELS = {
    chat: "Chat",
    approvals: "Approvals",
    runs: "Runs",
    jobs: "Coding jobs",
    tools: "Tools & MCP",
    memory: "Memory",
    automations: "Automations",
  };
  const ACTIVE_RUN = new Set(["queued", "running", "waiting_approval"]);
  const ACTIVE_JOB = new Set(["queued", "running"]);
  const SKIP_EVENTS = new Set([
    "agent_message",
    "message_received",
    "run_started",
    "run_done",
    "approval_requested",
    "approval_resolved",
  ]);

  const SVG = {
    plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4.3-4.3"/>',
    chat: '<path d="M4 5h16v12H8l-4 3V5Z"/><path d="M8 9h8M8 13h5"/>',
    shield: '<path d="M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6l7-3Z"/><path d="M9 12l2 2 4-4"/>',
    pulse: '<path d="M3 12h4l2-6 4 12 2-6h6"/>',
    branch: '<circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="8" r="2"/><path d="M6 8v8M18 10c0 4-4 4-12 6"/>',
    wrench: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.2-2.2Z"/>',
    book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2V5Z"/><path d="M6 17h13"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/>',
    inbox: '<path d="M4 13l2-7h12l2 7v5H4v-5Z"/><path d="M4 13h5l1 2h4l1-2h5"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
    panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="1"/>',
    send: '<path d="M4 12l16-8-6 16-3-6-7-2Z"/>',
    down: '<path d="M12 5v14M6 13l6 6 6-6"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M20 15.5A8.5 8.5 0 0 1 8.5 4 8.5 8.5 0 1 0 20 15.5Z"/>',
    command: '<path d="M9 6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6Z"/>',
    alert: '<path d="M12 3l9 16H3L12 3Z"/><path d="M12 9v4M12 17h.01"/>',
    pin: '<path d="M9 4h6l-1 6 3 3H7l3-3-1-6Z"/><path d="M12 13v7"/>',
    archive: '<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v11h14V8M10 12h4"/>',
    restore: '<path d="M4 12a8 8 0 1 1 2.3 5.7"/><path d="M4 20v-6h6"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
    edit: '<path d="M4 20h4L19 9l-4-4L4 16v4Z"/><path d="M14 6l4 4"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    refresh: '<path d="M20 11a8 8 0 1 0 2 5.3"/><path d="M20 4v7h-7"/>',
    play: '<path d="M8 5l11 7-11 7V5Z"/>',
    pause: '<rect x="7" y="5" width="3" height="14"/><rect x="14" y="5" width="3" height="14"/>',
    terminal: '<path d="M4 17l6-5-6-5M12 19h8"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/>',
    file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v5h5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    check: '<path d="M5 12l4 4L19 6"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    sparkles: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z"/>',
    tool: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.2-2.2Z"/>',
    bot: '<rect x="4" y="7" width="16" height="12" rx="2"/><path d="M12 3v4M9 12h.01M15 12h.01M9 16h6"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    image: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10" r="1.5"/><path d="M21 16l-5-5-7 8"/>',
  };

  const MAX_IMAGE_ATTACHMENTS = 4;
  const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
  const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];
  const mediaUrlCache = new Map();

  function icon(name, size = 16) {
    const body = SVG[name] || SVG.chat;
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
  }

  function hydrateIcons(root = document) {
    root.querySelectorAll("[data-icon]").forEach((node) => {
      if (!node.firstChild) node.innerHTML = icon(node.dataset.icon);
    });
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function parseDate(value) {
    if (!value) return null;
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function clock(value) {
    const d = parseDate(value);
    if (!d) return "-";
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  }

  function dateTime(value) {
    const d = parseDate(value);
    if (!d) return "-";
    return d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
  }

  function ago(value) {
    const d = parseDate(value);
    if (!d) return "-";
    const seconds = Math.max(0, Math.round((Date.now() - d.getTime()) / 1000));
    if (seconds < 40) return "just now";
    if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
    if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
    if (seconds < 86400 * 7) return `${Math.round(seconds / 86400)}d ago`;
    return d.toLocaleDateString([], { month: "short", day: "numeric" });
  }

  function dayKey(value) {
    const d = parseDate(value) || new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function dayLabel(value) {
    const d = parseDate(value) || new Date();
    const today = new Date();
    const yesterday = new Date();
    yesterday.setDate(today.getDate() - 1);
    if (dayKey(d) === dayKey(today)) return "Today";
    if (dayKey(d) === dayKey(yesterday)) return "Yesterday";
    return d.toLocaleDateString([], { month: "short", day: "numeric", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
  }

  function expiryText(value) {
    const d = parseDate(value);
    if (!d) return "";
    const ms = d.getTime() - Date.now();
    if (ms <= 0) return "expired";
    const seconds = Math.round(ms / 1000);
    if (seconds < 60) return `expires in ${seconds}s`;
    if (seconds < 3600) return `expires in ${Math.floor(seconds / 60)}m`;
    return `expires in ${Math.floor(seconds / 3600)}h`;
  }

  function duration(ms) {
    const value = Number(ms) || 0;
    if (value < 1000) return `${value}ms`;
    if (value < 60000) return `${(value / 1000).toFixed(1)}s`;
    return `${Math.floor(value / 60000)}m ${Math.round((value % 60000) / 1000)}s`;
  }

  function truncate(text, max = 120) {
    const raw = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
    return raw.length > max ? `${raw.slice(0, max - 1).trimEnd()}…` : raw;
  }

  function shortPath(path) {
    return String(path || "").replace(/^\/Users\/[^/]+/, "~");
  }

  function statusChip(status, label = null) {
    const raw = String(status || "unknown").toLowerCase();
    return `<span class="status-chip" data-status="${esc(raw)}">${esc(label || status || "unknown")}</span>`;
  }

  function riskBadge(risk) {
    const raw = String(risk || "R2").trim();
    const map = { low: "R0", medium: "R1", high: "R2", critical: "R3", r0: "R0", r1: "R1", r2: "R2", r3: "R3" };
    const code = map[raw.toLowerCase()] || raw;
    const labels = { R0: "R0 read", R1: "R1 local", R2: "R2 approve", R3: "R3 blocked" };
    return `<span class="risk-badge" data-risk="${esc(code)}">${esc(labels[code] || code)}</span>`;
  }

  function normalizeRisk(risk) {
    const raw = String(risk || "R2").trim();
    const map = { low: "R0", medium: "R1", high: "R2", critical: "R3", r0: "R0", r1: "R1", r2: "R2", r3: "R3" };
    return map[raw.toLowerCase()] || raw;
  }

  function renderInline(raw) {
    const tokens = [];
    const stash = (html) => {
      tokens.push(html);
      return `\u0000${tokens.length - 1}\u0000`;
    };
    let out = esc(raw);
    out = out.replace(/`([^`\n]+)`/g, (_, code) => stash(`<code>${code}</code>`));
    out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, url) =>
      stash(`<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`)
    );
    out = out.replace(/https?:\/\/[^\s<>"']+/g, (url) => {
      const clean = url.replace(/[.,;:!?)]+$/, "");
      const trail = url.slice(clean.length);
      return `${stash(`<a href="${clean}" target="_blank" rel="noopener noreferrer">${clean}</a>`)}${trail}`;
    });
    out = out.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,;:!?]|$)/g, "$1<em>$2</em>");
    out = out.replace(/\u0000(\d+)\u0000/g, (_, index) => tokens[Number(index)]);
    return out;
  }

  function renderTextBlock(raw) {
    const lines = String(raw || "").split("\n");
    const chunks = [];
    let paragraph = [];
    let list = null;
    const flushParagraph = () => {
      if (paragraph.length) {
        chunks.push(`<p>${paragraph.join("<br>")}</p>`);
        paragraph = [];
      }
    };
    const flushList = () => {
      if (list) {
        chunks.push(`<${list.tag}>${list.items.map((item) => `<li>${item}</li>`).join("")}</${list.tag}>`);
        list = null;
      }
    };
    for (const line of lines) {
      const heading = line.match(/^(#{1,4})\s+(.*)$/);
      const quote = line.match(/^\s*>\s?(.*)$/);
      const match = line.match(/^\s*([-*]|\d+\.)\s+(.*)$/);
      if (heading) {
        flushParagraph();
        flushList();
        const level = Math.min(4, Math.max(3, heading[1].length + 2));
        chunks.push(`<h${level}>${renderInline(heading[2])}</h${level}>`);
      } else if (quote) {
        flushParagraph();
        flushList();
        chunks.push(`<blockquote>${renderInline(quote[1])}</blockquote>`);
      } else if (match) {
        flushParagraph();
        const tag = /\d/.test(match[1]) ? "ol" : "ul";
        if (!list || list.tag !== tag) {
          flushList();
          list = { tag, items: [] };
        }
        list.items.push(renderInline(match[2]));
      } else if (!line.trim()) {
        flushParagraph();
        flushList();
      } else {
        flushList();
        paragraph.push(renderInline(line));
      }
    }
    flushParagraph();
    flushList();
    return chunks.join("");
  }

  function renderMarkdown(text) {
    const raw = String(text || "");
    const parts = [];
    const fence = /```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```/g;
    let last = 0;
    let match;
    while ((match = fence.exec(raw))) {
      if (match.index > last) parts.push(renderTextBlock(raw.slice(last, match.index)));
      const lang = match[1] || "code";
      const code = match[2].replace(/\n$/, "");
      parts.push(
        `<div class="code-block"><div class="code-head"><span>${esc(lang)}</span><button class="text-btn" type="button" data-copy-code>copy</button></div><pre><code>${esc(code)}</code></pre></div>`
      );
      last = fence.lastIndex;
    }
    if (last < raw.length) parts.push(renderTextBlock(raw.slice(last)));
    return parts.join("") || "";
  }

  function parseDiff(text) {
    const raw = String(text || "");
    if (!raw.trim()) return "";
    const sections = [];
    let current = null;
    for (const line of raw.split("\n")) {
      if (line.startsWith("diff --git ")) {
        const match = line.match(/ b\/(.+)$/);
        current = { file: match ? match[1] : line.replace("diff --git ", ""), lines: [] };
        sections.push(current);
        continue;
      }
      if (!current) {
        current = { file: "changes", lines: [] };
        sections.push(current);
      }
      let cls = "";
      if (line.startsWith("@@")) cls = "hunk";
      else if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("index ")) cls = "meta";
      else if (line.startsWith("+")) cls = "add";
      else if (line.startsWith("-")) cls = "del";
      current.lines.push(`<span class="diff-line ${cls}">${esc(line) || " "}</span>`);
    }
    return `<div class="diff-view">${sections
      .map((section) => `<div class="diff-file-head">${esc(section.file)}</div><pre class="diff-lines">${section.lines.join("")}</pre>`)
      .join("")}</div>`;
  }

  let toastTimer = null;
  function toast(message, tone = "info") {
    const region = document.getElementById("toast-region");
    if (!region) return;
    const node = document.createElement("div");
    node.className = "toast";
    node.dataset.tone = tone;
    const span = document.createElement("span");
    span.textContent = message;
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "close";
    close.setAttribute("aria-label", "Dismiss notification");
    close.addEventListener("click", () => node.remove());
    node.append(span, close);
    region.append(node);
    while (region.children.length > 4) region.firstElementChild.remove();
    setTimeout(() => node.remove(), 4500);
    if (toastTimer) clearTimeout(toastTimer);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied.", "ok");
      return true;
    } catch (error) {
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.append(area);
      area.select();
      try {
        document.execCommand("copy");
        toast("Copied.", "ok");
      } catch (copyError) {
        toast("Couldn't copy to clipboard.", "error");
      }
      area.remove();
      return false;
    }
  }

  const state = {
    token: "",
    authed: false,
    booted: false,
    offline: false,
    refreshing: false,
    refreshQueued: false,
    pollTimer: null,
    lastSync: 0,
    view: "chat",
    conversations: [],
    includeArchived: false,
    conversationSearch: "",
    activeConversationId: "webchat:main",
    messages: [],
    lastMessageId: 0,
    messagesConversation: null,
    messagesLoading: true,
    messagesError: "",
    approvalsAll: [],
    approvalFilter: "pending",
    approvalErrors: {},
    busy: {},
    runs: [],
    runFilter: "all",
    selectedRunId: null,
    runDetail: null,
    runAudit: [],
    runDetailLoading: false,
    runDetailError: "",
    jobs: [],
    jobFilter: "all",
    selectedJobId: null,
    events: [],
    lastEventId: 0,
    memory: [],
    memoryQuery: "",
    reminders: [],
    routines: [],
    mcp: [],
    tools: [],
    skills: [],
    projects: { allowed_roots: [], projects: [] },
    status: null,
    presence: null,
    errors: {},
    loading: {
      core: true,
      tools: false,
      memory: false,
      automations: false,
      runDetail: false,
    },
    loaded: {
      core: false,
      tools: false,
      memory: false,
      automations: false,
    },
    signatures: {},
    sidebarOpen: false,
    inspectorOpen: window.innerWidth > 1240,
    inspectorTab: "context",
    paletteItems: [],
    paletteIndex: 0,
    mcpError: "",
    toolsError: "",
    memoryError: "",
    reminderError: "",
    routineError: "",
    confirmResolver: null,
    renameConversationId: null,
    sending: false,
    composerError: "",
    pendingAttachments: [],
    scrollOnRender: false,
  };

  const els = {};

  function cacheElements() {
    const ids = [
      "boot-screen", "auth-screen", "auth-form", "auth-token", "auth-submit", "auth-copy-path",
      "auth-error", "auth-status", "app-shell", "shell-backdrop", "sidebar", "sidebar-close",
      "menu-btn", "new-session", "session-search", "session-list", "session-count",
      "toggle-archived", "primary-nav", "nav-approvals-count", "nav-runs-count", "nav-jobs-count",
      "nav-tools-count", "nav-memory-count", "nav-automations-count", "agent-mini",
      "agent-status-dot", "agent-mini-name", "agent-mini-sub", "sync-time", "pause-toggle",
      "theme-toggle", "shortcuts-btn", "logout-btn", "topbar-title", "topbar-sub",
      "agent-state-pill", "agent-state-text", "model-chip", "approval-jump", "approval-jump-text",
      "stop-all", "inspector-toggle", "global-banner", "global-banner-text", "global-banner-retry",
      "offline-banner", "main-content", "view-chat", "chat-banner", "timeline", "jump-latest",
      "composer-shell", "composer-error", "composer", "prompt", "composer-model", "composer-stop",
      "image-input", "attach-btn", "attachment-preview",
      "send-btn", "view-approvals", "approvals-list", "approvals-count", "approval-filters",
      "view-runs", "runs-list", "runs-count", "run-filters", "run-detail", "view-jobs",
      "jobs-list", "jobs-count", "job-filters", "job-detail", "view-tools", "open-mcp-dialog",
      "tools-count", "tools-error", "mcp-count", "mcp-error", "mcp-list", "tools-list",
      "tool-list-count", "tool-search", "view-memory", "memory-search", "memory-count",
      "memory-form", "memory-status", "memory-error", "memory-list", "view-automations",
      "reminders-count", "reminders-list", "reminder-form", "reminder-status", "reminder-error",
      "routines-count", "routines-list", "routine-form", "routine-status", "routine-error",
      "inspector", "inspector-close", "inspector-tab-context", "inspector-tab-approvals",
      "inspector-tab-events", "inspector-pending-count", "inspector-context",
      "inspector-approvals", "inspector-events", "palette-dialog", "palette-input",
      "palette-results", "rename-dialog", "rename-form", "rename-input", "rename-cancel",
      "mcp-dialog", "mcp-form", "mcp-transport", "mcp-form-error", "mcp-cancel", "mcp-save",
      "confirm-dialog", "confirm-title", "confirm-copy", "confirm-cancel", "confirm-ok",
      "shortcuts-dialog", "shortcuts-close", "toast-region",
    ];
    for (const id of ids) els[id.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = document.getElementById(id);
    els.views = {
      chat: els.viewChat,
      approvals: els.viewApprovals,
      runs: els.viewRuns,
      jobs: els.viewJobs,
      tools: els.viewTools,
      memory: els.viewMemory,
      automations: els.viewAutomations,
    };
    els.navButtons = [...document.querySelectorAll("#primary-nav [data-view]")];
    els.inspectorTabs = [...document.querySelectorAll("[data-inspector-tab]")];
    els.inspectorPanes = {
      context: els.inspectorContext,
      approvals: els.inspectorApprovals,
      events: els.inspectorEvents,
    };
  }

  class ApiError extends Error {
    constructor(message, status = 0, body = null) {
      super(message);
      this.status = status;
      this.body = body;
    }
  }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    let body = options.body;
    if (body !== undefined && typeof body !== "string") {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    } else if (body !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body,
        cache: "no-store",
      });
    } catch (error) {
      throw new ApiError("Couldn't reach the agent daemon.", 0);
    }
    let payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }
    if (response.status === 401) {
      if (state.authed) handleUnauthorized();
      throw new ApiError("Agent token rejected.", 401, payload);
    }
    if (!response.ok) {
      throw new ApiError((payload && payload.error) || `Request failed (${response.status})`, response.status, payload);
    }
    return payload || {};
  }

  function errorMessage(error) {
    if (!error) return "Request failed.";
    if (error.status === 0 || /Failed to fetch|NetworkError|Load failed/i.test(error.message || "")) {
      return "Couldn't reach the agent. Check that it is running.";
    }
    return error.message || "Request failed.";
  }

  function storeToken(token) {
    try {
      localStorage.setItem(TOKEN_KEY, token);
    } catch (error) {
      // storage can be disabled
    }
  }

  function readToken() {
    try {
      return localStorage.getItem(TOKEN_KEY) || "";
    } catch (error) {
      return "";
    }
  }

  function clearToken() {
    try {
      localStorage.removeItem(TOKEN_KEY);
    } catch (error) {
      // ignore
    }
  }

  function draftKey(convId) {
    return `${DRAFT_PREFIX}${convId}`;
  }

  function readDraft(convId) {
    try {
      return localStorage.getItem(draftKey(convId)) || "";
    } catch (error) {
      return "";
    }
  }

  function writeDraft(convId, value) {
    try {
      if (value) localStorage.setItem(draftKey(convId), value);
      else localStorage.removeItem(draftKey(convId));
    } catch (error) {
      // ignore
    }
  }

  function showBoot() {
    els.bootScreen.hidden = false;
    els.authScreen.hidden = true;
    els.appShell.hidden = true;
  }

  function showAuth(error = "", status = "") {
    els.bootScreen.hidden = true;
    els.appShell.hidden = true;
    els.authScreen.hidden = false;
    els.authError.hidden = !error;
    els.authError.textContent = error;
    els.authStatus.textContent = status;
    els.authStatus.dataset.tone = "";
    els.authToken.value = "";
    setTimeout(() => {
      if (!els.authScreen.hidden) els.authToken.focus({ preventScroll: true });
    }, 20);
  }

  function showShell() {
    els.bootScreen.hidden = true;
    els.authScreen.hidden = true;
    els.appShell.hidden = false;
  }

  function resetState() {
    stopPolling();
    state.authed = false;
    state.booted = false;
    state.offline = false;
    state.refreshing = false;
    state.refreshQueued = false;
    state.status = null;
    state.presence = null;
    state.conversations = [];
    state.messages = [];
    state.lastMessageId = 0;
    state.messagesConversation = null;
    state.messagesLoading = true;
    state.messagesError = "";
    state.approvalsAll = [];
    state.approvalErrors = {};
    state.busy = {};
    state.runs = [];
    state.runDetail = null;
    state.runAudit = [];
    state.runDetailError = "";
    state.runDetailLoading = false;
    state.jobs = [];
    state.events = [];
    state.lastEventId = 0;
    state.memory = [];
    state.reminders = [];
    state.routines = [];
    state.mcp = [];
    state.tools = [];
    state.skills = [];
    state.projects = { allowed_roots: [], projects: [] };
    state.errors = {};
    state.loaded = { core: false, tools: false, memory: false, automations: false };
    state.loading = { core: true, tools: false, memory: false, automations: false, runDetail: false };
    state.signatures = {};
    state.selectedRunId = null;
    state.selectedJobId = null;
    state.sidebarOpen = false;
    state.sending = false;
    state.composerError = "";
    state.pendingAttachments = [];
    if (els.attachmentPreview) renderAttachmentPreview();
    state.mcpError = "";
    state.toolsError = "";
    state.memoryError = "";
    state.reminderError = "";
    state.routineError = "";
  }

  function handleUnauthorized() {
    clearToken();
    resetState();
    showAuth("That token didn't work. Read the current token from ~/.dispatch/agent/agent.token and try again.");
  }

  async function verifyAndStart(token, { stored = false } = {}) {
    state.token = token;
    state.authed = false;
    if (stored) showBoot();
    try {
      const status = await api("/api/agent/status");
      state.authed = true;
      state.status = status;
      state.booted = true;
      storeToken(token);
      showShell();
      els.authError.hidden = true;
      els.authStatus.textContent = "";
      applyLocation({ initial: true });
      loadDraftForActive();
      renderAll();
      try {
        const skills = await api("/api/agent/skills");
        state.skills = skills.items || [];
      } catch (error) {
        state.skills = [];
      }
      await refresh({ initial: true });
      startPolling();
    } catch (error) {
      state.authed = false;
      state.token = "";
      if (error.status === 401) {
        clearToken();
        showAuth("That token didn't work. Read the current token from ~/.dispatch/agent/agent.token and try again.");
      } else if (stored) {
        showAuth(errorMessage(error));
      } else {
        showAuth(errorMessage(error));
      }
    }
  }

  // ---- routing -------------------------------------------------------------

  function allowedView(view) {
    if (view === "agent") return "chat";
    return VIEWS.includes(view) ? view : "chat";
  }

  function parseLocation() {
    const params = new URLSearchParams(location.search);
    let storedConv = "webchat:main";
    try {
      storedConv = localStorage.getItem(LAST_CONV_KEY) || "webchat:main";
    } catch (error) {
      storedConv = "webchat:main";
    }
    const jobId = Number(params.get("job"));
    const runId = Number(params.get("run"));
    return {
      view: allowedView(params.get("view") || "chat"),
      conv: params.get("c") || storedConv || "webchat:main",
      job: Number.isFinite(jobId) && jobId > 0 ? jobId : null,
      run: Number.isFinite(runId) && runId > 0 ? runId : null,
    };
  }

  function urlForState() {
    const params = new URLSearchParams();
    params.set("view", state.view);
    if (state.view === "chat") params.set("c", state.activeConversationId);
    if (state.view === "jobs" && state.selectedJobId) params.set("job", String(state.selectedJobId));
    if (state.view === "runs" && state.selectedRunId) params.set("run", String(state.selectedRunId));
    return `${location.pathname}?${params.toString()}`;
  }

  function pushUrl() {
    try {
      history.pushState({}, "", urlForState());
    } catch (error) {
      // ignore history errors
    }
  }

  function replaceUrl() {
    try {
      history.replaceState({}, "", urlForState());
    } catch (error) {
      // ignore
    }
  }

  function applyLocation({ initial = false } = {}) {
    const route = parseLocation();
    state.view = route.view;
    if (route.conv && route.conv !== state.activeConversationId) {
      state.activeConversationId = route.conv;
      state.messages = [];
      state.lastMessageId = 0;
      state.messagesConversation = null;
      state.messagesLoading = true;
      state.messagesError = "";
    }
    if (route.job) state.selectedJobId = route.job;
    if (route.run) state.selectedRunId = route.run;
    if (initial) {
      try {
        const saved = localStorage.getItem(LAST_CONV_KEY);
        if (saved && !new URLSearchParams(location.search).get("c")) state.activeConversationId = saved;
      } catch (error) {
        // ignore
      }
    }
  }

  function loadDraftForActive() {
    if (!els.prompt) return;
    els.prompt.value = readDraft(state.activeConversationId);
    autoGrowPrompt();
  }

  // ---- data ----------------------------------------------------------------

  function mergeById(existing, incoming) {
    const map = new Map(existing.map((item) => [String(item.id), item]));
    for (const item of incoming || []) {
      if (item && item.id != null) map.set(String(item.id), item);
    }
    return [...map.values()].sort((a, b) => Number(a.id) - Number(b.id));
  }

  async function refreshVisibleView({ background = false } = {}) {
    const view = state.view;
    if (view === "tools") {
      if (!state.loaded.tools && !background) state.loading.tools = true;
      const results = await Promise.allSettled([
        api("/api/agent/mcp"),
        api("/api/agent/tools"),
      ]);
      state.loaded.tools = true;
      state.loading.tools = false;
      if (results[0].status === "fulfilled") {
        state.mcp = results[0].value.items || [];
        state.mcpError = "";
      } else if (results[0].reason && results[0].reason.status !== 401) {
        state.mcpError = errorMessage(results[0].reason);
      }
      if (results[1].status === "fulfilled") {
        state.tools = results[1].value.items || [];
        state.toolsError = "";
      } else if (results[1].reason && results[1].reason.status !== 401) {
        state.toolsError = errorMessage(results[1].reason);
      }
    } else if (view === "memory") {
      if (!state.loaded.memory && !background) state.loading.memory = true;
      try {
        const data = await api("/api/agent/memory?limit=200");
        state.memory = data.items || [];
        state.loaded.memory = true;
        state.errors.memory = "";
      } catch (error) {
        if (error.status !== 401) state.errors.memory = errorMessage(error);
      } finally {
        state.loading.memory = false;
      }
    } else if (view === "automations") {
      if (!state.loaded.automations && !background) state.loading.automations = true;
      const results = await Promise.allSettled([
        api("/api/agent/reminders"),
        api("/api/agent/routines"),
      ]);
      state.loaded.automations = true;
      state.loading.automations = false;
      if (results[0].status === "fulfilled") {
        state.reminders = results[0].value.items || [];
        state.errors.reminders = "";
      } else if (results[0].reason && results[0].reason.status !== 401) {
        state.errors.reminders = errorMessage(results[0].reason);
      }
      if (results[1].status === "fulfilled") {
        state.routines = results[1].value.items || [];
        state.errors.routines = "";
      } else if (results[1].reason && results[1].reason.status !== 401) {
        state.errors.routines = errorMessage(results[1].reason);
      }
    } else if (view === "runs") {
      if (state.selectedRunId == null) {
        const list = filteredRuns();
        if (list.length) {
          state.selectedRunId = list[0].id;
          replaceUrl();
        }
      }
      if (state.selectedRunId != null) {
        const exists = state.runs.some((run) => Number(run.id) === Number(state.selectedRunId));
        if (!exists && state.runs.length) {
          state.selectedRunId = filteredRuns()[0]?.id || state.runs[0].id;
          replaceUrl();
        }
        if (state.selectedRunId != null) {
          await loadRunDetail(state.selectedRunId, { background: background || Boolean(state.runDetail) });
        }
      }
    } else if (view === "jobs") {
      if (state.selectedJobId == null) {
        const list = filteredJobs();
        if (list.length) {
          state.selectedJobId = list[0].id;
          replaceUrl();
        }
      }
      if (state.selectedJobId != null && !state.jobs.some((job) => Number(job.id) === Number(state.selectedJobId)) && state.jobs.length) {
        state.selectedJobId = filteredJobs()[0]?.id || state.jobs[0].id;
        replaceUrl();
      }
    } else if (view === "chat") {
      // jobs/runs already in core
    }
  }

  async function ensureViewData(view) {
    if (!state.authed) return;
    const target = view || state.view;
    let need = false;
    if (target === "tools" && !state.loaded.tools) need = true;
    if (target === "memory" && !state.loaded.memory) need = true;
    if (target === "automations" && !state.loaded.automations) need = true;
    if (target === "runs" || target === "jobs") need = true;
    if (!need) return;
    if (target === "tools" && !state.loaded.tools) state.loading.tools = true;
    if (target === "memory" && !state.loaded.memory) state.loading.memory = true;
    if (target === "automations" && !state.loaded.automations) state.loading.automations = true;
    renderActiveView();
    await refreshVisibleView({ background: false });
    renderAll();
  }

  async function loadRunDetail(runId, { background = false } = {}) {
    if (runId == null) {
      state.runDetail = null;
      state.runAudit = [];
      state.runDetailError = "";
      return;
    }
    if (!background) {
      state.runDetailLoading = true;
      state.runDetailError = "";
      state.loading.runDetail = true;
      renderRunsView();
    }
    try {
      const results = await Promise.allSettled([
        api(`/api/agent/runs/${encodeURIComponent(runId)}`),
        api(`/api/agent/audit?run_id=${encodeURIComponent(runId)}&limit=100`),
      ]);
      if (Number(state.selectedRunId) !== Number(runId)) return;
      if (results[0].status === "fulfilled") {
        state.runDetail = results[0].value.item || null;
        state.runDetailError = "";
      } else if (results[0].reason && results[0].reason.status !== 401) {
        if (!background || !state.runDetail) state.runDetailError = errorMessage(results[0].reason);
      }
      if (results[1].status === "fulfilled") {
        state.runAudit = results[1].value.items || [];
      }
    } catch (error) {
      if (error && error.status === 401) return;
      if (!background || !state.runDetail) state.runDetailError = errorMessage(error);
    } finally {
      state.runDetailLoading = false;
      state.loading.runDetail = false;
    }
  }

  function stopPollingTimer() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function stopPolling() {
    stopPollingTimer();
  }

  function schedulePoll() {
    stopPollingTimer();
    if (!state.authed || document.hidden) return;
    const delay = state.view === "chat" ? POLL_MS : 3200;
    state.pollTimer = setTimeout(() => {
      state.pollTimer = null;
      if (!state.authed || document.hidden) return;
      refresh();
    }, delay);
  }

  function startPolling() {
    schedulePoll();
  }

  // ---- derived data --------------------------------------------------------

  function activeConversation() {
    return state.conversations.find((item) => item.id === state.activeConversationId) || null;
  }

  function activeConversationTitle() {
    const conv = activeConversation();
    if (conv) return conv.title;
    if (state.activeConversationId === "webchat:main") return "Main thread";
    return state.activeConversationId;
  }

  function pendingApprovals() {
    return state.approvalsAll.filter((item) => item.status === "pending");
  }

  function activeRuns() {
    return state.runs.filter((run) => ACTIVE_RUN.has(run.status));
  }

  function activeJobs() {
    return state.jobs.filter((job) => ACTIVE_JOB.has(job.status));
  }

  function conversationRuns(convId) {
    return state.runs.filter((run) => (run.source_conversation_id || "webchat:main") === convId);
  }

  function activeRunForConversation(convId) {
    return conversationRuns(convId).find((run) => ACTIVE_RUN.has(run.status)) || null;
  }

  function filteredConversations() {
    const query = state.conversationSearch.trim().toLowerCase();
    const list = state.conversations || [];
    if (!query) return list;
    return list.filter((item) => {
      const haystack = `${item.title || ""} ${item.id || ""} ${item.last_message || ""} ${item.channel || ""}`.toLowerCase();
      return haystack.includes(query);
    });
  }

  function filteredApprovals() {
    const list = state.approvalsAll || [];
    if (state.approvalFilter === "pending") return list.filter((item) => item.status === "pending");
    if (state.approvalFilter === "resolved") return list.filter((item) => item.status !== "pending");
    return list;
  }

  function filteredRuns() {
    const list = state.runs || [];
    if (state.runFilter === "active") return list.filter((run) => ACTIVE_RUN.has(run.status));
    if (state.runFilter === "failed") return list.filter((run) => ["failed", "cancelled"].includes(run.status));
    if (state.runFilter === "done") return list.filter((run) => run.status === "done");
    return list;
  }

  function filteredJobs() {
    const list = state.jobs || [];
    if (state.jobFilter === "active") return list.filter((job) => ACTIVE_JOB.has(job.status));
    if (state.jobFilter === "done") return list.filter((job) => job.status === "done");
    if (state.jobFilter === "failed") return list.filter((job) => ["failed", "cancelled"].includes(job.status));
    return list;
  }

  function selectedJob() {
    return state.jobs.find((job) => Number(job.id) === Number(state.selectedJobId)) || null;
  }

  // ---- shell rendering -----------------------------------------------------

  function renderAll() {
    if (!state.booted && !state.authed) return;
    renderShellState();
    renderSidebar();
    renderTopbar();
    renderBanners();
    renderInspector();
    renderActiveView();
  }

  function renderShellState() {
    const inspectorVisible = state.view === "chat" && state.inspectorOpen;
    els.appShell.dataset.view = state.view;
    els.appShell.dataset.inspector = inspectorVisible ? "open" : "closed";
    els.appShell.dataset.sidebar = state.sidebarOpen ? "open" : "closed";
    els.appShell.classList.toggle("inspector-visible", inspectorVisible);
    els.appShell.classList.toggle("sidebar-open", state.sidebarOpen);
    els.shellBackdrop.hidden = !(state.sidebarOpen || inspectorVisible);
    els.inspector.hidden = !inspectorVisible;
  }

  function navBadge(el, count, tone = "") {
    if (!el) return;
    el.hidden = !count;
    el.textContent = count ? String(count) : "";
    el.dataset.tone = tone;
  }

  function renderSidebar() {
    const list = filteredConversations();
    els.sessionCount.textContent = list.length ? String(list.length) : "";
    const sig = JSON.stringify([
      list,
      state.conversationSearch,
      state.activeConversationId,
      state.includeArchived,
      state.loaded.core,
      state.errors.conversations || "",
      state.loading.core,
    ]);
    if (state.signatures.sidebar !== sig) {
      state.signatures.sidebar = sig;
      const scroll = els.sessionList.scrollTop;
      let html = "";
      if (state.loading.core && !state.loaded.core && !state.conversations.length) {
        html = '<div class="skeleton" style="height:44px;margin:4px 0"></div><div class="skeleton" style="height:44px;margin:4px 0"></div><div class="skeleton" style="height:44px;margin:4px 0"></div>';
      } else if (state.errors.conversations && !state.conversations.length) {
        html = `<div class="form-error">Couldn't load sessions: ${esc(state.errors.conversations)}</div>`;
      } else if (!list.length) {
        html = `<div class="sidebar-empty">${state.conversationSearch ? "No sessions match." : "No sessions yet."}</div>`;
      } else {
        html = list.map((conv) => {
          const active = conv.id === state.activeConversationId;
          const run = conv.active_run;
          const preview = conv.last_message || (run ? run.prompt : "No messages yet");
          const time = conv.last_message_at || conv.updated_at || conv.created_at;
          const meta = [];
          if (run) meta.push(statusChip(run.status, run.status === "waiting_approval" ? "needs approval" : run.status));
          if (conv.pending_approvals) meta.push(`<span class="chip">${conv.pending_approvals} pending</span>`);
          if (conv.channel && conv.channel !== "webchat") meta.push(`<span>${esc(conv.channel)}</span>`);
          meta.push(`<time datetime="${esc(time)}" title="${esc(dateTime(time))}">${esc(ago(time))}</time>`);
          return `<div class="session-row" role="listitem" data-session-id="${esc(conv.id)}" data-active="${active}" data-pinned="${Boolean(conv.pinned)}" data-archived="${Boolean(conv.archived)}">
            <button class="session-main" type="button" data-session-open="${esc(conv.id)}">
              <span class="session-title-row"><span class="session-title-icon">${icon("pin", 11)}</span><span class="session-title">${esc(conv.title)}</span></span>
              <span class="session-preview">${esc(preview)}</span>
              <span class="session-meta">${meta.join("")}</span>
            </button>
            <span class="session-actions">
              <button class="icon-btn" type="button" data-session-pin="${esc(conv.id)}" aria-label="${conv.pinned ? "Unpin" : "Pin"} session ${esc(conv.title)}" title="${conv.pinned ? "Unpin" : "Pin"}">${icon(conv.pinned ? "pin" : "pin", 13)}</button>
              <button class="icon-btn" type="button" data-session-archive="${esc(conv.id)}" data-archive-to="${conv.archived ? "false" : "true"}" aria-label="${conv.archived ? "Restore" : "Archive"} session ${esc(conv.title)}" title="${conv.archived ? "Restore" : "Archive"}">${icon(conv.archived ? "restore" : "archive", 13)}</button>
            </span>
          </div>`;
        }).join("");
      }
      els.sessionList.innerHTML = html;
      els.sessionList.scrollTop = scroll;
    }
    els.toggleArchived.setAttribute("aria-pressed", String(state.includeArchived));
    els.toggleArchived.textContent = state.includeArchived ? "Hide archived" : "Show archived";

    els.navButtons.forEach((button) => {
      if (button.dataset.view === state.view) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    const pending = pendingApprovals().length;
    const runsActive = activeRuns().length;
    const jobsActive = activeJobs().length;
    const counts = state.status && state.status.counts ? state.status.counts : {};
    navBadge(els.navApprovalsCount, pending, "warn");
    navBadge(els.navRunsCount, runsActive, "active");
    navBadge(els.navJobsCount, jobsActive, "active");
    navBadge(els.navToolsCount, counts.mcp_servers || 0, "");
    navBadge(els.navMemoryCount, counts.memories || 0, "");
    const automationCount = (counts.reminders || 0) + (counts.routines || 0);
    navBadge(els.navAutomationsCount, automationCount, "");

    const status = state.status;
    const paused = Boolean(status && status.paused);
    const statusKey = !status ? (state.offline ? "offline" : "loading") : paused ? "paused" : "live";
    els.agentStatusDot.dataset.state = statusKey;
    els.agentMiniName.textContent = (status && status.name) || "TemuBot";
    els.agentMiniSub.textContent = status
      ? `${status.model || "model"} · ${paused ? "paused" : "running"}`
      : state.offline ? "offline" : "connecting";
    els.syncTime.textContent = state.lastSync ? clock(new Date(state.lastSync).toISOString()) : "";
    els.syncTime.title = state.lastSync ? `Last sync ${dateTime(new Date(state.lastSync).toISOString())}` : "Not synced yet";
    els.pauseToggle.textContent = paused ? "resume" : "pause";
    els.pauseToggle.setAttribute("aria-pressed", String(paused));
    els.pauseToggle.classList.toggle("btn-warn", paused);
    const light = document.documentElement.dataset.theme === "light";
    const themeNode = els.themeToggle.querySelector("[data-icon]");
    if (themeNode) themeNode.innerHTML = icon(light ? "moon" : "sun");
    els.themeToggle.setAttribute("aria-label", light ? "Switch to dark theme" : "Switch to light theme");
    els.themeToggle.title = light ? "Switch to dark theme" : "Switch to light theme";
  }

  function renderTopbar() {
    const status = state.status || {};
    const paused = Boolean(status.paused);
    const stateKey = !state.status ? (state.offline ? "offline" : state.loading.core ? "loading" : "error") : paused ? "paused" : "live";
    els.agentStatePill.dataset.state = stateKey;
    els.agentStateText.textContent = stateKey === "loading" ? "connecting" : stateKey;
    els.modelChip.textContent = status.model || "model";
    els.modelChip.title = status.model || "";
    els.composerModel.textContent = status.model || "model";
    els.topbarTitle.textContent = state.view === "chat" ? activeConversationTitle() : VIEW_LABELS[state.view];
    els.topbarTitle.disabled = state.view !== "chat";
    els.topbarTitle.title = state.view === "chat" ? "Rename session" : "";
    const conv = activeConversation();
    if (state.view === "chat") {
      const bits = [conv ? conv.channel || "webchat" : "session", `${state.messages.length} message${state.messages.length === 1 ? "" : "s"}`];
      els.topbarSub.textContent = bits.join(" · ");
    } else {
      els.topbarSub.textContent = "";
    }
    const pending = pendingApprovals().length;
    els.approvalJump.hidden = pending === 0;
    els.approvalJumpText.textContent = pending === 1 ? "1 approval" : `${pending} approvals`;
    const activeTotal = activeRuns().length + activeJobs().length;
    els.stopAll.disabled = activeTotal === 0;
    els.stopAll.title = activeTotal ? `Cancel ${activeRuns().length} run(s) and ${activeJobs().length} job(s)` : "Nothing running";
    els.inspectorToggle.hidden = state.view !== "chat";
    els.inspectorToggle.setAttribute("aria-pressed", String(Boolean(state.inspectorOpen)));
    els.inspectorToggle.setAttribute("aria-label", state.inspectorOpen ? "Hide inspector" : "Show inspector");
    els.composerStop.hidden = activeTotal === 0;
  }

  function renderBanners() {
    const errors = state.errors;
    const firstError = errors.status || errors.conversations || errors.approvals || errors.runs || errors.jobs || errors.events || errors.presence;
    if (firstError) {
      els.globalBanner.hidden = false;
      els.globalBannerText.textContent = `Couldn't refresh agent state: ${firstError}`;
    } else {
      els.globalBanner.hidden = true;
    }
    els.offlineBanner.hidden = !state.offline;
  }

  // ---- inspector -----------------------------------------------------------

  function renderInspector() {
    const visible = state.view === "chat" && state.inspectorOpen;
    els.inspector.hidden = !visible;
    els.inspectorTabs.forEach((button) => {
      const selected = button.dataset.inspectorTab === state.inspectorTab;
      button.setAttribute("aria-selected", String(selected));
    });
    for (const [key, pane] of Object.entries(els.inspectorPanes)) {
      pane.hidden = key !== state.inspectorTab;
    }
    els.inspectorPendingCount.textContent = pendingApprovals().length ? String(pendingApprovals().length) : "";
    if (!visible) return;
    if (state.inspectorTab === "context") renderInspectorContext();
    else if (state.inspectorTab === "approvals") renderInspectorApprovals();
    else if (state.inspectorTab === "events") renderInspectorEvents();
  }

  function renderInspectorContext() {
    const status = state.status;
    const counts = (status && status.counts) || {};
    const conv = activeConversation();
    const runs = conversationRuns(state.activeConversationId);
    const activeRun = activeRunForConversation(state.activeConversationId);
    const sig = JSON.stringify([
      status, conv, runs, activeRun, state.skills, state.projects, state.presence, Math.floor(Date.now() / 30000),
    ]);
    if (state.signatures.inspectorContext === sig) return;
    state.signatures.inspectorContext = sig;
    if (!status) {
      els.inspectorContext.innerHTML = '<div class="form-error">Agent status unavailable.</div>';
      return;
    }
    const channels = status.channels || {};
    const channelBits = Object.entries(channels).map(([name, info]) =>
      `<span class="chip">${esc(name)} ${info && info.enabled ? "on" : "off"}</span>`
    ).join(" ");
    const countCells = [
      ["active runs", counts.runs_active || 0],
      ["waiting approval", counts.runs_waiting_approval || 0],
      ["pending approvals", counts.approvals_pending || 0],
      ["active jobs", counts.jobs_active || 0],
      ["memories", counts.memories || 0],
      ["reminders", counts.reminders || 0],
      ["routines", counts.routines || 0],
      ["mcp servers", counts.mcp_servers || 0],
    ].map(([label, value]) => `<div class="count-cell"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join("");
    const skills = state.skills.length
      ? state.skills.map((skill) => `<div class="skill-item"><div class="skill-name">${esc(skill.name)}</div><div class="skill-desc">${esc(skill.description || "No description.")}</div></div>`).join("")
      : '<div class="empty-copy">No skills loaded on disk.</div>';
    const runRows = runs.slice(0, 5).map((run) => `<div class="inspector-kv"><div><span>${statusChip(run.status)} <span class="mono">#${esc(run.id)}</span></span><span class="mono" title="${esc(dateTime(run.created_at))}">${esc(ago(run.created_at))}</span></div><div><span class="skill-desc">${esc(truncate(run.prompt, 84))}</span></div></div>`).join("");
    const projects = state.projects.projects || [];
    const roots = state.projects.allowed_roots || [];
    const presence = state.presence;
    const presenceItems = (presence && Array.isArray(presence.items)) ? presence.items : [];
    const presenceCounts = (presence && presence.counts) || {};
    const presenceOk = Boolean(presence && presence.ok);
    const presenceSummary = !presence
      ? "Presence unavailable."
      : presenceOk
        ? `${presenceCounts.online || 0} online · ${presenceCounts.idle || 0} idle · ${presenceCounts.dnd || 0} dnd${presence.stale ? " · stale" : ""}`
        : presence.error
          ? `Presence error: ${presence.error}`
          : "Presence not collected yet.";
    const presenceRows = presenceItems.slice(0, 6).map((item) => {
      const status = ["online", "idle", "dnd", "offline"].includes(item.status) ? item.status : "offline";
      const activity = (item.activities || []).filter(Boolean).join(", ");
      return `<div class="presence-row" data-status="${esc(status)}">
        <span class="presence-dot" data-status="${esc(status)}" aria-hidden="true"></span>
        <span class="presence-name">${esc(item.name || item.username || item.id || "unknown")}</span>
        <span class="presence-status">${esc(status)}</span>
        ${activity ? `<span class="presence-activity">${esc(truncate(activity, 60))}</span>` : ""}
      </div>`;
    }).join("");
    const presenceCard = `
      <section class="inspector-card">
        <h3>Discord presence</h3>
        <p class="presence-summary">${esc(presenceSummary)}${presence && presence.stale ? ' <span class="chip">stale</span>' : ""}</p>
        <div class="presence-list">${presenceRows || '<div class="empty-copy">No friend status collected yet.</div>'}</div>
      </section>`;
    const projectRows = projects.length
      ? projects.map((project) => `<div class="skill-item"><div class="skill-name">${esc(project.name)}</div><div class="skill-desc mono">${esc(shortPath(project.path))}</div></div>`).join("")
      : `<div class="empty-copy">No git projects under ${esc(roots.map(shortPath).join(", ") || "~/.dispatch/projects")}.</div>`;
    els.inspectorContext.innerHTML = `
      <section class="inspector-card">
        <h3>Agent</h3>
        <dl class="inspector-kv">
          <div><dt>name</dt><dd>${esc(status.name || "TemuBot")}</dd></div>
          <div><dt>model</dt><dd>${esc(status.model || "-")}</dd></div>
          <div><dt>version</dt><dd>v${esc(status.version || "1")} · pid ${esc(status.pid || "-")}</dd></div>
          <div><dt>state</dt><dd>${status.paused ? "paused" : status.yolo ? "live · yolo" : "live"}</dd></div>
          <div><dt>channels</dt><dd>${channelBits || "-"}</dd></div>
        </dl>
      </section>
      ${presenceCard}
      <section class="inspector-card">
        <h3>Queue</h3>
        <div class="count-grid">${countCells}</div>
      </section>
      <section class="inspector-card">
        <h3>Current session</h3>
        <dl class="inspector-kv">
          <div><dt>title</dt><dd>${esc(conv ? conv.title : activeConversationTitle())}</dd></div>
          <div><dt>id</dt><dd>${esc(state.activeConversationId)}</dd></div>
          <div><dt>messages</dt><dd>${esc(state.messages.length)}</dd></div>
          <div><dt>status</dt><dd>${activeRun ? statusChip(activeRun.status) : "idle"}</dd></div>
        </dl>
        <div class="mcp-actions"><button class="btn btn-quiet" type="button" data-open-runs-for-conv>${icon("pulse", 13)} View runs</button><button class="btn btn-quiet" type="button" data-rename-session>${icon("edit", 13)} Rename</button></div>
      </section>
      <section class="inspector-card">
        <h3>Recent runs</h3>
        ${runRows || '<div class="empty-copy">No runs in this session yet.</div>'}
      </section>
      <section class="inspector-card">
        <h3>Projects</h3>
        <div class="skill-list">${projectRows}</div>
      </section>
      <section class="inspector-card">
        <h3>Skills</h3>
        <div class="skill-list">${skills}</div>
      </section>`;
  }

  function renderInspectorApprovals() {
    const pending = pendingApprovals();
    const sig = JSON.stringify([
      pending,
      state.approvalErrors,
      Object.entries(state.busy).filter(([key]) => key.startsWith("approval:")),
      state.errors.approvals || "",
    ]);
    if (state.signatures.inspectorApprovals === sig) return;
    state.signatures.inspectorApprovals = sig;
    if (state.errors.approvals) {
      els.inspectorApprovals.innerHTML = `<div class="form-error">Couldn't load approvals: ${esc(state.errors.approvals)}</div>`;
      return;
    }
    if (!pending.length) {
      els.inspectorApprovals.innerHTML = `<div class="empty-state compact"><div class="empty-art">${icon("shield", 18)}</div><div class="empty-title">No approvals waiting</div><div class="empty-copy">Actions that need a yes show up here before TemuBot runs them.</div></div>`;
      return;
    }
    els.inspectorApprovals.innerHTML = pending.map((item) => approvalCard(item)).join("") +
      '<button class="btn btn-quiet btn-wide" type="button" data-goto-view="approvals">Open approvals view</button>';
  }

  function renderInspectorEvents() {
    const items = state.events.slice(-60).reverse();
    const sig = JSON.stringify([items.map((event) => [event.id, event.created_at]), state.errors.events || ""]);
    if (state.signatures.inspectorEvents === sig) return;
    state.signatures.inspectorEvents = sig;
    if (state.errors.events && !items.length) {
      els.inspectorEvents.innerHTML = `<div class="form-error">Couldn't load events: ${esc(state.errors.events)}</div>`;
      return;
    }
    if (!items.length) {
      els.inspectorEvents.innerHTML = '<div class="empty-state compact"><div class="empty-copy">No events yet.</div></div>';
      return;
    }
    els.inspectorEvents.innerHTML = `<div class="inspector-events">${items.map((event) => `
      <div class="inspector-event">
        <time datetime="${esc(event.created_at || "")}" title="${esc(dateTime(event.created_at))}">${esc(clock(event.created_at))}</time>
        <div><div class="inspector-event-kind">${esc(event.kind || "event")}</div><div class="inspector-event-text">${esc(event.text || "")}</div></div>
      </div>`).join("")}</div>`;
  }

  // ---- approval card -------------------------------------------------------

  function approvalCard(item, { compact = false } = {}) {
    const id = String(item.id == null ? "" : item.id);
    const status = item.status || "pending";
    const busy = state.busy[`approval:${id}`] || "";
    const itemError = state.approvalErrors[id] || "";
    const expires = item.expires_at || "";
    const expired = Boolean(expires) && new Date(expires).getTime() <= Date.now();
    let argsText = "{}";
    try {
      argsText = JSON.stringify(item.args == null ? {} : item.args, null, 2);
    } catch (error) {
      argsText = String(item.args || "");
    }
    const metaBits = [];
    if (item.run_id != null) metaBits.push(`run #${item.run_id}`);
    if (item.job_id != null) metaBits.push(`job #${item.job_id}`);
    if (item.created_at) metaBits.push(`asked ${ago(item.created_at)}`);
    const actions = status === "pending"
      ? `<div class="approval-actions">
          <button class="btn btn-primary" type="button" data-approval-id="${esc(id)}" data-decision="approve"${busy ? " disabled" : ""}>${busy === "approve" ? "Approving…" : `${icon("check", 14)} Approve`}</button>
          <button class="btn btn-danger" type="button" data-approval-id="${esc(id)}" data-decision="deny"${busy ? " disabled" : ""}>${busy === "deny" ? "Denying…" : `${icon("x", 14)} Deny`}</button>
          <span class="approval-note">${busy ? (busy === "approve" ? "Sending approval…" : "Sending denial…") : `code ${esc(item.code || id)}`}</span>
        </div>`
      : `<div class="approval-resolved-meta">${esc(status)}${item.resolved_at ? ` · ${esc(dateTime(item.resolved_at))}` : ""}</div>`;
    return `<article class="approval-card" data-approval-id="${esc(id)}" data-status="${esc(status)}">
      <div class="approval-head">
        <div class="approval-title">
          <span class="approval-tool">${esc(item.tool || "tool")}</span>
          ${riskBadge(item.risk || "R2")}
          ${statusChip(status)}
          <span class="approval-code">${esc(item.code || id)}</span>
        </div>
        <span class="approval-expiry" data-expires="${esc(expires)}" data-expired="${expired}">${esc(expiryText(expires))}</span>
      </div>
      ${metaBits.length ? `<p class="approval-meta">${esc(metaBits.join(" · "))}</p>` : ""}
      <p class="approval-summary">${esc(item.summary || "No summary given.")}</p>
      <details class="approval-args"><summary>Arguments</summary><pre>${esc(argsText)}</pre></details>
      ${compact ? "" : actions}
      ${compact && status === "pending" ? `<div class="approval-actions"><button class="btn btn-primary" type="button" data-open-approval-view>${icon("shield", 14)} Review</button></div>` : ""}
      ${itemError ? `<p class="form-error approval-error" role="alert">${esc(itemError)}</p>` : ""}
    </article>`;
  }

  // ---- chat ----------------------------------------------------------------

  function renderActiveView() {
    for (const [view, section] of Object.entries(els.views)) {
      section.hidden = view !== state.view;
    }
    if (state.view === "chat") renderChatView();
    else if (state.view === "approvals") renderApprovalsView();
    else if (state.view === "runs") renderRunsView();
    else if (state.view === "jobs") renderJobsView();
    else if (state.view === "tools") renderToolsView();
    else if (state.view === "memory") renderMemoryView();
    else if (state.view === "automations") renderAutomationsView();
  }

  function renderChatView() {
    const status = state.status || {};
    const activeRun = activeRunForConversation(state.activeConversationId);
    const bannerBits = [];
    let bannerTone = "";
    if (status.paused) {
      bannerTone = "warn";
      bannerBits.push(`<span>Agent is paused. Messages queue but tools and runs stay stopped.</span>`);
      bannerBits.push(`<button class="btn btn-warn" type="button" data-resume-agent>Resume agent</button>`);
    }
    if (status.yolo) {
      if (!bannerTone) bannerTone = "warn";
      bannerBits.push(`<span>YOLO mode on. Local approvals auto-approve; sends still ask.</span>`);
      bannerBits.push(`<button class="btn btn-warn" type="button" data-yolo-off>Turn off</button>`);
    }
    if (activeRun) {
      if (!bannerTone) bannerTone = "live";
      const label = activeRun.status === "waiting_approval" ? "waiting for approval" : activeRun.status === "queued" ? "queued" : "working";
      bannerBits.push(`${icon("pulse", 14)}<span>Run #${esc(activeRun.id)} · ${esc(label)}</span>`);
      if (activeRun.status === "waiting_approval") {
        bannerBits.push(`<button class="btn btn-warn" type="button" data-goto-view="approvals">Review approval</button>`);
      }
    }
    const bannerSig = bannerBits.join("|");
    if (state.signatures.chatBanner !== bannerSig) {
      state.signatures.chatBanner = bannerSig;
      els.chatBanner.hidden = !bannerBits.length;
      els.chatBanner.dataset.tone = bannerTone;
      els.chatBanner.innerHTML = bannerBits.join("");
    }

    if (state.messagesLoading && state.messagesConversation !== state.activeConversationId && !state.messages.length) {
      if (state.signatures.timeline !== "loading") {
        state.signatures.timeline = "loading";
        els.timeline.innerHTML = '<div class="timeline-loading"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>';
      }
      updateComposerState();
      return;
    }
    if (state.messagesError && !state.messages.length) {
      els.timeline.innerHTML = `<div class="empty-state"><div class="empty-art">${icon("alert", 20)}</div><div class="empty-title">Couldn't load this session</div><div class="empty-copy">${esc(state.messagesError)}</div><button class="btn" type="button" data-retry-chat>${icon("refresh", 14)} Retry</button></div>`;
      state.signatures.timeline = `error:${state.messagesError}`;
      updateComposerState();
      return;
    }

    const items = buildTimelineItems(state.activeConversationId);
    const busySnapshot = Object.entries(state.busy).filter(([key]) => key.startsWith("approval:"));
    const sig = JSON.stringify([
      state.activeConversationId,
      items,
      state.busy && Object.fromEntries(busySnapshot),
      state.approvalErrors,
      activeRun ? [activeRun.id, activeRun.status] : null,
      state.messagesError,
    ]);
    if (state.signatures.timeline !== sig) {
      state.signatures.timeline = sig;
      const nearBottom = els.timeline.scrollHeight - els.timeline.scrollTop - els.timeline.clientHeight < 140;
      const changedConversation = state.renderedConversation !== state.activeConversationId;
      let html = "";
      if (!items.length) {
        const suggestions = [
          "Check what needs a reply in my DMs",
          "Summarize today's completed runs",
          "List the coding projects in my workspaces",
          "Remember that I prefer short replies after 1am",
        ];
        html = `<div class="empty-state">
          <div class="empty-art">${icon("terminal", 22)}</div>
          <div class="empty-title">What are we working on?</div>
          <div class="empty-copy">TemuBot can read DMs, run background coding jobs in worktrees, call MCP tools, keep memory, and schedule routines. Every side effect stops for your approval.</div>
          <div class="suggestion-grid">${suggestions.map((text) => `<button class="suggestion-btn" type="button" data-suggest="${esc(text)}">${esc(text)}</button>`).join("")}</div>
        </div>`;
      } else {
        let currentDay = "";
        for (const item of items) {
          const day = dayKey(item.ts);
          if (day !== currentDay) {
            currentDay = day;
            html += `<div class="day-separator">${esc(dayLabel(item.ts))}</div>`;
          }
          if (item.type === "message") html += messageMarkup(item.message);
          else if (item.type === "approval") html += approvalCard(item.approval);
          else if (item.type === "job") html += jobCard(item.job);
          else html += activityMarkup(item.event);
        }
      }
      if (activeRun) {
        html += `<div class="activity-row" data-kind="active"><div class="activity-icon">${icon("pulse", 13)}</div><div class="activity-main"><div class="activity-line"><span class="activity-kind">${esc(activeRun.status === "waiting_approval" ? "waiting for approval" : "working")}</span><span class="activity-text">Run #${esc(activeRun.id)} · ${esc(truncate(activeRun.prompt, 100))}</span><span class="activity-time"><span class="status-dot" data-state="running"></span></span></div></div></div>`;
      }
      els.timeline.innerHTML = html;
      hydrateMessageMedia(els.timeline);
      state.renderedConversation = state.activeConversationId;
      if (nearBottom || changedConversation || state.scrollOnRender) {
        state.scrollOnRender = false;
        requestAnimationFrame(() => {
          els.timeline.scrollTop = els.timeline.scrollHeight;
          updateJumpLatest();
        });
      }
    }
    updateJumpLatest();
    updateComposerState();
  }

  function buildTimelineItems(convId) {
    const items = [];
    let order = 0;
    for (const message of state.messages) {
      items.push({
        type: "message",
        ts: message.created_at,
        order: message.role === "owner" ? 1 : 3,
        seq: order++,
        message,
      });
    }
    const runs = conversationRuns(convId);
    const runIds = new Set(runs.map((run) => Number(run.id)));
    const jobMap = new Map(state.jobs.map((job) => [Number(job.id), job]));
    const relevantEvents = state.events.filter((event) => {
      if (event.run_id != null && runIds.has(Number(event.run_id))) return true;
      if (event.job_id != null) {
        const job = jobMap.get(Number(event.job_id));
        if (job && job.run_id != null && runIds.has(Number(job.run_id))) return true;
      }
      return false;
    });
    const jobEventTimes = new Map();
    for (const event of relevantEvents) {
      if (event.job_id != null && String(event.kind || "").startsWith("job_")) {
        const id = Number(event.job_id);
        if (!jobEventTimes.has(id) || String(event.created_at) > jobEventTimes.get(id)) {
          jobEventTimes.set(id, event.created_at);
        }
      }
    }
    for (const event of relevantEvents) {
      const kind = String(event.kind || "");
      if (SKIP_EVENTS.has(kind) || kind.startsWith("job_")) continue;
      items.push({
        type: "event",
        ts: event.created_at,
        order: 2,
        seq: order++,
        event,
      });
    }
    const seenJobs = new Set();
    for (const [jobId, ts] of jobEventTimes.entries()) {
      const job = jobMap.get(jobId);
      if (!job || seenJobs.has(jobId)) continue;
      seenJobs.add(jobId);
      items.push({ type: "job", ts, order: 2.5, seq: order++, job });
    }
    for (const job of state.jobs) {
      const jobId = Number(job.id);
      if (seenJobs.has(jobId)) continue;
      if (job.run_id == null || !runIds.has(Number(job.run_id))) continue;
      if (!["coding"].includes(job.kind)) continue;
      seenJobs.add(jobId);
      items.push({ type: "job", ts: job.updated_at || job.created_at, order: 2.5, seq: order++, job });
    }
    for (const approval of state.approvalsAll) {
      if (approval.status !== "pending") continue;
      const belongs = approval.run_id != null
        ? runIds.has(Number(approval.run_id))
        : convId === "webchat:main";
      if (!belongs) continue;
      items.push({
        type: "approval",
        ts: approval.created_at,
        order: 2.8,
        seq: order++,
        approval,
      });
    }
    items.sort((a, b) => {
      const ta = parseDate(a.ts)?.getTime() || 0;
      const tb = parseDate(b.ts)?.getTime() || 0;
      if (ta !== tb) return ta - tb;
      if (a.order !== b.order) return a.order - b.order;
      return a.seq - b.seq;
    });
    return items;
  }

  function messageMarkup(message) {
    const owner = message.role === "owner";
    const runBit = message.run_id != null ? `<span class="msg-run">run #${esc(message.run_id)}</span>` : "";
    const attachments = attachmentMarkup(message);
    const hiddenPlaceholder = attachments && (message.text || "").trim() === "[image attached]";
    const content = hiddenPlaceholder ? "" : `<div class="msg-content">${renderMarkdown(message.text)}</div>`;
    if (owner) {
      return `<article class="msg-row owner" data-message-id="${esc(message.id)}">
        <div class="msg-body">
          <div class="msg-head"><span class="msg-author">You</span><time class="msg-time" datetime="${esc(message.created_at || "")}" title="${esc(dateTime(message.created_at))}">${esc(clock(message.created_at))}</time>${runBit}</div>
          ${attachments}${content}
        </div>
      </article>`;
    }
    return `<article class="msg-row agent" data-message-id="${esc(message.id)}">
      <div class="msg-avatar" aria-hidden="true"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 7h14"/><path d="M12 7v11"/><circle cx="12" cy="18" r="1.5" fill="currentColor" stroke="none"/></svg></div>
      <div class="msg-body">
        <div class="msg-head"><span class="msg-author">TemuBot</span><time class="msg-time" datetime="${esc(message.created_at || "")}" title="${esc(dateTime(message.created_at))}">${esc(clock(message.created_at))}</time>${runBit}</div>
        ${attachments}${content}
      </div>
    </article>`;
  }

  function eventMeta(event) {
    const data = event.data || {};
    const kind = String(event.kind || "event");
    if (kind === "tool_result") {
      return {
        label: data.tool ? `tool ${data.tool}` : "tool result",
        icon: data.ok === false ? "alert" : "tool",
      };
    }
    if (kind === "tool_blocked") return { label: "tool blocked", icon: "shield" };
    if (kind === "approval_resolved") return { label: "approval", icon: "shield" };
    if (kind === "approval_auto_approved") return { label: "yolo", icon: "shield" };
    if (kind === "yolo_toggled") return { label: "yolo", icon: "shield" };
    if (kind === "run_failed") return { label: "run failed", icon: "alert" };
    if (kind === "run_cancelled") return { label: "run stopped", icon: "stop" };
    if (kind === "paused") return { label: "paused", icon: "pause" };
    if (kind === "stop_requested") return { label: "stop", icon: "stop" };
    if (kind === "approval_resolved") return { label: "approval", icon: "shield" };
    if (kind === "routine_run") return { label: "routine", icon: "calendar" };
    if (kind === "reminder_fired") return { label: "reminder", icon: "clock" };
    if (kind === "outbox_sent") return { label: "outbox", icon: "send" };
    if (kind === "outbox_failed") return { label: "outbox failed", icon: "alert" };
    if (kind === "channel_blocked") return { label: "channel blocked", icon: "shield" };
    if (kind === "mcp_tool_toggled" || kind === "mcp_refresh") return { label: "mcp", icon: "wrench" };
    return { label: kind.replaceAll("_", " "), icon: "terminal" };
  }

  function activityMarkup(event) {
    const meta = eventMeta(event);
    const data = event.data || {};
    const hasData = Object.keys(data).length > 0;
    const excerpt = data.excerpt ? `<div class="excerpt">${esc(truncate(data.excerpt, 240))}</div>` : "";
    return `<div class="activity-row" data-kind="${esc(event.kind || "event")}">
      <div class="activity-icon">${icon(meta.icon, 13)}</div>
      <div class="activity-main">
        <div class="activity-line">
          <span class="activity-kind">${esc(meta.label)}</span>
          <span class="activity-text">${esc(event.text || "")}</span>
          <time class="activity-time" datetime="${esc(event.created_at || "")}" title="${esc(dateTime(event.created_at))}">${esc(clock(event.created_at))}</time>
        </div>
        ${excerpt}
        ${hasData ? `<details class="activity-details"><summary>payload</summary><pre class="activity-pre">${esc(JSON.stringify(data, null, 2))}</pre></details>` : ""}
      </div>
    </div>`;
  }

  function jobCard(job) {
    const result = job.result && typeof job.result === "object" ? job.result : {};
    const input = job.input && typeof job.input === "object" ? job.input : {};
    const files = Array.isArray(result.changed_files) ? result.changed_files : [];
    const repoName = input.repo ? shortPath(input.repo).split("/").pop() : "workspace";
    const merged = Boolean(result.merged);
    return `<div class="job-card" data-job-card="${esc(job.id)}">
      <div class="job-card-head">
        ${icon("branch", 14)}
        <span class="job-card-title">Job #${esc(job.id)} · ${esc(job.kind || "coding")}</span>
        ${statusChip(job.status)}
        ${merged ? statusChip("merged", "merged") : ""}
        <span class="job-card-repo">${esc(repoName)}</span>
      </div>
      <div class="job-card-meta">${esc(truncate(input.instruction || input.repo || "No instruction", 150))}</div>
      ${files.length ? `<div class="file-chips">${files.map((file) => `<span class="file-chip">${esc(file)}</span>`).join("")}</div>` : ""}
      ${result.diff_stat ? `<div class="job-card-meta">${esc(result.diff_stat)}</div>` : ""}
      ${job.error ? `<p class="form-error" style="margin-top:7px">${esc(job.error)}</p>` : ""}
      <div class="job-card-actions">
        <button class="btn btn-quiet" type="button" data-open-job="${esc(job.id)}">${icon("file", 13)} View diff</button>
        ${job.status === "done" && result.commit && !merged ? `<button class="btn btn-quiet" type="button" data-merge-job="${esc(job.id)}">${icon("branch", 13)} Merge branch</button>` : ""}
      </div>
    </div>`;
  }

  function updateJumpLatest() {
    const el = els.timeline;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    els.jumpLatest.hidden = distance < 180;
  }

  function readFileDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("Couldn't read that image."));
      reader.readAsDataURL(file);
    });
  }

  function renderAttachmentPreview() {
    if (!els.attachmentPreview) return;
    const items = state.pendingAttachments;
    els.attachmentPreview.hidden = !items.length;
    els.attachmentPreview.innerHTML = items.map((item) => `<span class="attachment-chip" data-attachment-id="${esc(item.id)}">
      <img src="${esc(item.data_url)}" alt="">
      <span class="attachment-name">${esc(item.name)}</span>
      <button class="attachment-remove" type="button" data-remove-attachment="${esc(item.id)}" aria-label="Remove ${esc(item.name)}">${icon("x", 11)}</button>
    </span>`).join("");
    if (els.attachBtn) {
      els.attachBtn.setAttribute("aria-label", `Attach images (${items.length}/${MAX_IMAGE_ATTACHMENTS})`);
    }
  }

  async function addAttachmentFiles(fileList) {
    const files = [...(fileList || [])];
    if (!files.length) return;
    state.composerError = "";
    const room = MAX_IMAGE_ATTACHMENTS - state.pendingAttachments.length;
    if (room <= 0) {
      state.composerError = `At most ${MAX_IMAGE_ATTACHMENTS} images per message.`;
      updateComposerState();
      return;
    }
    let error = "";
    if (files.length > room) error = `At most ${MAX_IMAGE_ATTACHMENTS} images per message.`;
    for (const file of files.slice(0, room)) {
      if (!IMAGE_TYPES.includes(file.type)) {
        error = "Only PNG, JPEG, GIF, or WebP images are supported.";
        continue;
      }
      if (file.size > MAX_IMAGE_BYTES) {
        error = "Image is too large (10 MB max).";
        continue;
      }
      try {
        const dataUrl = await readFileDataUrl(file);
        state.pendingAttachments.push({
          id: `att-${Date.now()}-${Math.random().toString(16).slice(2)}`,
          name: file.name || "image",
          mime: file.type,
          size: file.size,
          data_url: dataUrl,
        });
      } catch (err) {
        error = err.message || "Couldn't read that image.";
      }
    }
    state.composerError = error;
    renderAttachmentPreview();
    updateComposerState();
    if (!error) els.prompt.focus();
  }

  async function apiBlob(path) {
    const response = await fetch(path, { headers: { Authorization: `Bearer ${state.token}` } });
    if (!response.ok) throw new Error(`media ${response.status}`);
    return URL.createObjectURL(await response.blob());
  }

  function hydrateMessageMedia(root) {
    if (!root) return;
    root.querySelectorAll("img[data-media-id]").forEach((img) => {
      const id = img.dataset.mediaId;
      if (!id || img.dataset.loading) return;
      if (mediaUrlCache.has(id)) {
        const cached = mediaUrlCache.get(id);
        if (cached === null) {
          img.closest(".msg-attachment")?.classList.add("missing");
        } else {
          img.src = cached;
        }
        img.dataset.loading = "done";
        return;
      }
      img.dataset.loading = "loading";
      apiBlob(`/api/agent/media/${encodeURIComponent(id)}`).then((url) => {
        mediaUrlCache.set(id, url);
        img.src = url;
        img.dataset.loading = "done";
      }).catch(() => {
        mediaUrlCache.set(id, null);
        img.dataset.loading = "done";
        img.closest(".msg-attachment")?.classList.add("missing");
      });
    });
  }

  function attachmentMarkup(message) {
    const meta = message.meta && typeof message.meta === "object" ? message.meta : {};
    const attachments = Array.isArray(meta.attachments)
      ? meta.attachments.filter((item) => item && item.kind === "image" && item.id)
      : [];
    if (!attachments.length) return "";
    return `<div class="msg-attachments">${attachments.map((item) => {
      const id = esc(item.id);
      const name = esc(item.name || "image");
      return `<figure class="msg-attachment" data-media-id="${id}" title="${name}">
        <img data-media-id="${id}" alt="${name}" loading="lazy">
        <figcaption>${name}</figcaption>
      </figure>`;
    }).join("")}</div>`;
  }

  function updateComposerState() {
    els.composerError.hidden = !state.composerError;
    els.composerError.textContent = state.composerError;
    const disabled = state.sending;
    els.sendBtn.disabled = disabled;
    els.sendBtn.innerHTML = state.sending
      ? `${icon("send", 14)}<span>Sending…</span>`
      : `${icon("send", 14)}<span>Send</span>`;
    if (els.attachBtn) els.attachBtn.disabled = state.sending;
    els.prompt.placeholder = "Message TemuBot…";
  }

  function autoGrowPrompt() {
    if (!els.prompt) return;
    els.prompt.style.height = "auto";
    els.prompt.style.height = `${Math.min(els.prompt.scrollHeight, 220)}px`;
  }

  // ---- approvals view ------------------------------------------------------

  function renderApprovalsView() {
    const list = filteredApprovals();
    els.approvalsCount.textContent = list.length ? String(list.length) : "";
    document.querySelectorAll("[data-approval-filter]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.approvalFilter === state.approvalFilter));
    });
    const sig = JSON.stringify([
      list,
      state.approvalFilter,
      state.approvalErrors,
      Object.entries(state.busy).filter(([key]) => key.startsWith("approval:")),
      state.loaded.core,
      state.errors.approvals || "",
      state.loading.core,
    ]);
    if (state.signatures.approvalsView === sig) return;
    state.signatures.approvalsView = sig;
    if (state.loading.core && !state.loaded.core && !state.approvalsAll.length) {
      els.approvalsList.innerHTML = '<div class="skeleton" style="height:120px"></div><div class="skeleton" style="height:120px"></div>';
      return;
    }
    if (state.errors.approvals && !state.approvalsAll.length) {
      els.approvalsList.innerHTML = `<div class="form-error">Couldn't load approvals: ${esc(state.errors.approvals)}</div>`;
      return;
    }
    if (!list.length) {
      const emptyCopy = state.approvalFilter === "pending"
        ? "Actions that need a yes show up here with the exact payload before TemuBot runs them."
        : "No approvals match this filter yet.";
      els.approvalsList.innerHTML = `<div class="empty-state"><div class="empty-art">${icon("shield", 20)}</div><div class="empty-title">${state.approvalFilter === "pending" ? "No approvals waiting" : "Nothing here"}</div><div class="empty-copy">${esc(emptyCopy)}</div></div>`;
      return;
    }
    els.approvalsList.innerHTML = list.map((item) => approvalCard(item)).join("");
  }

  // ---- runs view -----------------------------------------------------------

  function renderRunsView() {
    const list = filteredRuns();
    els.runsCount.textContent = list.length ? String(list.length) : "";
    document.querySelectorAll("[data-run-filter]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.runFilter === state.runFilter));
    });
    const convMap = new Map(state.conversations.map((conv) => [conv.id, conv.title]));
    const listSig = JSON.stringify([
      list.map((run) => [run.id, run.status, run.updated_at || run.created_at, run.finished_at, run.error]),
      state.runFilter,
      state.selectedRunId,
      state.loaded.core,
      state.errors.runs || "",
      state.loading.core,
    ]);
    if (state.signatures.runsList !== listSig) {
      state.signatures.runsList = listSig;
      const scroll = els.runsList.scrollTop;
      if (state.loading.core && !state.loaded.core && !state.runs.length) {
        els.runsList.innerHTML = '<div class="skeleton" style="height:54px"></div><div class="skeleton" style="height:54px"></div><div class="skeleton" style="height:54px"></div>';
      } else if (state.errors.runs && !state.runs.length) {
        els.runsList.innerHTML = `<div class="form-error">Couldn't load runs: ${esc(state.errors.runs)}</div>`;
      } else if (!list.length) {
        els.runsList.innerHTML = '<div class="empty-state compact"><div class="empty-title">No runs here</div><div class="empty-copy">Start a task in chat and its runs show up here.</div></div>';
      } else {
        els.runsList.innerHTML = list.map((run) => {
          const convId = run.source_conversation_id || "webchat:main";
          const convTitle = convMap.get(convId) || convId;
          return `<button class="list-row" type="button" role="listitem" data-run-open="${esc(run.id)}" data-active="${Number(state.selectedRunId) === Number(run.id)}">
            <span class="list-row-head"><span class="list-row-id">#${esc(run.id)}</span>${statusChip(run.status)}<span class="list-row-title">${esc(truncate(run.prompt, 80))}</span></span>
            <span class="list-row-meta"><span>${esc(convTitle)}</span><span>${esc(ago(run.finished_at || run.started_at || run.created_at))}</span></span>
          </button>`;
        }).join("");
      }
      els.runsList.scrollTop = scroll;
    }
    renderRunDetail();
  }

  function renderRunDetail() {
    const id = state.selectedRunId;
    const sig = JSON.stringify([
      id,
      state.runDetail,
      state.runAudit,
      state.runDetailLoading,
      state.runDetailError,
      state.busy[`run:${id}`] || "",
    ]);
    if (state.signatures.runDetail === sig) return;
    state.signatures.runDetail = sig;
    if (id == null) {
      els.runDetail.innerHTML = `<div class="detail-empty"><div class="empty-state"><div class="empty-art">${icon("pulse", 20)}</div><div class="empty-title">Pick a run</div><div class="empty-copy">Inspect the prompt, tool calls, and transcript for any run.</div></div></div>`;
      return;
    }
    if (state.runDetailLoading && !state.runDetail) {
      els.runDetail.innerHTML = '<div class="timeline-loading"><div class="skeleton" style="height:44px"></div><div class="skeleton" style="height:120px"></div><div class="skeleton" style="height:80px"></div></div>';
      return;
    }
    if (state.runDetailError && !state.runDetail) {
      els.runDetail.innerHTML = `<div class="empty-state"><div class="empty-art">${icon("alert", 20)}</div><div class="empty-title">Couldn't load run #${esc(id)}</div><div class="empty-copy">${esc(state.runDetailError)}</div><button class="btn" type="button" data-retry-run="${esc(id)}">${icon("refresh", 14)} Retry</button></div>`;
      return;
    }
    const run = state.runDetail;
    if (!run) {
      els.runDetail.innerHTML = `<div class="detail-empty"><div class="empty-state"><div class="empty-copy">Loading run #${esc(id)}…</div></div></div>`;
      return;
    }
    const convId = run.source_conversation_id || "webchat:main";
    const conv = state.conversations.find((item) => item.id === convId);
    const started = parseDate(run.started_at)?.getTime();
    const finished = parseDate(run.finished_at)?.getTime();
    const elapsed = started && finished ? duration(finished - started) : started ? "running" : "-";
    const kv = [
      ["conversation", conv ? conv.title : convId],
      ["created", dateTime(run.created_at)],
      ["started", dateTime(run.started_at)],
      ["finished", dateTime(run.finished_at)],
      ["duration", elapsed],
      ["attempts", run.attempts != null ? String(run.attempts) : "-"],
    ].map(([label, value]) => `<div class="kv"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("");
    const transcript = Array.isArray(run.transcript) ? run.transcript : [];
    const transcriptHtml = transcript.length
      ? transcript.map((entry) => {
          if (!entry || !entry.role) return "";
          if (entry.role === "system") return "";
          const role = entry.role;
          const name = entry.name ? ` · ${entry.name}` : "";
          if (role === "assistant") {
            const calls = Array.isArray(entry.tool_calls) && entry.tool_calls.length
              ? entry.tool_calls.map((call) => {
                  const fn = call.function || call;
                  return `<div class="transcript-tool"><strong>${esc(fn.name || "tool")}</strong>\n${esc(typeof fn.arguments === "string" ? fn.arguments : JSON.stringify(fn.arguments || {}, null, 2))}</div>`;
                }).join("")
              : "";
            const content = entry.content ? `<div class="transcript-content">${renderMarkdown(entry.content)}</div>` : "";
            if (!content && !calls) return "";
            return `<div class="transcript-item"><div class="transcript-role">assistant</div>${content}${calls}</div>`;
          }
          const text = entry.content == null ? "" : typeof entry.content === "string" ? entry.content : JSON.stringify(entry.content, null, 2);
          if (role === "tool") {
            return `<div class="transcript-item"><div class="transcript-role">tool result${esc(name)}</div><div class="transcript-tool">${esc(text)}</div></div>`;
          }
          return `<div class="transcript-item"><div class="transcript-role">${esc(role)}${esc(name)}</div><div class="transcript-content">${role === "user" ? esc(text) : renderMarkdown(text)}</div></div>`;
        }).join("")
      : '<div class="empty-copy">No transcript stored for this run.</div>';
    const auditHtml = state.runAudit.length
      ? `<table class="audit-table"><thead><tr><th>tool</th><th>risk</th><th>decision</th><th>time</th><th>result</th></tr></thead><tbody>${state.runAudit.map((row) => `<tr>
          <td>${esc(row.tool)}</td>
          <td>${esc(row.risk || "-")}</td>
          <td>${esc(row.decision || "-")}</td>
          <td>${esc(duration(row.duration_ms))}</td>
          <td>${esc(row.error || truncate(row.result || "", 100) || "ok")}</td>
        </tr>`).join("")}</tbody></table>`
      : '<div class="empty-copy">No audit rows yet.</div>';
    els.runDetail.innerHTML = `
      <div class="detail-head">
        <div class="detail-title"><h3>Run #${esc(run.id)}</h3>${statusChip(run.status)}</div>
        <div class="detail-actions">
          <button class="btn btn-quiet" type="button" data-open-conversation="${esc(convId)}">${icon("chat", 14)} Open session</button>
        </div>
      </div>
      ${run.error ? `<p class="form-error" style="margin-top:10px">${esc(run.error)}</p>` : ""}
      <section class="detail-section"><h4>Prompt</h4><div class="detail-prompt">${esc(run.prompt || "")}</div></section>
      <section class="detail-section"><h4>Details</h4><div class="kv-grid">${kv}</div></section>
      <section class="detail-section"><h4>Transcript</h4><div class="transcript">${transcriptHtml}</div></section>
      <section class="detail-section"><h4>Tool audit</h4>${auditHtml}</section>`;
  }

  // ---- jobs view -----------------------------------------------------------

  function renderJobsView() {
    const list = filteredJobs();
    els.jobsCount.textContent = list.length ? String(list.length) : "";
    document.querySelectorAll("[data-job-filter]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.jobFilter === state.jobFilter));
    });
    const listSig = JSON.stringify([
      list,
      state.jobFilter,
      state.selectedJobId,
      state.loaded.core,
      state.errors.jobs || "",
      state.loading.core,
      state.busy.job || "",
    ]);
    if (state.signatures.jobsList !== listSig) {
      state.signatures.jobsList = listSig;
      const scroll = els.jobsList.scrollTop;
      if (state.loading.core && !state.loaded.core && !state.jobs.length) {
        els.jobsList.innerHTML = '<div class="skeleton" style="height:54px"></div><div class="skeleton" style="height:54px"></div><div class="skeleton" style="height:54px"></div>';
      } else if (state.errors.jobs && !state.jobs.length) {
        els.jobsList.innerHTML = `<div class="form-error">Couldn't load jobs: ${esc(state.errors.jobs)}</div>`;
      } else if (!list.length) {
        els.jobsList.innerHTML = '<div class="empty-state compact"><div class="empty-title">No coding jobs</div><div class="empty-copy">Ask TemuBot to edit a project and the job shows up here.</div></div>';
      } else {
        els.jobsList.innerHTML = list.map((job) => {
          const input = job.input && typeof job.input === "object" ? job.input : {};
          const repoName = input.repo ? shortPath(input.repo).split("/").pop() : job.kind || "job";
          return `<button class="list-row" type="button" role="listitem" data-job-open="${esc(job.id)}" data-active="${Number(state.selectedJobId) === Number(job.id)}">
            <span class="list-row-head"><span class="list-row-id">#${esc(job.id)}</span>${statusChip(job.status)}<span class="list-row-title">${esc(repoName)}</span></span>
            <span class="list-row-preview">${esc(truncate(input.instruction || job.error || "No instruction", 110))}</span>
            <span class="list-row-meta"><span>${esc(ago(job.updated_at || job.created_at))}</span><span>${esc(job.kind || "coding")}</span></span>
          </button>`;
        }).join("");
      }
      els.jobsList.scrollTop = scroll;
    }
    renderJobDetail();
  }

  function renderJobDetail() {
    const job = selectedJob();
    const sig = JSON.stringify([
      job,
      state.selectedJobId,
      state.busy.job || "",
      state.jobActionError || "",
    ]);
    if (state.signatures.jobDetail === sig) return;
    state.signatures.jobDetail = sig;
    if (!job) {
      els.jobDetail.innerHTML = `<div class="detail-empty"><div class="empty-state"><div class="empty-art">${icon("branch", 20)}</div><div class="empty-title">Pick a coding job</div><div class="empty-copy">Review files, diffs, worker output, and merge the branch when it looks right.</div></div></div>`;
      return;
    }
    const input = job.input && typeof job.input === "object" ? job.input : {};
    const result = job.result && typeof job.result === "object" ? job.result : {};
    const files = Array.isArray(result.changed_files) ? result.changed_files : [];
    const allowed = Array.isArray(input.allowed_paths) ? input.allowed_paths : [];
    const supervisor = result.supervisor && typeof result.supervisor === "object" ? result.supervisor : null;
    const supervisorMessages = supervisor && Array.isArray(supervisor.messages) ? supervisor.messages : [];
    const supervisorHtml = supervisorMessages.length
      ? `<section class="detail-section"><h4>Review · ${esc(supervisor.turns != null ? supervisor.turns : supervisorMessages.length)} turn${Number(supervisor.turns) === 1 ? "" : "s"}${supervisor.interrupts ? ` · ${esc(supervisor.interrupts)} interrupt${Number(supervisor.interrupts) === 1 ? "" : "s"}` : ""}</h4><div class="transcript">${supervisorMessages.map((item) => {
          const role = item.role === "director" ? "engineer" : "coding engine";
          return `<div class="transcript-item"><div class="transcript-role">${esc(role)}${item.kind ? ` · ${esc(item.kind)}` : ""}</div><div class="transcript-content">${esc(item.text || "")}</div></div>`;
        }).join("")}</div></section>`
      : "";
    const merged = Boolean(result.merged);
    const busy = state.busy.job || "";
    const actions = [];
    if (ACTIVE_JOB.has(job.status)) actions.push(`<button class="btn btn-danger" type="button" data-cancel-job="${esc(job.id)}"${busy ? " disabled" : ""}>${icon("stop", 14)} ${busy ? "Cancelling…" : "Cancel job"}</button>`);
    if (job.status === "done" && result.commit && !merged) actions.push(`<button class="btn btn-primary" type="button" data-merge-job="${esc(job.id)}"${busy ? " disabled" : ""}>${icon("branch", 14)} ${busy ? "Merging…" : "Merge branch"}</button>`);
    const data = [
      ["repo", shortPath(input.repo || "-")],
      ["engine", result.engine || "opencode-cli"],
      ["branch", result.branch || "-"],
      ["base", result.base_commit ? result.base_commit.slice(0, 10) : "-"],
      ["commit", result.commit ? result.commit.slice(0, 10) : "-"],
      ["worktree", result.worktree ? shortPath(result.worktree) : "-"],
    ].map(([label, value]) => `<div class="kv"><dt>${esc(label)}</dt><dd class="mono">${esc(value)}</dd></div>`).join("");
    els.jobDetail.innerHTML = `
      <div class="detail-head">
        <div class="detail-title"><h3>Job #${esc(job.id)}</h3>${statusChip(job.status)}${merged ? statusChip("merged", "merged") : ""}<span class="chip">${esc(job.kind || "coding")}</span></div>
        <div class="detail-actions">${actions.join("") || '<button class="btn btn-quiet" type="button" data-open-conversation="webchat:main">' + icon("chat", 14) + " Open session</button>"}</div>
      </div>
      ${job.error ? `<p class="form-error" style="margin-top:10px">${esc(job.error)}</p>` : ""}
      <section class="detail-section"><h4>Instruction</h4><div class="detail-prompt">${esc(input.instruction || "No instruction recorded.")}</div></section>
      ${supervisorHtml}
      <section class="detail-section"><h4>Worktree</h4><div class="kv-grid">${data}</div></section>
      ${allowed.length ? `<section class="detail-section"><h4>Allowed paths</h4><div class="file-chips">${allowed.map((item) => `<span class="file-chip">${esc(item)}</span>`).join("")}</div></section>` : ""}
      ${files.length ? `<section class="detail-section"><h4>Changed files · ${files.length}</h4><div class="file-chips">${files.map((file) => `<span class="file-chip">${esc(file)}</span>`).join("")}</div></section>` : ""}
      ${result.diff_stat ? `<section class="detail-section"><h4>Diff stat</h4><pre class="transcript-tool">${esc(result.diff_stat)}</pre></section>` : ""}
      <section class="detail-section"><h4>Diff</h4>${result.diff ? parseDiff(result.diff) : '<div class="diff-empty">No diff recorded for this job.</div>'}</section>
      ${result.output_tail ? `<section class="detail-section"><h4>Worker output</h4><details class="activity-details" open><summary>tail</summary><pre class="activity-pre">${esc(result.output_tail)}</pre></details></section>` : ""}
      <section class="detail-section"><h4>Timestamps</h4><dl class="inspector-kv"><div><dt>created</dt><dd>${esc(dateTime(job.created_at))}</dd></div><div><dt>updated</dt><dd>${esc(dateTime(job.updated_at))}</dd></div></dl></section>`;
  }

  // ---- tools view ----------------------------------------------------------

  function renderToolsView() {
    const loading = state.loading.tools && !state.loaded.tools;
    const query = (state.toolSearch || "").trim().toLowerCase();
    const servers = (state.mcp || []).filter((server) => {
      if (!query) return true;
      return `${server.name} ${server.transport} ${server.status}`.toLowerCase().includes(query);
    });
    const tools = (state.tools || []).filter((tool) => {
      if (!query) return true;
      return `${tool.name} ${tool.description || ""} ${tool.source || ""}`.toLowerCase().includes(query);
    });
    els.mcpCount.textContent = servers.length ? String(servers.length) : "";
    els.toolListCount.textContent = tools.length ? String(tools.length) : "";
    els.toolsCount.textContent = tools.length ? `${tools.length} of ${state.tools.length}` : "";
    els.mcpError.hidden = !state.mcpError;
    els.mcpError.textContent = state.mcpError;
    els.toolsError.hidden = !state.toolsError;
    els.toolsError.textContent = state.toolsError;
    const mcpSig = JSON.stringify([servers, loading, state.mcpError, state.busy]);
    if (state.signatures.mcpList !== mcpSig) {
      state.signatures.mcpList = mcpSig;
      if (loading) els.mcpList.innerHTML = '<div class="skeleton" style="height:78px"></div><div class="skeleton" style="height:78px"></div>';
      else if (state.mcpError && !state.mcp.length) els.mcpList.innerHTML = "";
      else if (!servers.length) els.mcpList.innerHTML = `<div class="empty-state compact"><div class="empty-copy">${query ? "No MCP servers match this search." : "No MCP servers configured yet."}</div></div>`;
      else {
        els.mcpList.innerHTML = servers.map((server) => {
          const refreshKey = `mcp-refresh:${server.name}`;
          const deleteKey = `mcp-delete:${server.name}`;
          const busy = state.busy[refreshKey] || state.busy[deleteKey] || "";
          const toolCount = (server.tools || []).length;
          return `<article class="mcp-card" data-enabled="${server.enabled !== false}" data-mcp-server="${esc(server.name)}">
            <div class="mcp-head">
              <span class="mcp-name">${esc(server.name)}</span>
              <span class="chip">${esc(server.transport || "stdio")}</span>
              ${statusChip(server.status || "unchecked")}
              <span class="count">${toolCount} tool${toolCount === 1 ? "" : "s"}</span>
              ${server.enabled === false ? '<span class="chip">off</span>' : ""}
            </div>
            ${server.error ? `<p class="form-error" style="margin-top:7px">${esc(server.error)}</p>` : ""}
            ${server.command ? `<p class="mcp-meta mono">${esc(shortPath(server.command))} ${esc((server.args || []).join(" "))}</p>` : server.url ? `<p class="mcp-meta mono">${esc(server.url)}</p>` : ""}
            <div class="mcp-actions">
              <button class="btn btn-quiet" type="button" data-mcp-refresh="${esc(server.name)}" aria-label="Refresh server ${esc(server.name)}"${busy ? " disabled" : ""}>${icon("refresh", 13)} ${busy === refreshKey ? "refreshing…" : "refresh"}</button>
              <button class="btn btn-quiet" type="button" data-mcp-delete="${esc(server.name)}" aria-label="Delete server ${esc(server.name)}"${busy ? " disabled" : ""}>${icon("trash", 13)} ${busy === deleteKey ? "deleting…" : "delete"}</button>
            </div>
          </article>`;
        }).join("");
      }
    }
    const toolsSig = JSON.stringify([tools, loading, state.toolsError, state.busy, state.tools.length]);
    if (state.signatures.toolsList !== toolsSig) {
      state.signatures.toolsList = toolsSig;
      if (loading) els.toolsList.innerHTML = '<div class="skeleton" style="height:64px"></div><div class="skeleton" style="height:64px"></div><div class="skeleton" style="height:64px"></div>';
      else if (state.toolsError && !state.tools.length) els.toolsList.innerHTML = "";
      else if (!tools.length) els.toolsList.innerHTML = `<div class="empty-state compact"><div class="empty-copy">${query ? "No tools match this search." : "No tools discovered yet."}</div></div>`;
      else {
        els.toolsList.innerHTML = tools.map((tool) => {
          const isMcp = Boolean(tool.server && tool.tool);
          const busyKey = `mcp-tool:${tool.server}:${tool.tool}`;
          const busy = state.busy[busyKey];
          const enabled = tool.enabled !== false;
          return `<article class="tool-row" data-tool-name="${esc(tool.name)}" data-tool-source="${esc(tool.source || "builtin")}">
            <div class="tool-head">
              <span class="mono-name">${esc(tool.name)}</span>
              ${riskBadge(tool.risk)}
              <span class="tool-source">${esc(tool.source || "builtin")}</span>
              ${!enabled ? '<span class="chip">off</span>' : ""}
              ${isMcp ? `<button class="switch tool-toggle" type="button" role="switch" aria-checked="${enabled}" data-toggle-tool-server="${esc(tool.server)}" data-toggle-tool-name="${esc(tool.tool)}" data-toggle-to="${enabled ? "false" : "true"}" aria-label="${enabled ? "Disable" : "Enable"} tool ${esc(tool.name)}"${busy ? " disabled" : ""}>${busy ? "saving…" : enabled ? "on" : "off"}</button>` : ""}
            </div>
            <p class="tool-desc">${esc(tool.description || "No description.")}</p>
          </article>`;
        }).join("");
      }
    }
  }

  // ---- memory view ---------------------------------------------------------

  function renderMemoryView() {
    const query = (state.memoryQuery || "").trim().toLowerCase();
    const items = (state.memory || []).filter((item) => {
      if (!query) return true;
      return `${item.content} ${item.scope || ""} ${item.source || ""}`.toLowerCase().includes(query);
    });
    els.memoryCount.textContent = items.length ? `${items.length}${items.length !== state.memory.length ? ` of ${state.memory.length}` : ""}` : "";
    els.memoryError.hidden = !state.memoryError;
    els.memoryError.textContent = state.memoryError;
    const sig = JSON.stringify([items, state.memoryQuery, state.loading.memory, state.errors.memory || "", state.busy, state.loaded.memory]);
    if (state.signatures.memoryList === sig) return;
    state.signatures.memoryList = sig;
    if (state.loading.memory && !state.loaded.memory) {
      els.memoryList.innerHTML = '<div class="skeleton" style="height:72px"></div><div class="skeleton" style="height:72px"></div>';
      return;
    }
    if (state.errors.memory && !state.memory.length) {
      els.memoryList.innerHTML = `<div class="form-error">Couldn't load memory: ${esc(state.errors.memory)}</div>`;
      return;
    }
    if (!items.length) {
      els.memoryList.innerHTML = `<div class="empty-state"><div class="empty-art">${icon("book", 20)}</div><div class="empty-title">${query ? "No memories match" : "No memories yet"}</div><div class="empty-copy">Add a fact below or tell TemuBot to remember something in chat.</div></div>`;
      return;
    }
    els.memoryList.innerHTML = items.map((item) => {
      const busy = state.busy[`memory:${item.id}`];
      return `<article class="card" data-memory-id="${esc(item.id)}">
        <div class="card-head"><span class="chip">${esc(item.scope || "owner")}</span><span class="card-meta">${esc(item.source || "")}${item.source ? " · " : ""}${esc(ago(item.updated_at || item.created_at))}</span></div>
        <p class="card-text" style="margin-top:6px">${esc(item.content)}</p>
        <div class="card-actions"><button class="btn btn-quiet" type="button" data-delete-memory="${esc(item.id)}" aria-label="Delete memory: ${esc(truncate(item.content, 50))}"${busy ? " disabled" : ""}>${icon("trash", 13)} ${busy ? "deleting…" : "delete"}</button></div>
      </article>`;
    }).join("");
  }

  // ---- automations view ----------------------------------------------------

  function renderAutomationsView() {
    els.remindersCount.textContent = state.reminders.length ? String(state.reminders.length) : "";
    els.routinesCount.textContent = state.routines.length ? String(state.routines.length) : "";
    els.reminderError.hidden = !state.reminderError;
    els.reminderError.textContent = state.reminderError;
    els.routineError.hidden = !state.routineError;
    els.routineError.textContent = state.routineError;
    const loading = state.loading.automations && !state.loaded.automations;
    const reminderSig = JSON.stringify([state.reminders, loading, state.errors.reminders || "", state.busy, state.loaded.automations]);
    if (state.signatures.remindersList !== reminderSig) {
      state.signatures.remindersList = reminderSig;
      if (loading) els.remindersList.innerHTML = '<div class="skeleton" style="height:64px"></div><div class="skeleton" style="height:64px"></div>';
      else if (state.errors.reminders && !state.reminders.length) els.remindersList.innerHTML = `<div class="form-error">Couldn't load reminders: ${esc(state.errors.reminders)}</div>`;
      else if (!state.reminders.length) els.remindersList.innerHTML = '<div class="empty-state compact"><div class="empty-copy">No reminders yet. Set one above.</div></div>';
      else {
        els.remindersList.innerHTML = state.reminders.map((item) => {
          const pending = item.status === "pending";
          const busy = state.busy[`reminder:${item.id}`];
          return `<article class="card" data-reminder-id="${esc(item.id)}" data-status="${esc(item.status)}">
            <div class="card-head">${statusChip(item.status)}<span class="card-meta">due ${esc(dateTime(item.due_at))}${pending ? ` · ${esc(expiryText(item.due_at).replace("expires in", "in"))}` : ""}</span></div>
            <p class="card-text" style="margin-top:5px">${esc(item.text)}</p>
            ${pending ? `<div class="card-actions"><button class="btn btn-quiet" type="button" data-cancel-reminder="${esc(item.id)}"${busy ? " disabled" : ""}>${icon("x", 13)} ${busy ? "cancelling…" : "cancel"}</button></div>` : ""}
          </article>`;
        }).join("");
      }
    }
    const routineSig = JSON.stringify([state.routines, loading, state.errors.routines || "", state.busy, state.loaded.automations]);
    if (state.signatures.routinesList !== routineSig) {
      state.signatures.routinesList = routineSig;
      if (loading) els.routinesList.innerHTML = '<div class="skeleton" style="height:74px"></div><div class="skeleton" style="height:74px"></div>';
      else if (state.errors.routines && !state.routines.length) els.routinesList.innerHTML = `<div class="form-error">Couldn't load routines: ${esc(state.errors.routines)}</div>`;
      else if (!state.routines.length) els.routinesList.innerHTML = '<div class="empty-state compact"><div class="empty-copy">No routines yet. Add a schedule above.</div></div>';
      else {
        els.routinesList.innerHTML = state.routines.map((item) => {
          const enabled = Boolean(item.enabled);
          const toggleBusy = state.busy[`routine-toggle:${item.id}`];
          const runBusy = state.busy[`routine-run:${item.id}`];
          const deleteBusy = state.busy[`routine-delete:${item.id}`];
          const meta = [];
          meta.push(item.next_run_at ? `next ${dateTime(item.next_run_at)}` : "no next run");
          if (item.last_run_at) meta.push(`last ${ago(item.last_run_at)}`);
          return `<article class="card" data-routine-id="${esc(item.id)}">
            <div class="card-head">
              <span class="card-title">${esc(item.name)}</span>
              <span class="chip mono">${esc(item.schedule || "")}</span>
              <button class="switch" type="button" role="switch" aria-checked="${enabled}" aria-label="${enabled ? "Pause" : "Enable"} routine ${esc(item.name)}" data-toggle-routine="${esc(item.id)}"${toggleBusy ? " disabled" : ""}>${toggleBusy ? "saving…" : enabled ? "on" : "off"}</button>
            </div>
            <p class="card-text" style="margin-top:6px">${esc(truncate(item.prompt || "", 220))}</p>
            <p class="card-meta" style="margin-top:5px">${esc(meta.join(" · "))}</p>
            <div class="card-actions">
              <button class="btn btn-quiet" type="button" data-run-routine="${esc(item.id)}"${runBusy ? " disabled" : ""}>${icon("play", 13)} ${runBusy ? "starting…" : "run now"}</button>
              <button class="btn btn-quiet" type="button" data-delete-routine="${esc(item.id)}"${deleteBusy ? " disabled" : ""}>${icon("trash", 13)} ${deleteBusy ? "deleting…" : "delete"}</button>
            </div>
          </article>`;
        }).join("");
      }
    }
  }

  // ---- actions -------------------------------------------------------------

  async function refresh(options = {}) {
    await refreshInternal({ initial: Boolean(options.initial), forceView: false });
  }

  const refreshInternal = async ({ initial = false, forceView = false } = {}) => {
    if (!state.authed) return;
    if (state.refreshing) {
      state.refreshQueued = true;
      return;
    }
    state.refreshing = true;
    stopPollingTimer();
    if (initial) state.loading.core = true;
    const activeId = state.activeConversationId;
    const replacing = state.messagesConversation !== activeId;
    if (replacing) state.messagesLoading = true;
    if (state.view === "tools" && !state.loaded.tools) state.loading.tools = true;
    if (state.view === "memory" && !state.loaded.memory) state.loading.memory = true;
    if (state.view === "automations" && !state.loaded.automations) state.loading.automations = true;
    const eventsPath = state.lastEventId
      ? `/api/agent/events?after=${encodeURIComponent(state.lastEventId)}&limit=200`
      : "/api/agent/events?after=0&limit=200&tail=1";
    const convPath = `/api/agent/conversations?limit=100${state.includeArchived ? "&include_archived=1" : ""}`;
    const msgPath = `/api/agent/messages?conversation_id=${encodeURIComponent(activeId)}&after=${replacing ? 0 : state.lastMessageId}&limit=200`;
    const requests = [
      ["status", () => api("/api/agent/status")],
      ["conversations", () => api(convPath)],
      ["approvals", () => api("/api/agent/approvals?limit=100")],
      ["runs", () => api("/api/agent/runs?limit=60")],
      ["jobs", () => api("/api/agent/jobs?limit=60")],
      ["events", () => api(eventsPath)],
      ["messages", () => api(msgPath)],
      ["projects", () => api("/api/agent/projects")],
      ["presence", () => api("/api/presence")],
    ];
    if (state.view === "tools") {
      requests.push(["mcp", () => api("/api/agent/mcp")]);
      requests.push(["tools", () => api("/api/agent/tools")]);
    } else if (state.view === "memory") {
      requests.push(["memory", () => api("/api/agent/memory?limit=200")]);
    } else if (state.view === "automations") {
      requests.push(["reminders", () => api("/api/agent/reminders")]);
      requests.push(["routines", () => api("/api/agent/routines")]);
    }
    let results;
    try {
      results = await Promise.allSettled(requests.map(([, fn]) => fn()));
    } catch (error) {
      results = [];
    }
    if (!state.authed) {
      state.refreshing = false;
      return;
    }
    const anyOk = results.some((item) => item.status === "fulfilled");
    const networkFailed = results.some((item) => item.status === "rejected" && item.reason && item.reason.status === 0);
    if (anyOk) state.offline = false;
    else if (networkFailed) state.offline = true;
    let authLost = false;
    results.forEach((result, index) => {
      const key = requests[index][0];
      if (result.status === "rejected") {
        const error = result.reason || new Error("Request failed");
        if (error.status === 401) {
          authLost = true;
          return;
        }
        state.errors[key] = errorMessage(error);
        if (key === "messages") {
          state.messagesLoading = false;
          state.messagesError = errorMessage(error);
        }
        if (key === "memory") state.memoryError = errorMessage(error);
        if (key === "mcp") state.mcpError = errorMessage(error);
        if (key === "tools") state.toolsError = errorMessage(error);
        return;
      }
      state.errors[key] = "";
      const data = result.value || {};
      if (key === "status") state.status = data;
      else if (key === "presence") state.presence = data;
      else if (key === "conversations") state.conversations = data.items || [];
      else if (key === "approvals") state.approvalsAll = data.items || [];
      else if (key === "runs") state.runs = data.items || [];
      else if (key === "jobs") state.jobs = data.items || [];
      else if (key === "events") {
        const incoming = data.items || [];
        if (incoming.length) {
          state.events = mergeById(state.events, incoming).slice(-500);
          for (const item of incoming) {
            const id = Number(item.id);
            if (Number.isFinite(id)) state.lastEventId = Math.max(state.lastEventId, id);
          }
        }
      } else if (key === "messages") {
        if (state.activeConversationId !== activeId) return;
        const incoming = data.items || [];
        if (replacing) {
          state.messages = incoming;
          state.messagesConversation = activeId;
        } else if (incoming.length) {
          state.messages = mergeById(state.messages, incoming);
        }
        for (const item of incoming) {
          const id = Number(item.id);
          if (Number.isFinite(id)) state.lastMessageId = Math.max(state.lastMessageId, id);
        }
        state.messagesLoading = false;
        state.messagesError = "";
      } else if (key === "mcp") {
        state.mcp = data.items || [];
        state.mcpError = "";
        state.loaded.tools = true;
        state.loading.tools = false;
      } else if (key === "tools") {
        state.tools = data.items || [];
        state.toolsError = "";
        state.loaded.tools = true;
        state.loading.tools = false;
      } else if (key === "memory") {
        state.memory = data.items || [];
        state.memoryError = "";
        state.loaded.memory = true;
        state.loading.memory = false;
      } else if (key === "reminders") {
        state.reminders = data.items || [];
        state.errors.reminders = "";
        state.loaded.automations = true;
        state.loading.automations = false;
      } else if (key === "routines") {
        state.routines = data.items || [];
        state.errors.routines = "";
        state.loaded.automations = true;
        state.loading.automations = false;
      } else if (key === "projects") {
        state.projects = {
          allowed_roots: data.allowed_roots || [],
          projects: data.projects || [],
        };
      }
    });
    if (authLost) {
      state.refreshing = false;
      if (state.refreshQueued) {
        state.refreshQueued = false;
        setTimeout(() => refreshInternal({ initial, forceView: true }), 0);
      }
      return;
    }
    state.loaded.core = true;
    state.loading.core = false;
    state.loading.tools = false;
    state.loading.memory = false;
    state.loading.automations = false;
    if (state.view === "runs") {
      if (state.selectedRunId == null && state.runs.length) {
        state.selectedRunId = filteredRuns()[0]?.id || state.runs[0].id;
        replaceUrl();
      }
      if (state.selectedRunId != null) {
        const exists = state.runs.some((run) => Number(run.id) === Number(state.selectedRunId));
        if (!exists && state.runs.length) {
          state.selectedRunId = filteredRuns()[0]?.id || state.runs[0].id;
          replaceUrl();
        }
        if (state.selectedRunId != null) {
          await loadRunDetail(state.selectedRunId, { background: Boolean(state.runDetail) && !forceView });
        }
      }
    }
    if (state.view === "jobs") {
      if (state.selectedJobId == null && state.jobs.length) {
        state.selectedJobId = filteredJobs()[0]?.id || state.jobs[0].id;
        replaceUrl();
      }
      if (state.selectedJobId != null && !state.jobs.some((job) => Number(job.id) === Number(state.selectedJobId)) && state.jobs.length) {
        state.selectedJobId = filteredJobs()[0]?.id || state.jobs[0].id;
        replaceUrl();
      }
    }
    state.lastSync = Date.now();
    state.refreshing = false;
    renderAll();
    schedulePoll();
    if (state.refreshQueued) {
      state.refreshQueued = false;
      setTimeout(() => refreshInternal({ initial, forceView: true }), 0);
    }
  };

  async function sendMessage(event) {
    if (event) event.preventDefault();
    if (state.sending) return;
    const text = els.prompt.value.trim();
    const pendingImages = state.pendingAttachments.slice();
    if (!text && !pendingImages.length) {
      state.composerError = "Write a message first.";
      updateComposerState();
      els.prompt.focus();
      return;
    }
    state.sending = true;
    state.composerError = "";
    updateComposerState();
    const conv = activeConversation();
    const channel = conv && conv.channel === "telegram" ? "telegram" : "webchat";
    try {
      const body = {
        text,
        channel,
        conversation_id: state.activeConversationId,
      };
      if (pendingImages.length) {
        body.images = pendingImages.map((item) => ({ name: item.name, data_url: item.data_url }));
      }
      const result = await api("/api/agent/message", {
        method: "POST",
        body,
      });
      if (result && result.ignored && !result.approval_resolved && !result.command) {
        toast("Agent is paused or ignored that message. Resume it before sending.", "error");
      }
      if (result && result.message_id != null) {
        const id = Number(result.message_id);
        if (Number.isFinite(id) && !state.messages.some((msg) => Number(msg.id) === id)) {
          state.messages.push({
            id,
            conversation_id: state.activeConversationId,
            role: "owner",
            text: text || "[image attached]",
            created_at: new Date().toISOString(),
            channel,
            run_id: result.run_id == null ? null : result.run_id,
            meta: result.attachments && result.attachments.length ? { attachments: result.attachments } : {},
          });
          state.messages.sort((a, b) => Number(a.id) - Number(b.id));
          state.lastMessageId = Math.max(state.lastMessageId, id);
        }
      }
      els.prompt.value = "";
      state.pendingAttachments = [];
      renderAttachmentPreview();
      autoGrowPrompt();
      writeDraft(state.activeConversationId, "");
      state.scrollOnRender = true;
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status === 401) return;
      state.composerError = `Couldn't send: ${errorMessage(error)}`;
      toast(state.composerError, "error");
    } finally {
      state.sending = false;
      updateComposerState();
      els.prompt.focus();
    }
  }

  async function resolveApproval(id, decision) {
    const key = `approval:${id}`;
    if (state.busy[key]) return;
    const item = state.approvalsAll.find((entry) => String(entry.id) === String(id));
    state.busy[key] = decision;
    delete state.approvalErrors[id];
    renderAll();
    try {
      const result = await api("/api/agent/approvals/resolve", {
        method: "POST",
        body: { id, decision },
      });
      const expected = decision === "approve" ? "approved" : "denied";
      const status = result && result.approval ? result.approval.status : "";
      if (status && status !== expected) {
        toast(`Approval is ${status}; nothing ran.`, "error");
      } else {
        const code = (result.approval && result.approval.code) || (item && item.code) || "";
        toast(decision === "approve" ? `Approved ${code}.`.trim() : `Denied ${code}.`.trim(), "ok");
      }
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status === 401) return;
      if (error.status === 409) {
        toast(error.message, "error");
        await refreshInternal({ forceView: true });
      } else {
        state.approvalErrors[id] = `Couldn't ${decision}: ${errorMessage(error)}`;
        toast(state.approvalErrors[id], "error");
        renderAll();
      }
    }
  }

  async function togglePause() {
    if (!state.status) return;
    const next = !state.status.paused;
    els.pauseToggle.disabled = true;
    try {
      await api("/api/agent/pause", { method: "POST", body: { paused: next } });
      toast(next ? "Agent paused." : "Agent resumed.", next ? "info" : "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't ${next ? "pause" : "resume"}: ${errorMessage(error)}`, "error");
    } finally {
      els.pauseToggle.disabled = false;
    }
  }

  async function setYolo(enabled) {
    if (!state.status || state.busy.yolo) return;
    state.busy.yolo = true;
    try {
      const result = await api("/api/agent/yolo", { method: "POST", body: { yolo: enabled } });
      const autoApproved = Number(result && result.auto_approved ? result.auto_approved : 0);
      if (enabled) {
        toast(autoApproved ? `YOLO mode on. Auto-approved ${autoApproved} waiting; sends still ask.` : "YOLO mode on. Local approvals auto-approve; sends still ask.", "info");
      } else {
        toast("YOLO mode off. Approvals gated again.", "ok");
      }
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't toggle YOLO mode: ${errorMessage(error)}`, "error");
    } finally {
      delete state.busy.yolo;
    }
  }

  async function stopAll({ confirm = true } = {}) {
    const runs = activeRuns().length;
    const jobs = activeJobs().length;
    if (!runs && !jobs) {
      toast("Nothing is running.");
      return;
    }
    if (confirm) {
      const ok = await confirmDialog({
        title: "Stop active work?",
        copy: `Cancel ${runs} run(s) and ${jobs} job(s). Pending approvals are denied and running coding workers stop.`,
        okLabel: "Stop all",
        danger: true,
      });
      if (!ok) return;
    }
    try {
      const result = await api("/api/agent/stop", { method: "POST", body: {} });
      toast(`Stopped ${result.cancelled_runs || 0} run(s) and ${result.cancelled_jobs || 0} job(s).`, "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't stop work: ${errorMessage(error)}`, "error");
    }
  }

  async function newSession() {
    try {
      const result = await api("/api/agent/conversations", { method: "POST", body: {} });
      const item = result.item;
      if (item) {
        state.conversations = [item, ...state.conversations.filter((conv) => conv.id !== item.id)];
        state.activeConversationId = item.id;
        state.messages = [];
        state.lastMessageId = 0;
        state.messagesConversation = null;
        state.messagesLoading = true;
        try {
          localStorage.setItem(LAST_CONV_KEY, item.id);
        } catch (error) {
          // ignore
        }
        state.view = "chat";
        state.sidebarOpen = false;
        closeMobileDrawers();
        loadDraftForActive();
        pushUrl();
        state.scrollOnRender = true;
        renderAll();
        await refreshInternal({ forceView: true });
        els.prompt.focus();
        toast("New session ready.", "ok");
      }
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't create session: ${errorMessage(error)}`, "error");
    }
  }

  async function selectConversation(convId) {
    if (!convId) return;
    if (convId === state.activeConversationId && state.view === "chat") {
      state.sidebarOpen = false;
      renderShellState();
      return;
    }
    state.activeConversationId = convId;
    state.view = "chat";
    state.messages = [];
    state.lastMessageId = 0;
    state.messagesConversation = null;
    state.messagesLoading = true;
    state.messagesError = "";
    state.composerError = "";
    state.renderedConversation = null;
    state.scrollOnRender = true;
    try {
      localStorage.setItem(LAST_CONV_KEY, convId);
    } catch (error) {
      // ignore
    }
    loadDraftForActive();
    pushUrl();
    closeMobileDrawers();
    renderAll();
    await refreshInternal({ forceView: true });
    await ensureViewData("chat");
  }

  async function updateConversation(convId, updates, message = "") {
    try {
      await api("/api/agent/conversations", { method: "POST", body: { id: convId, ...updates } });
      if (message) toast(message, "ok");
      if (updates.archived === true && convId === state.activeConversationId) {
        const next = state.conversations.find((conv) => conv.id !== convId && !conv.archived) || { id: "webchat:main" };
        state.activeConversationId = next.id;
        state.messages = [];
        state.lastMessageId = 0;
        state.messagesConversation = null;
        state.messagesLoading = true;
        try {
          localStorage.setItem(LAST_CONV_KEY, next.id);
        } catch (error) {
          // ignore
        }
        loadDraftForActive();
        replaceUrl();
      }
      state.signatures.sidebar = null;
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't update session: ${errorMessage(error)}`, "error");
    }
  }

  async function togglePin(convId) {
    const conv = state.conversations.find((item) => item.id === convId);
    if (!conv) return;
    await updateConversation(convId, { pinned: !conv.pinned }, conv.pinned ? "Session unpinned." : "Session pinned.");
  }

  async function toggleArchive(convId, archived) {
    await updateConversation(convId, { archived }, archived ? "Session archived." : "Session restored.");
  }

  async function setView(view, { push = true, skipLoad = false } = {}) {
    const next = allowedView(view);
    const changed = next !== state.view;
    state.view = next;
    state.sidebarOpen = false;
    closeMobileDrawers();
    if (next === "chat" && state.inspectorOpen) {
      // keep inspector state
    }
    if (push) {
      if (changed) pushUrl();
      else replaceUrl();
    }
    renderAll();
    if (!skipLoad) await ensureViewData(next);
  }

  function closeMobileDrawers() {
    if (state.sidebarOpen) state.sidebarOpen = false;
    if (window.innerWidth <= 1240 && state.inspectorOpen && state.view === "chat") {
      // leave inspector open if opened intentionally; backdrop closes it
    }
    renderShellState();
  }

  function openRenameDialog(convId = null) {
    const conv = convId ? state.conversations.find((item) => item.id === convId) : activeConversation();
    if (!conv && !convId) {
      toast("Only chat sessions can be renamed.");
      return;
    }
    state.renameConversationId = convId || state.activeConversationId;
    els.renameInput.value = conv ? conv.title : activeConversationTitle();
    if (typeof els.renameDialog.showModal === "function") els.renameDialog.showModal();
    else els.renameDialog.setAttribute("open", "");
    setTimeout(() => {
      els.renameInput.focus();
      els.renameInput.select();
    }, 10);
  }

  function closeDialog(dialog) {
    if (!dialog) return;
    if (typeof dialog.close === "function" && dialog.open) dialog.close();
    else dialog.removeAttribute("open");
  }

  function confirmDialog({ title, copy, okLabel = "Confirm", danger = true }) {
    return new Promise((resolve) => {
      if (state.confirmResolver) {
        const old = state.confirmResolver;
        state.confirmResolver = null;
        old(false);
      }
      state.confirmResolver = resolve;
      els.confirmTitle.textContent = title;
      els.confirmCopy.textContent = copy;
      els.confirmOk.textContent = okLabel;
      els.confirmOk.className = danger ? "btn btn-danger" : "btn btn-primary";
      if (typeof els.confirmDialog.showModal === "function") els.confirmDialog.showModal();
      else els.confirmDialog.setAttribute("open", "");
    });
  }

  function resolveConfirm(value) {
    const resolve = state.confirmResolver;
    state.confirmResolver = null;
    closeDialog(els.confirmDialog);
    if (resolve) resolve(value);
  }

  async function selectRun(runId) {
    const id = Number(runId);
    if (!Number.isFinite(id)) return;
    state.selectedRunId = id;
    state.runDetail = null;
    state.runAudit = [];
    state.runDetailError = "";
    replaceUrl();
    renderRunsView();
    await loadRunDetail(id);
    renderRunsView();
  }

  async function selectJob(jobId) {
    const id = Number(jobId);
    if (!Number.isFinite(id)) return;
    state.selectedJobId = id;
    replaceUrl();
    renderJobsView();
  }

  async function cancelJob(jobId) {
    const key = `job:${jobId}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    state.busy.job = "cancel";
    renderAll();
    try {
      await api(`/api/agent/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST", body: {} });
      toast(`Cancelled job #${jobId}.`, "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't cancel job: ${errorMessage(error)}`, "error");
    } finally {
      delete state.busy[key];
      state.busy.job = "";
      renderAll();
    }
  }

  async function mergeJob(jobId) {
    const job = state.jobs.find((item) => Number(item.id) === Number(jobId));
    const ok = await confirmDialog({
      title: `Merge job #${jobId}?`,
      copy: `This merges branch ${job?.result?.branch || "(unknown)"} into the repo's main checkout. The branch diff was re-validated against allowed paths.`,
      okLabel: "Merge branch",
      danger: false,
    });
    if (!ok) return;
    const key = `job:${jobId}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    state.busy.job = "merge";
    renderAll();
    try {
      const result = await api(`/api/agent/jobs/${encodeURIComponent(jobId)}/merge`, { method: "POST", body: {} });
      toast(result.already_merged ? `Job #${jobId} is already merged.` : `Merged job #${jobId}.`, "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) toast(`Couldn't merge job: ${errorMessage(error)}`, "error");
    } finally {
      delete state.busy[key];
      state.busy.job = "";
      renderAll();
    }
  }

  async function toggleMcpTool(server, tool, enabled) {
    const key = `mcp-tool:${server}:${tool}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    state.mcpError = "";
    renderToolsView();
    try {
      const result = await api(`/api/agent/mcp/${encodeURIComponent(server)}/tools/${encodeURIComponent(tool)}`, {
        method: "POST",
        body: { enabled },
      });
      if (result && result.item) {
        state.mcp = state.mcp.map((item) => (item.name === server ? result.item : item));
        state.tools = state.tools.map((item) =>
          item.server === server && item.tool === tool ? { ...item, enabled } : item
        );
      }
      toast(`${enabled ? "Enabled" : "Disabled"} ${server}/${tool}.`, "ok");
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.mcpError = `Couldn't update ${server}/${tool}: ${errorMessage(error)}`;
        toast(state.mcpError, "error");
      }
    } finally {
      state.busy[key] = false;
      delete state.busy[key];
      renderToolsView();
    }
  }

  async function refreshMcp(name) {
    const key = `mcp-refresh:${name}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    state.mcpError = "";
    renderToolsView();
    try {
      const result = await api(`/api/agent/mcp/${encodeURIComponent(name)}/refresh`, { method: "POST", body: {} });
      if (result && result.item) {
        state.mcp = state.mcp.map((item) => (item.name === name ? result.item : item));
      }
      toast(`Refreshed ${name}.`, "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) {
        state.mcpError = `Couldn't refresh ${name}: ${errorMessage(error)}`;
        toast(state.mcpError, "error");
      }
    } finally {
      delete state.busy[key];
      renderToolsView();
    }
  }

  async function deleteMcp(name) {
    const ok = await confirmDialog({
      title: `Delete MCP server ${name}?`,
      copy: "Its discovered tools and stored credentials in the agent config are removed. Run the server elsewhere if you still need it.",
      okLabel: "Delete server",
      danger: true,
    });
    if (!ok) return;
    const key = `mcp-delete:${name}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    state.mcpError = "";
    renderToolsView();
    try {
      await api(`/api/agent/mcp/${encodeURIComponent(name)}`, { method: "DELETE" });
      toast(`Deleted ${name}.`, "ok");
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.mcpError = `Couldn't delete ${name}: ${errorMessage(error)}`;
        toast(state.mcpError, "error");
      }
    } finally {
      renderToolsView();
    }
  }

  async function submitMcpForm(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const transport = form.elements.transport.value;
    const payload = {
      name: form.elements.name.value.trim(),
      transport,
    };
    els.mcpFormError.hidden = true;
    els.mcpFormError.textContent = "";
    if (!payload.name) {
      els.mcpFormError.hidden = false;
      els.mcpFormError.textContent = "Add a server name.";
      form.elements.name.focus();
      return;
    }
    if (transport === "stdio") {
      const command = form.elements.command.value.trim();
      if (!command) {
        els.mcpFormError.hidden = false;
        els.mcpFormError.textContent = "Add a command for a stdio server.";
        form.elements.command.focus();
        return;
      }
      payload.command = command;
      payload.args = form.elements.args.value.split("\n").map((line) => line.trim()).filter(Boolean);
      const env = {};
      for (const line of form.elements.env.value.split("\n")) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        const index = trimmed.indexOf("=");
        if (index > 0) env[trimmed.slice(0, index).trim()] = trimmed.slice(index + 1).trim();
      }
      if (Object.keys(env).length) payload.env = env;
    } else {
      const url = form.elements.url.value.trim();
      if (!url) {
        els.mcpFormError.hidden = false;
        els.mcpFormError.textContent = "Add a URL for an http server.";
        form.elements.url.focus();
        return;
      }
      payload.url = url;
      const headers = {};
      for (const line of form.elements.headers.value.split("\n")) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        const index = trimmed.indexOf("=");
        if (index > 0) headers[trimmed.slice(0, index).trim()] = trimmed.slice(index + 1).trim();
      }
      if (Object.keys(headers).length) payload.headers = headers;
    }
    els.mcpSave.disabled = true;
    els.mcpSave.textContent = "Saving…";
    try {
      await api("/api/agent/mcp", { method: "POST", body: payload });
      form.reset();
      syncMcpFields();
      closeDialog(els.mcpDialog);
      toast(`Saved and refreshed ${payload.name}.`, "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) {
        els.mcpFormError.hidden = false;
        els.mcpFormError.textContent = `Couldn't add server: ${errorMessage(error)}`;
      }
    } finally {
      els.mcpSave.disabled = false;
      els.mcpSave.textContent = "Save and refresh";
    }
  }

  function syncMcpFields() {
    const transport = els.mcpTransport.value || "stdio";
    els.mcpForm.querySelectorAll("[data-mcp-field]").forEach((field) => {
      field.hidden = field.dataset.mcpField !== transport;
    });
  }

  async function submitMemory(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const content = form.elements.content.value.trim();
    const scope = form.elements.scope.value.trim();
    els.memoryError.hidden = true;
    els.memoryError.textContent = "";
    if (!content) {
      els.memoryError.hidden = false;
      els.memoryError.textContent = "Write something to remember.";
      form.elements.content.focus();
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Saving…";
    try {
      const body = { content };
      if (scope) body.scope = scope;
      await api("/api/agent/memory", { method: "POST", body });
      form.reset();
      els.memoryStatus.textContent = "Memory saved.";
      toast("Memory saved.", "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) {
        els.memoryError.hidden = false;
        els.memoryError.textContent = `Couldn't save memory: ${errorMessage(error)}`;
      }
    } finally {
      button.disabled = false;
      button.textContent = "Add memory";
    }
  }

  async function deleteMemory(id) {
    const key = `memory:${id}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    renderMemoryView();
    try {
      await api(`/api/agent/memory/${encodeURIComponent(id)}`, { method: "DELETE" });
      state.memory = state.memory.filter((item) => String(item.id) !== String(id));
      els.memoryStatus.textContent = "Memory deleted.";
      toast("Memory deleted.", "ok");
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.memoryError = `Couldn't delete memory: ${errorMessage(error)}`;
        toast(state.memoryError, "error");
        renderMemoryView();
      }
    }
  }

  async function submitReminder(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const text = form.elements.text.value.trim();
    const minutes = Number(form.elements.minutes.value);
    els.reminderError.hidden = true;
    els.reminderError.textContent = "";
    els.reminderStatus.textContent = "";
    if (!text) {
      els.reminderError.hidden = false;
      els.reminderError.textContent = "Write what to remind you about.";
      form.elements.text.focus();
      return;
    }
    if (!Number.isFinite(minutes) || minutes < 1) {
      els.reminderError.hidden = false;
      els.reminderError.textContent = "Set minutes to 1 or more.";
      form.elements.minutes.focus();
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Adding…";
    try {
      await api("/api/agent/reminders", {
        method: "POST",
        body: { text, delay_seconds: Math.round(minutes * 60) },
      });
      form.reset();
      form.elements.minutes.value = "30";
      els.reminderStatus.textContent = "Reminder set.";
      toast("Reminder set.", "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) {
        els.reminderError.hidden = false;
        els.reminderError.textContent = `Couldn't add reminder: ${errorMessage(error)}`;
      }
    } finally {
      button.disabled = false;
      button.textContent = "Add reminder";
    }
  }

  async function cancelReminder(id) {
    const key = `reminder:${id}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    renderAutomationsView();
    try {
      await api(`/api/agent/reminders/${encodeURIComponent(id)}`, { method: "DELETE" });
      els.reminderStatus.textContent = "Reminder cancelled.";
      toast("Reminder cancelled.", "ok");
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.reminderError = `Couldn't cancel reminder: ${errorMessage(error)}`;
        toast(state.reminderError, "error");
        renderAutomationsView();
      }
    }
  }

  async function submitRoutine(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const name = form.elements.name.value.trim();
    const schedule = form.elements.schedule.value.trim();
    const prompt = form.elements.prompt.value.trim();
    els.routineError.hidden = true;
    els.routineError.textContent = "";
    els.routineStatus.textContent = "";
    if (!name || !schedule || !prompt) {
      els.routineError.hidden = false;
      els.routineError.textContent = "Name, schedule, and prompt are all required.";
      return;
    }
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    button.textContent = "Adding…";
    try {
      await api("/api/agent/routines", {
        method: "POST",
        body: { name, prompt, schedule, enabled: true },
      });
      form.reset();
      els.routineStatus.textContent = "Routine added.";
      toast("Routine added.", "ok");
      await refreshInternal({ forceView: true });
    } catch (error) {
      if (error.status !== 401) {
        els.routineError.hidden = false;
        els.routineError.textContent = `Couldn't add routine: ${errorMessage(error)}`;
      }
    } finally {
      button.disabled = false;
      button.textContent = "Add routine";
    }
  }

  async function toggleRoutine(id) {
    const item = state.routines.find((entry) => String(entry.id) === String(id));
    if (!item) return;
    const key = `routine-toggle:${id}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    renderAutomationsView();
    try {
      await api("/api/agent/routines", {
        method: "POST",
        body: {
          name: item.name,
          prompt: item.prompt,
          schedule: item.schedule,
          enabled: !item.enabled,
        },
      });
      els.routineStatus.textContent = item.enabled ? "Routine paused." : "Routine enabled.";
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.routineError = `Couldn't toggle routine: ${errorMessage(error)}`;
        toast(state.routineError, "error");
        renderAutomationsView();
      }
    }
  }

  async function runRoutine(id) {
    const key = `routine-run:${id}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    renderAutomationsView();
    try {
      const result = await api(`/api/agent/routines/${encodeURIComponent(id)}/run`, { method: "POST", body: {} });
      els.routineStatus.textContent = `Started run #${result.run_id}.`;
      toast(`Started run #${result.run_id}.`, "ok");
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.routineError = `Couldn't run routine: ${errorMessage(error)}`;
        toast(state.routineError, "error");
        renderAutomationsView();
      }
    }
  }

  async function deleteRoutine(id) {
    const key = `routine-delete:${id}`;
    if (state.busy[key]) return;
    state.busy[key] = true;
    renderAutomationsView();
    try {
      await api(`/api/agent/routines/${encodeURIComponent(id)}`, { method: "DELETE" });
      els.routineStatus.textContent = "Routine deleted.";
      toast("Routine deleted.", "ok");
      delete state.busy[key];
      await refreshInternal({ forceView: true });
    } catch (error) {
      delete state.busy[key];
      if (error.status !== 401) {
        state.routineError = `Couldn't delete routine: ${errorMessage(error)}`;
        toast(state.routineError, "error");
        renderAutomationsView();
      }
    }
  }

  // ---- palette -------------------------------------------------------------

  function paletteActions() {
    const paused = Boolean(state.status && state.status.paused);
    const yolo = Boolean(state.status && state.status.yolo);
    return [
      { group: "Actions", label: "New session", hint: "N", icon: "plus", run: () => newSession() },
      { group: "Actions", label: "Focus composer", hint: "chat", icon: "chat", run: () => { if (state.view !== "chat") setView("chat"); setTimeout(() => els.prompt.focus(), 30); } },
      { group: "Actions", label: paused ? "Resume agent" : "Pause agent", hint: "kill switch", icon: paused ? "play" : "pause", run: () => togglePause() },
      { group: "Actions", label: yolo ? "Turn yolo mode off" : "Turn yolo mode on", hint: yolo ? "local auto-approve on" : "/yolo", icon: "shield", run: () => setYolo(!yolo) },
      { group: "Actions", label: "Stop all work", hint: "cancel runs + jobs", icon: "stop", run: () => stopAll({ confirm: true }) },
      { group: "Actions", label: "Toggle theme", hint: "dark / light", icon: "sun", run: () => toggleTheme() },
      { group: "Actions", label: "Copy token path", hint: "~/.dispatch/agent/agent.token", icon: "copy", run: () => copyText("~/.dispatch/agent/agent.token") },
      { group: "Actions", label: "Keyboard shortcuts", hint: "?", icon: "command", run: () => openShortcuts() },
      { group: "Actions", label: "Open DM harness", hint: "new tab", icon: "external", run: () => window.open("/harness.html", "_blank", "noopener") },
      { group: "Go", label: "Approvals", hint: pendingApprovals().length ? `${pendingApprovals().length} pending` : "view", icon: "shield", run: () => setView("approvals") },
      { group: "Go", label: "Runs", hint: "view", icon: "pulse", run: () => setView("runs") },
      { group: "Go", label: "Coding jobs", hint: "view", icon: "branch", run: () => setView("jobs") },
      { group: "Go", label: "Tools & MCP", hint: "view", icon: "wrench", run: () => setView("tools") },
      { group: "Go", label: "Memory", hint: "view", icon: "book", run: () => setView("memory") },
      { group: "Go", label: "Automations", hint: "view", icon: "calendar", run: () => setView("automations") },
    ];
  }

  function renderPalette(query = "") {
    const needle = query.trim().toLowerCase();
    const actions = paletteActions();
    const matchedActions = actions.filter((action) => `${action.group} ${action.label} ${action.hint}`.toLowerCase().includes(needle));
    const matchedSessions = state.conversations
      .filter((conv) => `${conv.title} ${conv.id} ${conv.last_message || ""}`.toLowerCase().includes(needle))
      .slice(0, 8)
      .map((conv) => ({
        group: "Sessions",
        label: conv.title,
        hint: conv.id === state.activeConversationId ? "current" : "session",
        icon: "chat",
        run: () => selectConversation(conv.id),
      }));
    const grouped = [];
    for (const item of [...matchedActions, ...matchedSessions]) {
      let bucket = grouped.find((entry) => entry.group === item.group);
      if (!bucket) {
        bucket = { group: item.group, items: [] };
        grouped.push(bucket);
      }
      bucket.items.push(item);
    }
    const flat = grouped.flatMap((bucket) => bucket.items);
    if (!flat.length) {
      state.paletteItems = [];
      state.paletteIndex = 0;
      els.paletteResults.innerHTML = '<div class="empty-state compact"><div class="empty-copy">No commands or sessions match.</div></div>';
      return;
    }
    if (state.paletteIndex >= flat.length) state.paletteIndex = 0;
    state.paletteItems = flat;
    let index = 0;
    els.paletteResults.innerHTML = grouped.map((bucket) => {
      const rows = bucket.items.map((item) => {
        const selected = index === state.paletteIndex;
        const currentIndex = index++;
        return `<button class="palette-item" type="button" role="option" aria-selected="${selected}" data-selected="${selected}" data-palette-index="${currentIndex}">
          ${icon(item.icon || "command", 15)}
          <span class="palette-item-label">${esc(item.label)}</span>
          <span class="palette-item-hint">${esc(item.hint || "")}</span>
        </button>`;
      }).join("");
      return `<div class="palette-group">${esc(bucket.group)}</div>${rows}`;
    }).join("");
  }

  function openPalette() {
    if (typeof els.paletteDialog.showModal === "function") {
      if (!els.paletteDialog.open) els.paletteDialog.showModal();
    } else {
      els.paletteDialog.setAttribute("open", "");
    }
    els.paletteInput.value = "";
    state.paletteIndex = 0;
    renderPalette("");
    setTimeout(() => els.paletteInput.focus(), 10);
  }

  function runPaletteSelection(index) {
    const item = state.paletteItems[index];
    if (!item) return;
    closeDialog(els.paletteDialog);
    setTimeout(() => item.run(), 0);
  }

  function openShortcuts() {
    if (typeof els.shortcutsDialog.showModal === "function") els.shortcutsDialog.showModal();
    else els.shortcutsDialog.setAttribute("open", "");
    setTimeout(() => els.shortcutsClose.focus(), 10);
  }

  function toggleTheme() {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", next === "light" ? "#f5f5f2" : "#0e0f11");
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (error) {
      // ignore
    }
    renderSidebar();
  }

  function applyStoredTheme() {
    let saved = "dark";
    try {
      saved = localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark";
    } catch (error) {
      saved = "dark";
    }
    document.documentElement.dataset.theme = saved;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", saved === "light" ? "#f5f5f2" : "#0e0f11");
  }

  // ---- event wiring --------------------------------------------------------

  function wireEvents() {
    els.authForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const token = els.authToken.value.trim();
      if (!token) {
        els.authError.hidden = false;
        els.authError.textContent = "Paste the agent token first.";
        els.authToken.focus();
        return;
      }
      els.authSubmit.disabled = true;
      els.authSubmit.textContent = "Connecting…";
      els.authError.hidden = true;
      try {
        await verifyAndStart(token, { stored: false });
      } finally {
        els.authSubmit.disabled = false;
        els.authSubmit.textContent = "Connect";
      }
    });
    els.authCopyPath.addEventListener("click", () => copyText("~/.dispatch/agent/agent.token"));

    els.newSession.addEventListener("click", newSession);
    els.sidebarClose.addEventListener("click", () => closeSidebar());
    els.menuBtn.addEventListener("click", () => openSidebar());
    els.shellBackdrop.addEventListener("click", () => {
      if (state.sidebarOpen) closeSidebar();
      if (state.inspectorOpen && window.innerWidth <= 1240) {
        state.inspectorOpen = false;
        renderAll();
      }
    });
    els.sessionSearch.addEventListener("input", (event) => {
      state.conversationSearch = event.target.value || "";
      renderSidebar();
    });
    els.toggleArchived.addEventListener("click", async () => {
      state.includeArchived = !state.includeArchived;
      try {
        const data = await api(`/api/agent/conversations?limit=100${state.includeArchived ? "&include_archived=1" : ""}`);
        state.conversations = data.items || [];
        renderSidebar();
      } catch (error) {
        if (error.status !== 401) toast(`Couldn't load archived sessions: ${errorMessage(error)}`, "error");
      }
    });
    els.sessionList.addEventListener("click", (event) => {
      const pin = event.target.closest("[data-session-pin]");
      if (pin) {
        event.preventDefault();
        togglePin(pin.dataset.sessionPin);
        return;
      }
      const archive = event.target.closest("[data-session-archive]");
      if (archive) {
        event.preventDefault();
        toggleArchive(archive.dataset.sessionArchive, archive.dataset.archiveTo === "true");
        return;
      }
      const open = event.target.closest("[data-session-open]");
      if (open) selectConversation(open.dataset.sessionOpen);
    });
    els.primaryNav.addEventListener("click", (event) => {
      const button = event.target.closest("[data-view]");
      if (!button) return;
      setView(button.dataset.view);
    });
    els.pauseToggle.addEventListener("click", togglePause);
    els.themeToggle.addEventListener("click", toggleTheme);
    els.shortcutsBtn.addEventListener("click", openShortcuts);
    els.logoutBtn.addEventListener("click", () => {
      clearToken();
      resetState();
      showAuth("", "Token removed from this browser.");
    });
    els.topbarTitle.addEventListener("click", () => {
      if (state.view === "chat") openRenameDialog();
    });
    els.approvalJump.addEventListener("click", () => setView("approvals"));
    els.stopAll.addEventListener("click", () => stopAll({ confirm: true }));
    els.inspectorToggle.addEventListener("click", () => {
      state.inspectorOpen = !state.inspectorOpen;
      if (state.inspectorOpen) state.inspectorTab = state.inspectorTab || "context";
      renderAll();
    });
    els.inspectorClose.addEventListener("click", () => {
      state.inspectorOpen = false;
      renderAll();
    });
    document.querySelector(".inspector-head").addEventListener("click", (event) => {
      const tab = event.target.closest("[data-inspector-tab]");
      if (!tab) return;
      state.inspectorTab = tab.dataset.inspectorTab;
      renderInspector();
    });

    els.timeline.addEventListener("click", (event) => {
      const approval = event.target.closest("[data-approval-id][data-decision]");
      if (approval) {
        resolveApproval(approval.dataset.approvalId, approval.dataset.decision);
        return;
      }
      const jobOpen = event.target.closest("[data-open-job]");
      if (jobOpen) {
        state.selectedJobId = Number(jobOpen.dataset.openJob);
        setView("jobs");
        return;
      }
      const merge = event.target.closest("[data-merge-job]");
      if (merge) {
        mergeJob(merge.dataset.mergeJob);
        return;
      }
      const copyBtn = event.target.closest("[data-copy-code]");
      if (copyBtn) {
        const code = copyBtn.closest(".code-block")?.querySelector("code");
        if (code) copyText(code.textContent || "");
        return;
      }
      const suggest = event.target.closest("[data-suggest]");
      if (suggest) {
        els.prompt.value = suggest.dataset.suggest;
        writeDraft(state.activeConversationId, els.prompt.value);
        autoGrowPrompt();
        els.prompt.focus();
        return;
      }
      const goView = event.target.closest("[data-goto-view]");
      if (goView) {
        setView(goView.dataset.gotoView);
        return;
      }
      const resume = event.target.closest("[data-resume-agent]");
      if (resume) togglePause();
    });
    els.chatBanner.addEventListener("click", (event) => {
      const goView = event.target.closest("[data-goto-view]");
      if (goView) {
        setView(goView.dataset.gotoView);
        return;
      }
      if (event.target.closest("[data-resume-agent]")) togglePause();
      if (event.target.closest("[data-yolo-off]")) setYolo(false);
    });
    els.timeline.addEventListener("scroll", updateJumpLatest, { passive: true });
    els.jumpLatest.addEventListener("click", () => {
      els.timeline.scrollTop = els.timeline.scrollHeight;
      updateJumpLatest();
    });
    els.composer.addEventListener("submit", sendMessage);
    els.attachBtn.addEventListener("click", () => {
      if (!state.sending) els.imageInput.click();
    });
    els.imageInput.addEventListener("change", async (event) => {
      await addAttachmentFiles(event.target.files);
      event.target.value = "";
    });
    els.attachmentPreview.addEventListener("click", (event) => {
      const remove = event.target.closest("[data-remove-attachment]");
      if (!remove) return;
      const id = remove.dataset.removeAttachment;
      state.pendingAttachments = state.pendingAttachments.filter((item) => item.id !== id);
      state.composerError = "";
      renderAttachmentPreview();
      updateComposerState();
      els.prompt.focus();
    });
    els.prompt.addEventListener("paste", (event) => {
      const files = [...((event.clipboardData && event.clipboardData.files) || [])];
      if (!files.length) return;
      event.preventDefault();
      addAttachmentFiles(files);
    });
    els.prompt.addEventListener("input", () => {
      autoGrowPrompt();
      writeDraft(state.activeConversationId, els.prompt.value);
      if (state.composerError) {
        state.composerError = "";
        updateComposerState();
      }
    });
    els.prompt.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        sendMessage();
      }
    });
    els.composerStop.addEventListener("click", () => stopAll({ confirm: true }));

    els.approvalsList.addEventListener("click", (event) => {
      const button = event.target.closest("[data-approval-id][data-decision]");
      if (button) resolveApproval(button.dataset.approvalId, button.dataset.decision);
    });
    els.approvalFilters.addEventListener("click", (event) => {
      const button = event.target.closest("[data-approval-filter]");
      if (!button) return;
      state.approvalFilter = button.dataset.approvalFilter;
      renderApprovalsView();
    });
    els.runFilters.addEventListener("click", (event) => {
      const button = event.target.closest("[data-run-filter]");
      if (!button) return;
      state.runFilter = button.dataset.runFilter;
      renderRunsView();
    });
    els.runsList.addEventListener("click", (event) => {
      const button = event.target.closest("[data-run-open]");
      if (button) selectRun(button.dataset.runOpen);
    });
    els.runDetail.addEventListener("click", (event) => {
      const retry = event.target.closest("[data-retry-run]");
      if (retry) {
        loadRunDetail(retry.dataset.retryRun).then(renderRunsView);
        return;
      }
      const conv = event.target.closest("[data-open-conversation]");
      if (conv) selectConversation(conv.dataset.openConversation);
    });
    els.jobFilters.addEventListener("click", (event) => {
      const button = event.target.closest("[data-job-filter]");
      if (!button) return;
      state.jobFilter = button.dataset.jobFilter;
      renderJobsView();
    });
    els.jobsList.addEventListener("click", (event) => {
      const button = event.target.closest("[data-job-open]");
      if (button) selectJob(button.dataset.jobOpen);
    });
    els.jobDetail.addEventListener("click", (event) => {
      const cancel = event.target.closest("[data-cancel-job]");
      if (cancel) {
        cancelJob(cancel.dataset.cancelJob);
        return;
      }
      const merge = event.target.closest("[data-merge-job]");
      if (merge) mergeJob(merge.dataset.mergeJob);
    });

    els.openMcpDialog.addEventListener("click", () => {
      els.mcpForm.reset();
      els.mcpFormError.hidden = true;
      syncMcpFields();
      if (typeof els.mcpDialog.showModal === "function") els.mcpDialog.showModal();
      else els.mcpDialog.setAttribute("open", "");
      setTimeout(() => els.mcpForm.elements.name.focus(), 20);
    });
    els.mcpCancel.addEventListener("click", () => closeDialog(els.mcpDialog));
    els.mcpForm.addEventListener("submit", submitMcpForm);
    els.mcpTransport.addEventListener("change", syncMcpFields);
    els.toolSearch.addEventListener("input", (event) => {
      state.toolSearch = event.target.value || "";
      renderToolsView();
    });
    els.mcpList.addEventListener("click", (event) => {
      const refresh = event.target.closest("[data-mcp-refresh]");
      if (refresh) {
        refreshMcp(refresh.dataset.mcpRefresh);
        return;
      }
      const del = event.target.closest("[data-mcp-delete]");
      if (del) deleteMcp(del.dataset.mcpDelete);
    });
    els.toolsList.addEventListener("click", (event) => {
      const toggle = event.target.closest("[data-toggle-tool-server][data-toggle-tool-name]");
      if (!toggle) return;
      toggleMcpTool(toggle.dataset.toggleToolServer, toggle.dataset.toggleToolName, toggle.dataset.toggleTo === "true");
    });

    els.memoryForm.addEventListener("submit", submitMemory);
    els.memorySearch.addEventListener("input", (event) => {
      state.memoryQuery = event.target.value || "";
      renderMemoryView();
    });
    els.memoryList.addEventListener("click", (event) => {
      const del = event.target.closest("[data-delete-memory]");
      if (del) deleteMemory(del.dataset.deleteMemory);
    });
    els.reminderForm.addEventListener("submit", submitReminder);
    els.routineForm.addEventListener("submit", submitRoutine);
    els.remindersList.addEventListener("click", (event) => {
      const cancel = event.target.closest("[data-cancel-reminder]");
      if (cancel) cancelReminder(cancel.dataset.cancelReminder);
    });
    els.routinesList.addEventListener("click", (event) => {
      const toggle = event.target.closest("[data-toggle-routine]");
      if (toggle) {
        toggleRoutine(toggle.dataset.toggleRoutine);
        return;
      }
      const run = event.target.closest("[data-run-routine]");
      if (run) {
        runRoutine(run.dataset.runRoutine);
        return;
      }
      const del = event.target.closest("[data-delete-routine]");
      if (del) deleteRoutine(del.dataset.deleteRoutine);
    });

    els.inspectorContext.addEventListener("click", (event) => {
      if (event.target.closest("[data-open-runs-for-conv]")) {
        setView("runs");
        return;
      }
      if (event.target.closest("[data-rename-session]")) openRenameDialog();
    });
    els.inspectorApprovals.addEventListener("click", (event) => {
      const button = event.target.closest("[data-approval-id][data-decision]");
      if (button) {
        resolveApproval(button.dataset.approvalId, button.dataset.decision);
        return;
      }
      if (event.target.closest("[data-open-approval-view]") || event.target.closest("[data-goto-view]")) {
        setView("approvals");
      }
    });

    els.globalBannerRetry.addEventListener("click", () => refresh());

    els.renameCancel.addEventListener("click", () => closeDialog(els.renameDialog));
    els.renameForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const title = els.renameInput.value.trim();
      if (!title) {
        els.renameInput.focus();
        return;
      }
      const convId = state.renameConversationId;
      closeDialog(els.renameDialog);
      await updateConversation(convId, { title }, "Session renamed.");
    });
    els.renameDialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      closeDialog(els.renameDialog);
    });
    els.renameDialog.addEventListener("click", (event) => {
      if (event.target === els.renameDialog) closeDialog(els.renameDialog);
    });

    els.confirmCancel.addEventListener("click", () => resolveConfirm(false));
    els.confirmOk.addEventListener("click", () => resolveConfirm(true));
    els.confirmDialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      resolveConfirm(false);
    });
    els.confirmDialog.addEventListener("click", (event) => {
      if (event.target === els.confirmDialog) resolveConfirm(false);
    });

    els.shortcutsClose.addEventListener("click", () => closeDialog(els.shortcutsDialog));
    els.shortcutsDialog.addEventListener("click", (event) => {
      if (event.target === els.shortcutsDialog) closeDialog(els.shortcutsDialog);
    });

    els.mcpDialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      closeDialog(els.mcpDialog);
    });
    els.mcpDialog.addEventListener("click", (event) => {
      if (event.target === els.mcpDialog) closeDialog(els.mcpDialog);
    });

    els.paletteInput.addEventListener("input", () => {
      state.paletteIndex = 0;
      renderPalette(els.paletteInput.value);
    });
    els.paletteInput.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (state.paletteItems.length) {
          state.paletteIndex = (state.paletteIndex + 1) % state.paletteItems.length;
          renderPalette(els.paletteInput.value);
          const selected = els.paletteResults.querySelector('[data-selected="true"]');
          if (selected) selected.scrollIntoView({ block: "nearest" });
        }
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        if (state.paletteItems.length) {
          state.paletteIndex = (state.paletteIndex - 1 + state.paletteItems.length) % state.paletteItems.length;
          renderPalette(els.paletteInput.value);
          const selected = els.paletteResults.querySelector('[data-selected="true"]');
          if (selected) selected.scrollIntoView({ block: "nearest" });
        }
      } else if (event.key === "Enter") {
        event.preventDefault();
        runPaletteSelection(state.paletteIndex);
      } else if (event.key === "Escape") {
        event.preventDefault();
        closeDialog(els.paletteDialog);
      }
    });
    els.paletteResults.addEventListener("click", (event) => {
      const item = event.target.closest("[data-palette-index]");
      if (!item) return;
      runPaletteSelection(Number(item.dataset.paletteIndex));
    });
    els.paletteDialog.addEventListener("click", (event) => {
      if (event.target === els.paletteDialog) closeDialog(els.paletteDialog);
    });
    els.paletteDialog.addEventListener("close", () => {
      state.paletteIndex = 0;
    });

    document.addEventListener("keydown", (event) => {
      const target = event.target;
      const typing = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable);
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openPalette();
        return;
      }
      if (typing) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "/") {
        event.preventDefault();
        openSidebar();
        els.sessionSearch.focus();
        els.sessionSearch.select();
        return;
      }
      if (event.key.toLowerCase() === "n") {
        event.preventDefault();
        newSession();
        return;
      }
      if (event.key === "?") {
        event.preventDefault();
        openShortcuts();
      }
    });

    window.addEventListener("popstate", async () => {
      if (!state.authed) return;
      const beforeConv = state.activeConversationId;
      applyLocation();
      if (beforeConv !== state.activeConversationId) {
        state.messages = [];
        state.lastMessageId = 0;
        state.messagesConversation = null;
        state.messagesLoading = true;
        state.renderedConversation = null;
        loadDraftForActive();
      }
      renderAll();
      await refreshInternal({ forceView: true });
      await ensureViewData();
    });

    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        stopPollingTimer();
      } else if (state.authed) {
        refresh();
      }
    });
  }

  function openSidebar() {
    state.sidebarOpen = true;
    renderShellState();
  }

  function closeSidebar() {
    state.sidebarOpen = false;
    renderShellState();
  }

  function bindGlobalErrors() {
    window.addEventListener("unhandledrejection", (event) => {
      const reason = event.reason;
      if (reason && reason.status === 401) return;
      // Network failures are surfaced inline; log unexpected errors once.
      console.error("Unhandled rejection:", reason);
    });
  }

  async function boot() {
    applyStoredTheme();
    cacheElements();
    hydrateIcons(document);
    wireEvents();
    bindGlobalErrors();
    syncMcpFields();
    const token = readToken();
    if (!token) {
      showAuth();
      return;
    }
    await verifyAndStart(token, { stored: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
