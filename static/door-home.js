(() => {
  "use strict";
  const box = document.getElementById("qr-door-controls");
  const button = document.getElementById("qr-door-relock");
  const status = document.getElementById("qr-door-status");
  if (!box || !button || !status) return;
  let generation = 0;
  const banner = document.getElementById("qr-door-mode");
  function render(data) {
    box.hidden = !data.can_relock;
    if (banner) {
      banner.hidden = false;
      banner.textContent = data.door_editable
        ? "\u89e3\u9396\u4e2d\uff1a\u53ef\u7de8\u8f2f\u98df\u7269\u3002"
        : data.door_in_use
          ? "\u51b0\u7bb1\u4f7f\u7528\u4e2d\uff1a\u6b64\u5e33\u865f\u53ea\u80fd\u67e5\u770b\u3002"
          : "\u9396\u9580\uff1a\u53ea\u80fd\u67e5\u770b\uff0c\u6383\u63cf QR \u89e3\u9396\u5f8c\u624d\u80fd\u7de8\u8f2f\u3002";
    }
  }
  window.LSADoorAccess = {render};
  function clear() { ++generation; box.hidden = true; }
  document.getElementById("logout")?.addEventListener("click", clear);
  async function check() {
    const now = ++generation;
    try {
      const res = await fetch("/api/door/grant", {credentials:"same-origin", cache:"no-store"});
      const data = await res.json();
      if (now === generation && res.ok) render(data);
    } catch { if (now === generation) box.hidden = true; }
  }
  button.addEventListener("click", async () => {
    if (button.disabled || !confirm("\u8acb\u78ba\u8a8d\u51b0\u7bb1\u9580\u5df2\u95dc\u9589\uff0c\u8981\u4e0a\u9396\u55ce\uff1f")) return;
    button.disabled = true;
    try {
      const res = await fetch("/api/door/relock", {method:"POST", credentials:"same-origin",
        headers:{"Content-Type":"application/json"}, body:"{}", cache:"no-store"});
      const data = await res.json();
      if (!res.ok || !data.ok) {
        if (data.error === "operation_busy") {
          status.textContent = "\u8acb\u5148\u78ba\u8a8d\u6216\u53d6\u6d88\u6b63\u5728\u8655\u7406\u7684\u98df\u7269\u64cd\u4f5c\u3002";
          button.disabled = false; return;
        }
        throw new Error(data.error || "failed");
      }
      status.textContent = "\u5df2\u767c\u9001\u4e0a\u9396\u6307\u4ee4\u3002";
      button.hidden = true;
      location.reload();
    } catch {
      status.textContent = "\u4e0a\u9396\u672a\u78ba\u8a8d\uff0c\u8acb\u91cd\u8a66\u6216\u91cd\u65b0\u6383\u63cf QR\u3002";
      button.disabled = false;
    }
  });
  check();
})();
