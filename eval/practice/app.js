(() => {
  "use strict";

  const STORAGE_KEY = "practice:friend";
  const state = {
    friends: [],
    current: null,
    messages: [],
    seedReal: null,
    links: [],
    busy: false,
    lastPrompt: "",
    debug: false,
  };

  const el = {
    friends: document.getElementById("friends"),
    how: document.getElementById("how"),
    friendName: document.getElementById("friend-name"),
    profile: document.getElementById("profile"),
    linkStrip: document.getElementById("link-strip"),
    reelSummary: document.getElementById("reel-summary"),
    messages: document.getElementById("messages"),
    starters: document.getElementById("starters"),
    seed: document.getElementById("seed"),
    seedNote: document.getElementById("seed-note"),
    reveal: document.getElementById("reveal"),
    realPanel: document.getElementById("real-panel"),
    clear: document.getElementById("clear"),
    composer: document.getElementById("composer"),
    input: document.getElementById("input"),
    send: document.getElementById("send"),
    debug: document.getElementById("debug"),
    status: document.getElementById("status"),
    debugPanel: document.getElementById("debug-panel"),
    prompt: document.getElementById("prompt"),
  };

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  async function requestJSON(url, options = {}) {
    const response = await fetch(url, {
      cache: "no-store",
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
      },
      ...options,
    });
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    if (!response.ok) {
      throw new Error((data && data.error) || `request failed with ${response.status}`);
    }
    return data;
  }

  function setStatus(text) {
    el.status.textContent = text || "";
  }

  function saveFriend(id) {
    try {
      localStorage.setItem(STORAGE_KEY, id);
    } catch {
      // Storage is optional.
    }
  }

  function renderFriends() {
    el.friends.replaceChildren();
    for (const friend of state.friends) {
      const button = make("button", "friend-btn", friend.name);
      button.type = "button";
      button.dataset.friend = friend.id;
      if (state.current && state.current.id === friend.id) button.classList.add("active");
      button.addEventListener("click", () => selectFriend(friend.id));
      el.friends.append(button);
    }
  }

  function selectFriend(id) {
    const friend = state.friends.find((f) => f.id === id);
    if (!friend) return;
    state.current = friend;
    state.messages = [];
    state.seedReal = null;
    state.lastPrompt = "";
    state.busy = false;
    saveFriend(friend.id);
    renderFriends();
    el.friendName.textContent = friend.name;
    el.profile.textContent = friend.profile || "no lane card";
    el.input.placeholder = friend.mode === "reel"
      ? "paste a reel creator, caption, or URL..."
      : `type as ${friend.name}...`;
    el.seed.hidden = friend.mode === "reel";
    el.how.textContent = friend.mode === "reel"
      ? "You paste a reel as Tamim. The clone always answers here, in a few words."
      : "You type as the friend. The clone answers as ahsan, using that friend's lane card, examples, and bursts.";
    el.input.value = "";
    el.input.disabled = false;
    el.send.disabled = false;
    el.realPanel.hidden = true;
    el.seedNote.hidden = true;
    el.debugPanel.hidden = true;
    renderLinks([]);
    el.prompt.textContent = "";
    renderStarters();
    renderMessages();
    setStatus("");
    el.input.focus();
  }

  function renderStarters() {
    el.starters.replaceChildren();
    if (!state.current) return;
    for (const starter of state.current.starters || []) {
      const chip = make("button", "chip", starter);
      chip.type = "button";
      chip.addEventListener("click", () => {
        el.input.value = starter;
        el.input.focus();
      });
      el.starters.append(chip);
    }
  }

  function renderMessages() {
    el.messages.replaceChildren();
    if (!state.messages.length) {
      const emptyText = state.current
        ? (state.current.mode === "reel"
          ? "paste a reel."
          : `type as ${state.current.name}. the clone answers as ahsan.`)
        : "pick a friend to start";
      el.messages.append(make("p", "empty", emptyText));
      return;
    }
    for (const message of state.messages) {
      if (message.role === "note") {
        el.messages.append(make("p", "msg-note", message.text));
        continue;
      }
      const role = message.role === "me" ? "me" : "them";
      const wrapper = make("div", `msg ${role}`);
      const label = role === "me" ? "ahsan" : "them";
      wrapper.append(make("span", "role", label));
      wrapper.append(make("p", "bubble", message.text));
      el.messages.append(wrapper);
    }
    el.messages.scrollTop = el.messages.scrollHeight;
  }

  function addMessage(role, text) {
    state.messages.push({ role, text });
    renderMessages();
  }

  function renderLinks(links) {
    state.links = Array.isArray(links) ? links : [];
    el.linkStrip.replaceChildren();
    if (!state.links.length) {
      el.linkStrip.hidden = true;
      return;
    }
    for (const link of state.links) {
      const card = document.createElement("a");
      card.className = "link-card";
      card.href = link.url;
      card.target = "_blank";
      card.rel = "noopener noreferrer";
      if (!link.ok) card.classList.add("error");
      card.append(
        make("span", "site", link.site || (link.ok ? "link" : "unread")),
        make("span", "title", link.title || link.url || "link"),
      );
      card.title = link.ok
        ? `${link.title || link.url}${link.site ? ` (${link.site})` : ""}`
        : `could not read: ${link.error || link.url}`;
      el.linkStrip.append(card);
    }
    el.linkStrip.hidden = false;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function renderReelSummary(text) {
    const value = String(text || "").trim();
    if (!value) {
      el.reelSummary.hidden = true;
      el.reelSummary.textContent = "";
      return;
    }
    el.reelSummary.textContent = `watched: ${value}`;
    el.reelSummary.hidden = false;
  }

  async function sendMessage(event) {
    event.preventDefault();
    if (state.busy || !state.current) return;
    const text = el.input.value.trim();
    if (!text) return;

    state.busy = true;
    el.send.disabled = true;
    el.input.disabled = true;
    el.seedNote.hidden = true;
    el.realPanel.hidden = true;
    addMessage("them", text);
    el.input.value = "";
    renderLinks([]);
    renderReelSummary("");
    setStatus("ahsan is typing...");

    try {
      const data = await requestJSON("/api/chat", {
        method: "POST",
        body: JSON.stringify({
          friend: state.current.id,
          messages: state.messages,
          debug: state.debug,
        }),
      });
      renderReelSummary(data.reel_summary || "");
      if (data.no_reply) {
        addMessage("note", "left it on read");
        setStatus("left on read");
        renderLinks(data.links || []);
        return;
      }
      const replies = Array.isArray(data.replies) && data.replies.length
        ? data.replies
        : [data.reply || "(no reply)"];
      for (let i = 0; i < replies.length; i += 1) {
        addMessage("me", replies[i]);
        if (i < replies.length - 1) await sleep(380);
      }
      renderLinks(data.links || []);
      renderReelSummary(data.reel_summary || "");
      if (state.debug && data.prompt) {
        state.lastPrompt = data.prompt;
        el.prompt.textContent = data.prompt;
        el.debugPanel.hidden = false;
      }
      setStatus(`${data.elapsed_ms} ms${state.links.length ? ` · read ${state.links.length}` : ""}`);
    } catch (error) {
      setStatus(`not sent: ${error.message}`);
    } finally {
      state.busy = false;
      el.send.disabled = false;
      el.input.disabled = false;
      el.input.focus();
    }
  }

  async function loadSeed() {
    if (!state.current || state.busy) return;
    setStatus("loading a real thread...");
    try {
      const data = await requestJSON(`/api/seed?friend=${encodeURIComponent(state.current.id)}`);
      state.messages = (data.context || []).map((message) => ({
        role: message.role === "me" ? "me" : "them",
        text: message.text,
      }));
      state.seedReal = data.real || "";
      state.lastPrompt = "";
      el.realPanel.hidden = true;
      el.debugPanel.hidden = true;
      el.seedNote.hidden = false;
      renderLinks([]);
      renderReelSummary("");
      renderMessages();
      setStatus(data.id ? `loaded ${data.id}` : "real thread loaded");
      el.input.focus();
    } catch (error) {
      setStatus(`could not load a thread: ${error.message}`);
    }
  }

  function revealReal() {
    if (!state.seedReal) return;
    el.realPanel.replaceChildren(
      make("span", "real-label", "real reply"),
      make("p", null, state.seedReal),
    );
    el.realPanel.hidden = false;
  }

  function clearChat() {
    state.messages = [];
    state.seedReal = null;
    state.lastPrompt = "";
    el.realPanel.hidden = true;
    el.seedNote.hidden = true;
    el.debugPanel.hidden = true;
    el.prompt.textContent = "";
    renderLinks([]);
    renderReelSummary("");
    renderMessages();
    setStatus("");
    el.input.focus();
  }

  async function boot() {
    setStatus("loading...");
    try {
      const data = await requestJSON("/api/friends");
      state.friends = Array.isArray(data.friends) ? data.friends : [];
      if (!state.friends.length) {
        setStatus("no friends configured");
        return;
      }
      renderFriends();
      let saved = "";
      try {
        saved = localStorage.getItem(STORAGE_KEY) || "";
      } catch {
        saved = "";
      }
      const start = state.friends.some((f) => f.id === saved) ? saved : state.friends[0].id;
      selectFriend(start);
    } catch (error) {
      setStatus(`could not load: ${error.message}`);
    }
  }

  el.composer.addEventListener("submit", sendMessage);
  el.seed.addEventListener("click", loadSeed);
  el.reveal.addEventListener("click", revealReal);
  el.clear.addEventListener("click", clearChat);
  el.debug.addEventListener("change", () => {
    state.debug = el.debug.checked;
    if (!state.debug) el.debugPanel.hidden = true;
    else if (state.lastPrompt) el.debugPanel.hidden = false;
  });
  el.input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      el.composer.requestSubmit();
    }
  });

  boot();
})();
