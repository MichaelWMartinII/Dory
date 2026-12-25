/**
 * Dory Memory — Base Content Script
 *
 * Injects the sidebar panel and provides shared utilities.
 * Site-specific scripts (claude.js, chatgpt.js, etc.) call
 * window.DoryBase.init() with site-specific selectors.
 */

(function () {
  if (window.__doryLoaded) return;
  window.__doryLoaded = true;

  // ------------------------------------------------------------------
  // Sidebar DOM
  // ------------------------------------------------------------------

  let panel = null;
  let visible = false;

  function createPanel() {
    panel = document.createElement("div");
    panel.id = "dory-panel";
    panel.innerHTML = `
      <div id="dory-header">
        <span id="dory-title">🐟 Dory</span>
        <div id="dory-header-actions">
          <button id="dory-refresh" title="Refresh memories">↻</button>
          <button id="dory-collapse" title="Collapse">×</button>
        </div>
      </div>
      <div id="dory-status"></div>
      <div id="dory-context"></div>
      <div id="dory-observe-section">
        <textarea id="dory-observe-input" placeholder="Observe a memory…" rows="2"></textarea>
        <div id="dory-observe-controls">
          <select id="dory-observe-type">
            <option value="CONCEPT">CONCEPT</option>
            <option value="PREFERENCE">PREFERENCE</option>
            <option value="EVENT">EVENT</option>
            <option value="ENTITY">ENTITY</option>
            <option value="BELIEF">BELIEF</option>
          </select>
          <button id="dory-observe-btn">Store</button>
        </div>
      </div>
    `;
    document.body.appendChild(panel);

    document.getElementById("dory-collapse").addEventListener("click", hidePanel);
    document.getElementById("dory-refresh").addEventListener("click", () => queryDory(""));
    document.getElementById("dory-observe-btn").addEventListener("click", observeMemory);
  }

  function showPanel() {
    if (!panel) createPanel();
    panel.classList.add("dory-visible");
    visible = true;
    checkServer();
  }

  function hidePanel() {
    if (panel) panel.classList.remove("dory-visible");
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
      ? "⚠ Add your access key in the Dory extension options"
      : "⚠ Dory offline — run: dory serve";
  }

  async function checkServer() {
    setStatus("Connecting…");
    const r = await msg("DORY_HEALTH");
    if (r.error) {
      setStatus(serverError(r), "error");
    } else {
      queryDory("");
    }
  }

  async function queryDory(topic) {
    setStatus("Loading memories…");
    const r = await msg("DORY_QUERY", { topic: topic || document.title });
    if (r.error) {
      setStatus(serverError(r), "error");
      return;
    }
    setStatus(`${r.node_count} active nodes`, "ok");
    renderContext(r.context);
  }

  async function observeMemory() {
    const content = document.getElementById("dory-observe-input").value.trim();
    if (!content) return;
    const nodeType = document.getElementById("dory-observe-type").value;
    setStatus("Storing…");
    const r = await msg("DORY_OBSERVE", { content, nodeType });
    if (r.error) {
      setStatus(r.error === "unauthorized" ? serverError(r) : "⚠ Store failed", "error");
    } else {
      setStatus(`Stored: ${r.id}`, "ok");
      document.getElementById("dory-observe-input").value = "";
    }
  }

  // ------------------------------------------------------------------
  // Render
  // ------------------------------------------------------------------

  function setStatus(text, cls = "") {
    const el = document.getElementById("dory-status");
    if (!el) return;
    el.textContent = text;
    el.className = cls ? `dory-status-${cls}` : "";
  }

  function renderContext(context) {
    const el = document.getElementById("dory-context");
    if (!el) return;
    if (!context || context.startsWith("(no relevant")) {
      el.innerHTML = '<p class="dory-empty">No memories found for this topic.</p>';
      return;
    }
    // Render markdown-ish sections as simple HTML
    el.innerHTML = context
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/^## (.+)$/gm, '<h3>$1</h3>')
      .replace(/^- (.+)$/gm, '<p class="dory-node">$1</p>')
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
      const r = await msg("DORY_INGEST", { userTurn, assistantTurn, sessionId });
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
    if (visible) queryDory(userTurn.slice(0, 100));
  }

  window.DoryBase = {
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
    query: queryDory,
    toggle: togglePanel,
  };

  // Listen for toggle from keyboard shortcut
  chrome.runtime.onMessage.addListener((m) => {
    if (m.type === "DORY_TOGGLE") togglePanel();
  });
})();
