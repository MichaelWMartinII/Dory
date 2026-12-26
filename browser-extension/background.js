/**
 * Recordamur — Background Service Worker
 *
 * Handles all API calls to the local Recordamur REST server.
 * Content scripts send messages here; we make the fetch() calls
 * (content scripts can't hit localhost directly in some configurations).
 */

const DEFAULT_PORT = 7341;

async function getServerUrl() {
  return new Promise((resolve) => {
    chrome.storage.sync.get({ serverPort: DEFAULT_PORT }, (items) => {
      resolve(`http://127.0.0.1:${items.serverPort}`);
    });
  });
}

// The key stays in local storage: sync storage would copy it to other machines.
async function getServerKey() {
  return new Promise((resolve) => {
    chrome.storage.local.get({ serverKey: "" }, (items) => resolve(items.serverKey));
  });
}

async function recordamurFetch(path, options = {}) {
  const base = await getServerUrl();
  const key = await getServerKey();
  try {
    const resp = await fetch(`${base}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(key ? { Authorization: `Bearer ${key}` } : {}),
        ...(options.headers || {}),
      },
    });
    if (resp.status === 401) return { error: "unauthorized" };
    if (!resp.ok) {
      const text = await resp.text();
      return { error: `HTTP ${resp.status}: ${text}` };
    }
    return await resp.json();
  } catch (e) {
    return { error: "offline", message: e.message };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  switch (msg.type) {
    case "RECORDAMUR_HEALTH":
      recordamurFetch("/health").then(sendResponse);
      return true;

    case "RECORDAMUR_QUERY":
      recordamurFetch(`/query?topic=${encodeURIComponent(msg.topic)}&reference_date=${msg.referenceDate || ""}`)
        .then(sendResponse);
      return true;

    case "RECORDAMUR_OBSERVE":
      recordamurFetch("/observe", {
        method: "POST",
        body: JSON.stringify({ content: msg.content, node_type: msg.nodeType || "CONCEPT" }),
      }).then(sendResponse);
      return true;

    case "RECORDAMUR_INGEST":
      recordamurFetch("/ingest", {
        method: "POST",
        body: JSON.stringify({
          user_turn: msg.userTurn,
          assistant_turn: msg.assistantTurn,
          session_id: msg.sessionId || "",
        }),
      }).then(sendResponse);
      return true;

    case "RECORDAMUR_STATS":
      recordamurFetch("/stats").then(sendResponse);
      return true;

    default:
      sendResponse({ error: "unknown message type" });
  }
});

// Keyboard shortcut → toggle panel
chrome.commands.onCommand.addListener((command) => {
  if (command === "toggle-recordamur") {
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      if (tabs[0]) {
        chrome.tabs.sendMessage(tabs[0].id, { type: "RECORDAMUR_TOGGLE" });
      }
    });
  }
});
