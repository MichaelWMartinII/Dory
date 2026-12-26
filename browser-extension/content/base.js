/**
 * Captain Cuttle — Base Content Script
 *
 * Injects the sidebar panel and provides shared utilities.
 * Site-specific scripts (claude.js, chatgpt.js, etc.) call
 * window.CaptainCuttleBase.init() with site-specific selectors.
 */

(function () {
  if (window.__captaincuttleLoaded) return;
  window.__captaincuttleLoaded = true;

  // ------------------------------------------------------------------
  // Sidebar DOM
  // ------------------------------------------------------------------

  let panel = null;
  let visible = false;

  function createPanel() {
    panel = document.createElement("div");
    panel.id = "captaincuttle-panel";
    panel.innerHTML = `
      <div id="captaincuttle-header">
        <span id="captaincuttle-title">Captain Cuttle</span>
        <div id="captaincuttle-header-actions">
          <button id="captaincuttle-refresh" title="Refresh memories">↻</button>
          <button id="captaincuttle-collapse" title="Collapse">×</button>
        </div>
      </div>
      <div id="captaincuttle-status"></div>
      <div id="captaincuttle-context"></div>
      <div id="captaincuttle-observe-section">
        <textarea id="captaincuttle-observe-input" placeholder="Observe a memory…" rows="2"></textarea>
        <div id="captaincuttle-observe-controls">
          <select id="captaincuttle-observe-type">
            <option value="CONCEPT">CONCEPT</option>
            <option value="PREFERENCE">PREFERENCE</option>
            <option value="EVENT">EVENT</option>
            <option value="ENTITY">ENTITY</option>
            <option value="BELIEF">BELIEF</option>
          </select>
          <button id="captaincuttle-observe-btn">Store</button>
        </div>
      </div>
    `;
    document.body.appendChild(panel);

    document.getElementById("captaincuttle-collapse").addEventListener("click", hidePanel);
    document.getElementById("captaincuttle-refresh").addEventListener("click", () => queryMemory(""));
    document.getElementById("captaincuttle-observe-btn").addEventListener("click", observeMemory);
  }

  function showPanel() {
    if (!panel) createPanel();
    panel.classList.add("captaincuttle-visible");
    visible = true;
    checkServer();
  }

  function hidePanel() {
    if (panel) panel.classList.remove("captaincuttle-visible");
    visible = false;
  }

  function togglePanel() {
    if (visible) hidePanel(); else showPanel();
  }

  // ------------------------------------------------------------------
  // Server comms
  // ------------------------------------------------------------------

  function msg(type, payload) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage({ type, ...payload }, (resp) => resolve(resp || {}));
    });
  }

  function serverError(r) {
    return r.error === "unauthorized"
      ? "⚠ Add your access key in the Captain Cuttle extension options"
      : "⚠ Captain Cuttle offline — run: captaincuttle serve";
  }

  async function checkServer() {
    setStatus("Connecting…");
    const r = await msg("CAPTAINCUTTLE_HEALTH");
    if (r.error) {
      setStatus(serverError(r), "error");
    } else {
      queryMemory("");
    }
  }

  async function queryMemory(topic) {
    setStatus("Loading memories…");
    const r = await msg("CAPTAINCUTTLE_QUERY", { topic: topic || document.title });
    if (r.error) {
      setStatus(serverError(r), "error");
      return;
    }
    setStatus(`${r.node_count} active nodes`, "ok");
    renderContext(r.context);
  }

  async function observeMemory() {
    const content = document.getElementById("captaincuttle-observe-input").value.trim();
    if (!content) return;
    const nodeType = document.getElementById("captaincuttle-observe-type").value;
    setStatus("Storing…");
    const r = await msg("CAPTAINCUTTLE_OBSERVE", { content, nodeType });
    if (r.error) {
      setStatus(r.error === "unauthorized" ? serverError(r) : "⚠ Store failed", "error");
    } else {
      setStatus(`Stored: ${r.id}`, "ok");
      document.getElementById("captaincuttle-observe-input").value = "";
    }
  }

  // ------------------------------------------------------------------
  // Render
  // ------------------------------------------------------------------

  function setStatus(text, cls = "") {
    const el = document.getElementById("captaincuttle-status");
    if (!el) return;
    el.textContent = text;
    el.className = cls ? `captaincuttle-status-${cls}` : "";
  }

  function renderContext(context) {
    const el = document.getElementById("captaincuttle-context");
    if (!el) return;
    if (!context || context.startsWith("(no relevant")) {
      el.innerHTML = '<p class="captaincuttle-empty">No memories found for this topic.</p>';
      return;
    }
    // Render markdown-ish sections as simple HTML
    el.innerHTML = context
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/^## (.+)$/gm, '<h3>$1</h3>')
      .replace(/^- (.+)$/gm, '<p class="captaincuttle-node">$1</p>')
      .replace(/\n{2,}/g, "\n");
  }

  // ------------------------------------------------------------------
  // Auto-extraction
  // ------------------------------------------------------------------

  // Replies arrive piece by piece. Wait until one has stopped growing.
  const SETTLE_MS = 2500;

  function settings() {
    return new Promise((resolve) => {
      chrome.storage.sync.get({ extractChats: false, autoShow: true }, resolve);
    });
  }

  async function onReply({ userTurn, assistantTurn }, sessionId) {
    // Read each time, so turning the option off stops it in open tabs too.
    if ((await settings()).extractChats) {
      const r = await msg("CAPTAINCUTTLE_INGEST", { userTurn, assistantTurn, sessionId });
      if (r.error) {
        setStatus(
          r.error === "unauthorized" || r.error === "offline"
            ? serverError(r)
            : "⚠ Couldn't save memories from this chat",
          "error"
        );
        return;
      }
    }
    if (visible) queryMemory(userTurn.slice(0, 100));
  }

  window.CaptainCuttleBase = {
    async init({ onResponse, sessionId }) {
      if (onResponse) {
        let timer = null;
        onResponse((turns) => {
          clearTimeout(timer);
          timer = setTimeout(() => onReply(turns, sessionId()), SETTLE_MS);
        });
      }
      if ((await settings()).autoShow) showPanel();
    },
    query: queryMemory,
    toggle: togglePanel,
  };

  // Listen for toggle from keyboard shortcut
  chrome.runtime.onMessage.addListener((m) => {
    if (m.type === "CAPTAINCUTTLE_TOGGLE") togglePanel();
  });
})();
