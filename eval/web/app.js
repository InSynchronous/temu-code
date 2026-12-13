(() => {
  "use strict";

  const STORAGE_KEY = "real-or-clone:grader";

  class RequestError extends Error {
    constructor(message, status) {
      super(message);
      this.name = "RequestError";
      this.status = status;
    }
  }

  const viewNodes = {
    boot: document.getElementById("boot-view"),
    quiz: document.getElementById("quiz-view"),
    results: document.getElementById("results-view"),
  };

  const bootText = document.getElementById("boot-text");
  const bootRetry = document.getElementById("boot-retry");
  const graderInput = document.getElementById("grader");
  const progressText = document.getElementById("progress-text");
  const progressTrack = document.getElementById("progress-track");
  const progressFill = document.getElementById("progress-fill");
  const contextHost = document.getElementById("context");
  const itemQuestion = document.getElementById("item-question");
  const optionsHost = document.getElementById("options");
  const actions = document.getElementById("actions");
  const voteError = document.getElementById("vote-error");
  const srStatus = document.getElementById("sr-status");

  const resultsLoading = document.getElementById("results-loading");
  const resultsError = document.getElementById("results-error");
  const resultsErrorText = document.getElementById("results-error-text");
  const resultsRetry = document.getElementById("results-retry");
  const resultsContent = document.getElementById("results-content");
  const resultsAccuracy = document.getElementById("results-accuracy");
  const heroNote = document.getElementById("hero-note");
  const verdict = document.getElementById("verdict");
  const stats = document.getElementById("result-stats");
  const groups = document.getElementById("groups");
  const reviewList = document.getElementById("review-list");

  const state = {
    view: "boot",
    items: [],
    votedIds: new Set(),
    progress: { voted: 0, total: 0, complete: false },
    current: null,
    startedAt: 0,
    submitting: false,
    loadToken: 0,
    resultsToken: 0,
  };

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function setView(name) {
    state.view = name;
    for (const [key, node] of Object.entries(viewNodes)) {
      if (node) node.hidden = key !== name;
    }
  }

  function ensurePeriod(text) {
    const value = String(text || "something went wrong").trim();
    return /[.!?]$/.test(value) ? value : `${value}.`;
  }

  function formatPercent(value) {
    const number = Number(value);
    if (!Number.isFinite(number)) return "n/a";
    const clamped = Math.max(0, Math.min(1, number));
    return `${(clamped * 100).toFixed(1)}%`;
  }

  function formatP(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "n/a";
    if (value < 0.001) return "< 0.001";
    return String(Number(value.toFixed(3)));
  }

  function isTypingTarget(target) {
    if (!(target instanceof HTMLElement)) return false;
    if (target.isContentEditable) return true;
    return target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT";
  }

  async function requestJSON(url, options = {}) {
    let response;
    try {
      response = await fetch(url, {
        cache: "no-store",
        ...options,
        headers: {
          Accept: "application/json",
          ...(options.body ? { "Content-Type": "application/json" } : {}),
          ...(options.headers || {}),
        },
      });
    } catch {
      throw new RequestError("the server did not respond", 0);
    }

    let text = "";
    try {
      text = await response.text();
    } catch {
      throw new RequestError("the server response could not be read", response.status);
    }

    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }

    if (!response.ok) {
      const message = data && typeof data.error === "string"
        ? data.error
        : `the request failed with status ${response.status}`;
      throw new RequestError(message, response.status);
    }

    if (data === null) {
      throw new RequestError("the server sent an invalid response", response.status);
    }

    return data;
  }

  function loadGrader() {
    let stored = "";
    try {
      stored = localStorage.getItem(STORAGE_KEY) || "";
    } catch {
      stored = "";
    }
    graderInput.value = stored.trim() || "anon";
  }

  function saveGrader() {
    const value = graderInput.value.trim();
    try {
      if (value) localStorage.setItem(STORAGE_KEY, value);
      else localStorage.removeItem(STORAGE_KEY);
    } catch {
      // The test still works when storage is blocked.
    }
  }

  function graderName() {
    return graderInput.value.trim().slice(0, 60) || "anon";
  }

  function updateProgress() {
    const total = Math.max(0, Number(state.progress.total) || state.items.length || 0);
    const voted = Math.max(0, Math.min(Number(state.progress.voted) || 0, total));
    const percent = total ? (voted / total) * 100 : 0;

    progressText.textContent = `${voted} / ${total}`;
    progressFill.style.width = `${percent}%`;
    progressTrack.setAttribute("aria-valuemax", String(total));
    progressTrack.setAttribute("aria-valuenow", String(voted));
    progressTrack.setAttribute("aria-valuetext", `${voted} of ${total} items answered`);
  }

  function setVoteButtonsDisabled(disabled) {
    for (const button of actions.querySelectorAll("button[data-choice]")) {
      button.disabled = disabled;
    }
  }

  function renderContext(item) {
    contextHost.replaceChildren();
    if (item.mode === "blog") {
      renderBlogContext(item.context);
    } else {
      renderLinks(item.links);
      renderChatContext(item.context);
    }
  }

  function parseHttpUrl(value) {
    try {
      const url = new URL(String(value || ""));
      return url.protocol === "http:" || url.protocol === "https:" ? url : null;
    } catch {
      return null;
    }
  }

  function renderLinks(links) {
    const entries = [];
    for (const link of Array.isArray(links) ? links : []) {
      if (!link || typeof link !== "object") continue;
      const url = parseHttpUrl(link.url);
      if (url) entries.push({ link, url });
    }
    if (!entries.length) return;

    const strip = make("div", "links");
    for (const { link, url } of entries) {
      const card = document.createElement("a");
      card.className = "link-card";
      if (link.ok === false) card.classList.add("is-dead");
      card.href = url.href;
      card.target = "_blank";
      card.rel = "noopener noreferrer";

      const site = String(link.site || "").trim() || url.hostname.replace(/^www\./, "");
      const title = String(link.title || "").trim() || url.href;
      card.append(
        make("span", "link-site", site),
        make("span", "link-title", title),
      );
      strip.append(card);
    }
    contextHost.append(strip);
  }

  function renderChatContext(context) {
    const messages = Array.isArray(context) ? context : [];
    const thread = make("div", "thread");
    let previousRole = null;

    for (const message of messages) {
      if (!message || typeof message.text !== "string") continue;
      const role = message.role === "me" ? "me" : "them";
      const roleLabel = role === "me" ? "ahsan" : "them";
      const wrapper = make("div", `msg ${role}`);
      wrapper.setAttribute("role", "group");
      wrapper.setAttribute("aria-label", roleLabel);

      if (role !== previousRole) {
        const tag = make("span", "role", roleLabel);
        tag.setAttribute("aria-hidden", "true");
        wrapper.append(tag);
      }

      const bubble = make("p", "bubble");
      bubble.textContent = message.text;
      wrapper.append(bubble);
      thread.append(wrapper);
      previousRole = role;
    }

    if (!thread.childElementCount) {
      thread.append(make("p", "context-empty", "no context for this item."));
    }

    contextHost.append(make("p", "context-label", "conversation"), thread);
  }

  function renderBlogContext(context) {
    const data = context && typeof context === "object" ? context : {};
    const block = make("div", "blog-context");
    block.append(make("p", "context-label", "from the post"));

    if (data.title) {
      block.append(make("p", "blog-title", String(data.title)));
    }

    const previous = Array.isArray(data.previous) ? data.previous : [];
    if (previous.length) {
      const body = make("div", "blog-previous");
      for (const paragraph of previous) {
        if (typeof paragraph === "string" && paragraph) {
          body.append(make("p", "blog-para", paragraph));
        }
      }
      if (body.childElementCount) block.append(body);
    }

    contextHost.append(block);
  }

  function makeOptionCard(letter, text, mode) {
    const card = make("div", "option");
    if (mode === "blog") card.classList.add("is-blog");

    const head = make("div", "option-head");
    const kind = mode === "blog" ? "candidate paragraph" : "candidate reply";
    head.append(
      make("span", "option-letter", letter),
      make("span", "option-kind", kind),
    );

    const body = make("p", "option-text", typeof text === "string" ? text : "");
    card.append(head, body);
    return card;
  }

  function renderOptions(item) {
    optionsHost.replaceChildren(
      makeOptionCard("A", item.optionA, item.mode),
      makeOptionCard("B", item.optionB, item.mode),
    );
  }

  function nextItem() {
    const next = state.items.find((item) => item && !state.votedIds.has(item.id));
    if (!next) {
      loadResults();
      return;
    }

    state.current = next;
    state.submitting = false;
    setView("quiz");
    voteError.hidden = true;
    voteError.textContent = "";
    renderContext(next);
    itemQuestion.textContent = next.mode === "blog" ? "pick his paragraph" : "pick his reply";
    renderOptions(next);
    setVoteButtonsDisabled(false);
    updateProgress();
    state.startedAt = performance.now();

    srStatus.textContent = `${next.mode === "blog" ? "Blog" : "Chat"} item. Choose A, B, or can't tell.`;
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  async function vote(choice) {
    if (state.view !== "quiz" || !state.current || state.submitting) return;
    if (choice !== "A" && choice !== "B" && choice !== "tie") return;

    const item = state.current;
    const ms = Math.max(0, Math.round(performance.now() - state.startedAt));
    state.submitting = true;
    voteError.hidden = true;
    voteError.textContent = "";
    setVoteButtonsDisabled(true);

    let data;
    try {
      data = await requestJSON("/api/vote", {
        method: "POST",
        body: JSON.stringify({
          id: item.id,
          choice,
          grader: graderName(),
          ms,
        }),
      });
      if (!data || data.ok !== true) {
        throw new RequestError("the server did not confirm the vote", 200);
      }
    } catch (error) {
      state.submitting = false;
      setVoteButtonsDisabled(false);
      voteError.textContent = `vote not saved. ${ensurePeriod(error.message)} try again.`;
      voteError.hidden = false;
      return;
    }

    const progress = data.progress && typeof data.progress === "object" ? data.progress : {};
    state.votedIds.add(item.id);
    state.progress.voted = Number.isFinite(progress.voted)
      ? progress.voted
      : state.votedIds.size;
    state.progress.total = Number.isFinite(progress.total)
      ? progress.total
      : state.progress.total;
    state.progress.complete = Boolean(progress.complete);
    state.submitting = false;

    if (state.progress.complete) {
      await loadResults();
      return;
    }

    try {
      nextItem();
    } catch {
      setVoteButtonsDisabled(true);
      voteError.textContent = "vote saved. the next item did not render. reload the page.";
      voteError.hidden = false;
    }
  }

  function renderStats(overall) {
    stats.replaceChildren();

    const ci = Array.isArray(overall.ci95) ? overall.ci95 : null;
    const ciIsValid = ci
      && ci.length === 2
      && ci.every((value) => typeof value === "number" && Number.isFinite(value));
    addStat("95% CI", ciIsValid
      ? `${formatPercent(ci[0])} to ${formatPercent(ci[1])}`
      : "n/a");

    addStat("p-value", formatP(overall.p_value));

    const n = Number(overall.n) || 0;
    const decided = Number(overall.decided) || 0;
    const ties = Number(overall.ties) || 0;
    addStat("items", `${n} total, ${decided} decided, ${ties} ${ties === 1 ? "tie" : "ties"}`);
  }

  function addStat(label, value) {
    const cell = make("div", "stat");
    cell.append(
      make("dt", null, label),
      make("dd", null, value),
    );
    stats.append(cell);
  }

  function renderGroups(data) {
    groups.replaceChildren();
    const definitions = [
      ["by condition", data.by_condition],
      ["by mode", data.by_mode],
      ["by bucket", data.by_bucket],
    ];

    for (const [title, group] of definitions) {
      groups.append(renderGroup(title, group));
    }
  }

  function renderGroup(title, group) {
    const section = make("section", "group");
    section.append(make("h3", "group-title", title));

    const entries = group && typeof group === "object" ? Object.entries(group) : [];
    if (!entries.length) {
      section.append(make("p", "group-empty", "no items"));
      return section;
    }

    const list = make("div", "bar-list");
    for (const [key, summary] of entries) {
      list.append(renderBar(key, summary || {}));
    }
    section.append(list);
    return section;
  }

  function renderBar(key, summary) {
    const label = String(key || "unknown").replace(/_/g, " ");
    const n = Number(summary.n) || 0;
    const decided = Number(summary.decided) || 0;
    const ties = Number(summary.ties) || 0;
    const accuracy = Number(summary.accuracy);
    const hasPicks = decided > 0 && Number.isFinite(accuracy);
    const value = hasPicks ? formatPercent(accuracy) : "no picks";

    const row = make("div", "bar-row");
    if (!hasPicks) row.classList.add("is-empty");
    if (ties > 0) {
      row.title = `${ties} ${ties === 1 ? "tie" : "ties"} not counted in accuracy`;
    }

    const head = make("div", "bar-head");
    head.append(
      make("span", "bar-label", label),
      make("span", "bar-n", `n ${n}`),
    );

    const line = make("div", "bar-line");
    const track = make("div", "bar-track");
    const fill = make("span", "bar-fill");
    if (hasPicks) {
      fill.style.width = `${Math.max(0, Math.min(100, accuracy * 100))}%`;
    }
    const mid = make("span", "bar-mid");
    mid.setAttribute("aria-hidden", "true");
    track.append(fill, mid);
    track.setAttribute("role", "img");
    track.setAttribute("aria-label", hasPicks
      ? `${label}: ${formatPercent(accuracy)} accuracy, ${decided} decided of ${n} items`
      : `${label}: no decided picks`);

    line.append(track, make("span", "bar-value", value));
    row.append(head, line);
    return row;
  }

  function renderReview(items) {
    reviewList.replaceChildren();
    const sorted = [...items].sort((a, b) => {
      return (Number(a.position) || 0) - (Number(b.position) || 0);
    });

    if (!sorted.length) {
      reviewList.append(make("p", "review-empty", "no items to review."));
      return;
    }

    for (const item of sorted) {
      reviewList.append(renderReviewItem(item));
    }
  }

  function renderReviewItem(item) {
    const details = document.createElement("details");
    details.className = "review";
    details.open = false;

    const summary = document.createElement("summary");
    summary.className = "review-summary";

    const position = Number(item.position);
    const index = make("span", "review-index", `#${String(Number.isFinite(position) ? position : 1).padStart(2, "0")}`);
    const metaParts = [item.mode, item.condition, item.bucket]
      .filter(Boolean)
      .map((value) => String(value).replace(/_/g, " "));
    const meta = make("span", "review-meta", metaParts.join(" / "));
    const facts = make("span", "review-facts");
    facts.append(
      make("span", "review-fact", `real: ${item.real_side || "?"}`),
      make("span", "review-fact", `you: ${item.choice || "no vote"}`),
    );

    let statusText = "no vote";
    let statusClass = "tie";
    if (item.choice === "A" || item.choice === "B") {
      if (item.correct === true) {
        statusText = "correct";
        statusClass = "correct";
      } else {
        statusText = "incorrect";
        statusClass = "wrong";
      }
    } else if (item.choice === "tie") {
      statusText = "tie";
      statusClass = "tie";
    }

    const status = make("span", `review-status ${statusClass}`, statusText);
    const marker = make("span", "review-marker");
    marker.setAttribute("aria-hidden", "true");

    summary.append(index, meta, facts, status, marker);

    const body = make("div", "review-body");
    const optionGrid = make("div", "review-options");
    optionGrid.append(
      renderReviewOption("A", item.optionA, item, item.real_side === "A", item.choice === "A"),
      renderReviewOption("B", item.optionB, item, item.real_side === "B", item.choice === "B"),
    );
    body.append(optionGrid);
    details.append(summary, body);
    return details;
  }

  function renderReviewOption(letter, text, item, isReal, isPicked) {
    const card = make("div", "review-option");
    if (isReal) card.classList.add("is-real");

    const head = make("div", "review-option-head");
    head.append(make("span", "review-letter", letter));
    if (isReal) head.append(make("span", "tag tag-real", "real"));
    if (isPicked) head.append(make("span", "tag tag-pick", "your pick"));

    const body = make("p", "review-text");
    if (item.mode === "blog") body.classList.add("is-blog");
    body.textContent = typeof text === "string" ? text : "";
    card.append(head, body);
    return card;
  }

  function renderResults(data) {
    const overall = data.overall && typeof data.overall === "object" ? data.overall : {};
    const decided = Number(overall.decided) || 0;
    const correct = Number(overall.correct) || 0;
    const accuracy = Number(overall.accuracy);

    if (decided > 0 && Number.isFinite(accuracy)) {
      resultsAccuracy.textContent = formatPercent(accuracy);
      heroNote.textContent = `50% would mean the two are indistinguishable. ${correct} of ${decided} decided ${decided === 1 ? "pick" : "picks"} matched the real text.`;
    } else {
      resultsAccuracy.textContent = "n/a";
      heroNote.textContent = "50% would mean the two are indistinguishable. No item had a decided pick.";
    }

    verdict.textContent = data.verdict ? String(data.verdict) : "no verdict";
    renderStats(overall);
    renderGroups(data);
    renderReview(Array.isArray(data.items) ? data.items : []);
  }

  async function loadResults() {
    const token = ++state.resultsToken;
    setView("results");
    resultsLoading.hidden = false;
    resultsError.hidden = true;
    resultsErrorText.textContent = "";
    resultsRetry.disabled = true;
    resultsContent.hidden = true;
    window.scrollTo({ top: 0, behavior: "auto" });

    try {
      const data = await requestJSON("/api/results");
      if (token !== state.resultsToken) return;
      renderResults(data);
      resultsLoading.hidden = true;
      resultsError.hidden = true;
      resultsContent.hidden = false;
    } catch (error) {
      if (token !== state.resultsToken) return;
      resultsLoading.hidden = true;
      resultsContent.hidden = true;
      resultsError.hidden = false;
      resultsRetry.disabled = false;
      resultsErrorText.textContent = error.status === 409
        ? `results are not ready. the server says: ${ensurePeriod(error.message)} reload to resume grading.`
        : `could not load results. ${ensurePeriod(error.message)}`;
    }
  }

  function applyItems(data) {
    const items = Array.isArray(data.items) ? data.items : [];
    const progress = data.progress && typeof data.progress === "object" ? data.progress : {};
    const votedIds = Array.isArray(progress.voted_ids) ? progress.voted_ids : [];

    state.items = items;
    state.votedIds = new Set(votedIds.filter((id) => typeof id === "string"));
    state.progress = {
      voted: Number.isFinite(progress.voted) ? progress.voted : state.votedIds.size,
      total: Number.isFinite(progress.total) ? progress.total : items.length,
      complete: Boolean(progress.complete),
    };
    state.current = null;
  }

  async function boot() {
    const token = ++state.loadToken;
    setView("boot");
    bootText.textContent = "loading items";
    bootRetry.hidden = true;

    try {
      const data = await requestJSON("/api/items");
      if (token !== state.loadToken) return;
      applyItems(data);

      if (state.progress.complete) {
        await loadResults();
        return;
      }
      nextItem();
    } catch (error) {
      if (token !== state.loadToken) return;
      bootText.textContent = `could not load items. ${ensurePeriod(error.message)}`;
      bootRetry.hidden = false;
    }
  }

  document.addEventListener("keydown", (event) => {
    if (state.view !== "quiz" || event.defaultPrevented || event.repeat || event.isComposing) return;
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (isTypingTarget(event.target)) return;

    const key = String(event.key).toLowerCase();
    let choice = null;
    if (key === "1" || key === "a") choice = "A";
    else if (key === "2" || key === "b") choice = "B";
    else if (key === "3" || key === "t") choice = "tie";
    if (!choice) return;

    event.preventDefault();
    vote(choice);
  });

  actions.addEventListener("click", (event) => {
    const target = event.target instanceof Element
      ? event.target.closest("button[data-choice]")
      : null;
    if (!target || !actions.contains(target)) return;
    vote(target.dataset.choice || "");
  });

  graderInput.addEventListener("input", saveGrader);
  bootRetry.addEventListener("click", boot);
  resultsRetry.addEventListener("click", loadResults);

  loadGrader();
  boot();
})();
