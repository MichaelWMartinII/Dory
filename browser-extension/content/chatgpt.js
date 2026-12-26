/**
 * Captain Cuttle — chatgpt.com content script
 */
(function () {
  const INPUT_SELECTOR = "#prompt-textarea";
  const RESPONSE_SELECTOR = '[data-message-author-role="assistant"]';

  let lastUserTurn = "";

  function getInputText() {
    const el = document.querySelector(INPUT_SELECTOR);
    return el ? (el.value ?? el.innerText).trim() : "";
  }

  function watchResponses(callback) {
    const container = document.querySelector("main") || document.body;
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
    sessionId: () => `chatgpt-${location.pathname.split("/").filter(Boolean).pop() || "new"}`,
  });
})();
