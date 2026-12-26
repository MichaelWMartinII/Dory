/**
 * Captain Cuttle — gemini.google.com content script
 */
(function () {
  const INPUT_SELECTOR = "rich-textarea .ql-editor";
  const RESPONSE_SELECTOR = "model-response .response-content";

  const SESSION_ID = `gemini-${Date.now()}`;

  let lastUserTurn = "";

  function getInputText() {
    const el = document.querySelector(INPUT_SELECTOR);
    return el ? el.innerText.trim() : "";
  }

  function watchResponses(callback) {
    const container = document.querySelector("chat-window") || document.body;
    new MutationObserver(() => {
      const turns = document.querySelectorAll(RESPONSE_SELECTOR);
      if (!turns.length) return;
      const last = turns[turns.length - 1];
      const text = last.innerText.trim();
      if (text && lastUserTurn && text !== window.__captaincuttleLastResponse) {
        window.__captaincuttleLastResponse = text;
        callback({ userTurn: lastUserTurn, assistantTurn: text });
      }
    }).observe(container, { childList: true, subtree: true });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        const t = getInputText();
        if (t) lastUserTurn = t;
      }
    }, true);
  }

  window.CaptainCuttleBase.init({
    getInputText,
    onResponse: watchResponses,
    sessionId: () => SESSION_ID,
  });
})();
