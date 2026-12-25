document.addEventListener("DOMContentLoaded", () => {
  chrome.storage.sync.get(
    { serverPort: 7341, extractChats: false, autoShow: true },
    (items) => {
      document.getElementById("serverPort").value = items.serverPort;
      document.getElementById("extractChats").checked = items.extractChats;
      document.getElementById("autoShow").checked = items.autoShow;
    }
  );

  chrome.storage.local.get({ serverKey: "" }, (items) => {
    document.getElementById("serverKey").value = items.serverKey;
  });

  document.getElementById("save").addEventListener("click", () => {
    const port = parseInt(document.getElementById("serverPort").value, 10);
    if (isNaN(port) || port < 1024 || port > 65535) {
      document.getElementById("status").textContent = "Invalid port number.";
      document.getElementById("status").style.color = "#ff6b6b";
      return;
    }
    chrome.storage.local.set({ serverKey: document.getElementById("serverKey").value.trim() });
    chrome.storage.sync.set({
      serverPort: port,
      extractChats: document.getElementById("extractChats").checked,
      autoShow: document.getElementById("autoShow").checked,
    }, () => {
      const s = document.getElementById("status");
      s.textContent = "Saved!";
      s.style.color = "#6bcb77";
      setTimeout(() => { s.textContent = ""; }, 2000);
    });
  });
});
