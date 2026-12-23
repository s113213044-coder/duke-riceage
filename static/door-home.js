(() => {
  "use strict";
  const box = document.getElementById("qr-door-controls");
  const button = document.getElementById("qr-door-relock");
  const status = document.getElementById("qr-door-status");
  if (!box || !button || !status) return;
  let generation = 0;
  function clear() { ++generation; box.hidden = true; }
  document.getElementById("logout")?.addEventListener("click", clear);
  async function check() {
    const now = ++generation;
    try {
      const res = await fetch("/api/door/grant", {credentials:"same-origin", cache:"no-store"});
      const data = await res.json();
      if (now === generation) box.hidden = !res.ok || !data.can_relock;
    } catch { if (now === generation) box.hidden = true; }
  }
  button.addEventListener("click", async () => {
    if (button.disabled || !confirm("\u8acb\u78ba\u8a8d\u51b0\u7bb1\u9580\u5df2\u95dc\u9589\uff0c\u8981\u4e0a\u9396\u55ce\uff1f")) return;
    button.disabled = true;
    try {
      const res = await fetch("/api/door/relock", {method:"POST", credentials:"same-origin",
        headers:{"Content-Type":"application/json"}, body:"{}", cache:"no-store"});
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "failed");
      status.textContent = "\u5df2\u767c\u9001\u4e0a\u9396\u6307\u4ee4\u3002";
      button.hidden = true;
    } catch {
      status.textContent = "\u4e0a\u9396\u672a\u78ba\u8a8d\uff0c\u8acb\u91cd\u8a66\u6216\u91cd\u65b0\u6383\u63cf QR\u3002";
      button.disabled = false;
    }
  });
  check();
})();
