const byId = (id) => document.getElementById(id);
const accountForm = byId("account-form");
const itemForm = byId("item-form");
const photo = byId("photo");
const dateScanStatus = byId("date-scan-status") || document.createElement("small");
if (!dateScanStatus.isConnected) {
  dateScanStatus.id = "date-scan-status";
  dateScanStatus.setAttribute("role", "status");
  byId("date-preview").after(dateScanStatus);
}
let current;
let selection;
let loading = false;
let selectedArea = "all";
let datePhotoUrl;
let shelfLife;
let detectedDates;
let kindPicked = false;
let dateEdited = false;
let dateResult;
let estimateRevision = 0;
let estimateTimer;
let dateScanRevision = 0;
let scanningDate = false;
const areaButtons = [...document.querySelectorAll("[data-area]")];
const errors = {
  invalid_credentials: "帳號或密碼不正確。",
  invalid_username: "請輸入 2 到 32 字的帳號，可用文字、數字、底線、點或連字號。",
  invalid_password: "密碼長度需為 8 到 128 字。",
  username_taken: "這個帳號已存在，請登入或換個名稱。",
  login_required: "請先登入。",
  invalid_image: "請拍攝或選擇 JPG 或 PNG 圖片。",
  image_too_large: "圖片尺寸過大，請改用較小的圖片。",
  upload_too_large: "檔案超過 16 MB，請改用較小的圖片。",
  barcode_not_found: "找不到條碼。請靠近並對焦，拍下完整條紋和左右留白，也可直接輸入條碼下方的數字。",
  invalid_barcode: "條碼位數或檢查碼有誤，請核對包裝上的數字。",
  multiple_barcodes: "找到多個條碼，請只拍一個商品。",
  decoder_unavailable: "條碼辨識服務暫時無法使用。",
  ocr_unavailable: "效期辨識服務暫時無法使用，請手動輸入。",
  product_name_required: "請輸入商品名稱。",
  invalid_expiry_date: "請選擇有效的效期。",
  invalid_manufactured_on: "請核對製造日期，製造日期應早於或等於有效期限。",
  invalid_shelf_life: "要記住保存期限，請輸入製造日期及晚於製造日的有效期限。",
  shelf_life_mismatch: "手動改過的效期和計算結果不同，請重新計算或取消保存期限。",
  shelf_life_unknown: "這個商品還沒有保存期限資料。",
  invalid_storage_area: "請選擇冰箱分區。",
  operation_busy: "已有一筆待確認操作，請等該筆完成或取消。",
  access_denied: "權限不足。這件私人食物或這筆操作不屬於你。",
  inventory_not_found: "這件食物已不在庫存中。",
  operation_finished: "這筆操作已結束。",
};

function show(text, isError = false) {
  const message = byId("message");
  message.textContent = text;
  message.toggleAttribute("data-error", isError);
}

async function api(path, options = {}) {
  const response = await fetch("/api" + path, options);
  const data = await response.json();
  if (!response.ok && !options.acceptError?.includes(data.error)) {
    throw new Error(errors[data.error] || "操作失敗，請再試一次。", { cause: data.error });
  }
  return data;
}

function post(path, body = {}) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

function upload(path, file, acceptError = [], fields = {}) {
  const form = new FormData();
  form.set("photo", file);
  for (const [name, value] of Object.entries(fields)) form.set(name, value);
  return api(path, { method: "POST", body: form, acceptError });
}

function requestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function renderItems(items) {
  const list = byId("inventory");
  const mine = byId("inventory-filter").value === "mine";
  const scoped = mine ? items.filter((item) => item.mine) : items;
  const visible = selectedArea === "all" ? scoped : scoped.filter((item) => item.storage_area === selectedArea);
  for (const button of areaButtons) {
    const area = button.dataset.area;
    button.setAttribute("aria-pressed", String(selectedArea === area));
    const count = button.querySelector("small");
    if (count) count.textContent = scoped.filter((item) => item.storage_area === area).length + " 件";
  }
  list.replaceChildren();
  if (!visible.length) {
    const text = selectedArea !== "all" ? "這個分區目前沒有符合的商品。" :
      mine ? "目前沒有自己登錄的在庫商品。" : "目前沒有食物。";
    list.append(document.createTextNode(text));
  }
  for (const item of visible) {
    const row = document.createElement("li");
    row.className = "row";
    const label = document.createElement("span");
    label.textContent = item.name;
    const detail = document.createElement("small");
    detail.textContent = "#" + item.inventory_id + " · " + (item.expiry_date || "未填效期") +
      " · " + current.storage_areas[item.storage_area] + (item.private ? " · 私人" : " · 共用");
    label.append(detail);
    const button = document.createElement("button");
    button.className = "secondary";
    button.textContent = item.can_take ? "申請取出" : "私人食物";
    button.disabled = !item.can_take || current.busy;
    button.addEventListener("click", () => run(async () => {
      await post("/operations", { action: "out", request_id: requestId(), inventory_id: item.inventory_id });
      await refresh();
      show("");
    }));
    row.append(label, button);
    list.append(row);
  }
}

byId("inventory-filter").addEventListener("change", () => {
  if (current) renderItems(current.items);
});
for (const button of areaButtons) {
  button.addEventListener("click", () => {
    selectedArea = button.dataset.area;
    if (current) renderItems(current.items);
  });
}

function render(state) {
  current = state;
  accountForm.hidden = true;
  byId("fridge").hidden = false;
  byId("logout").hidden = false;
  byId("admin-link").hidden = !state.admin_access;
  byId("account").textContent = state.username;
  const light = byId("light");
  light.dataset.color = state.light.color;
  light.textContent = { red: "紅燈 · 有食物逾期", yellow: "黃燈 · 有食物即將到期", off: "無效期警示" }[state.light.color];
  byId("pending").hidden = !state.busy;
  byId("pending-actions").hidden = !state.pending;
  const op = state.pending;
  byId("pending-details").textContent = op
    ? (op.action === "in" ? "入庫 " : "取出 ") + op.name + " · " + state.storage_areas[op.storage_area] +
      (op.expiry_date ? " · " + op.expiry_date : "")
    : "另一個帳號正在操作。";
  byId("confirm").textContent = op?.action === "in" ? "確認入庫" : "確認取出";
  byId("check-in").hidden = state.busy;
  renderItems(state.items);
  const history = byId("history");
  history.replaceChildren();
  if (!state.history.length) history.append(document.createTextNode("目前沒有紀錄。"));
  for (const entry of state.history) {
    const row = document.createElement("li");
    row.textContent = (entry.status === "cancelled" ? "已取消" : "已確認") +
      (entry.action === "in" ? "入庫 " : "取出 ") + entry.name +
      (entry.inventory_id ? " · #" + entry.inventory_id : "");
    const time = document.createElement("small");
    time.textContent = "操作者 " + entry.operator + " · " +
      new Date(entry.finished_at).toLocaleString("zh-TW", { timeZone: "Asia/Taipei" });
    row.append(time);
    history.append(row);
  }
}

function signedOut() {
  current = null;
  clearItem();
  byId("inventory-filter").value = "all";
  selectedArea = "all";
  accountForm.hidden = false;
  byId("fridge").hidden = true;
  byId("logout").hidden = true;
  byId("admin-link").hidden = true;
}

async function refresh() {
  try {
    render(await api("/state"));
  } catch (error) {
    if (error.cause !== "login_required") throw error;
    signedOut();
  }
}

async function run(task, status = "") {
  if (loading) return;
  loading = true;
  if (status) show(status);
  try {
    await task();
  } catch (error) {
    show(error.cause ? error.message : "連線或操作未完成，請稍後重試。", true);
    if (current && error.cause !== "ocr_unavailable") {
      try { await refresh(); } catch { /* Keep the current state until the connection returns. */ }
    }
  } finally {
    loading = false;
  }
}

accountForm.addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    await post("/" + (event.submitter?.value || "login"), {
      username: byId("username").value.trim(), password: byId("password").value,
    });
    accountForm.reset();
    await refresh();
    show("");
  });
});

byId("logout").addEventListener("click", () => run(async () => {
  await post("/logout");
  signedOut();
  show("");
}));

const observedDate = byId("observed-date");
const dateKind = byId("date-kind");
const periodAmount = byId("period-amount");
const periodUnit = byId("period-unit");
const dateChoice = byId("date-choice");

function setDatePreview(file) {
  const preview = byId("date-preview");
  if (datePhotoUrl) URL.revokeObjectURL(datePhotoUrl);
  datePhotoUrl = file ? URL.createObjectURL(file) : null;
  preview.hidden = !datePhotoUrl;
  if (datePhotoUrl) preview.src = datePhotoUrl;
  else preview.removeAttribute("src");
}

function showDateResult(expiry = "", info = "", period = null, manufactured = null) {
  dateResult = expiry ? { expiry, period, manufactured } : null;
  byId("expiry").value = expiry || "—";
  byId("estimate-info").textContent = info;
  byId("request-in").disabled = scanningDate || !dateResult;
}

function updateDateResult() {
  const revision = ++estimateRevision;
  clearTimeout(estimateTimer);
  const kind = dateKind.value;
  const observed = observedDate.value;
  const firstManufacture = kind === "manufacture" && !shelfLife;
  byId("custom-period").hidden = !firstManufacture;
  periodAmount.required = firstManufacture;
  periodAmount.disabled = periodUnit.disabled = !firstManufacture;
  if (!observed || !kind) {
    showDateResult();
    return;
  }
  if (kind === "expiry") {
    showDateResult(observed);
    return;
  }

  const period = firstManufacture && periodAmount.value && periodAmount.validity.valid
    ? { period: Number(periodAmount.value), unit: periodUnit.value }
    : null;
  if (!shelfLife && !period) {
    showDateResult("", "填一次保存期限，確認入庫後會記住。");
    return;
  }

  const query = new URLSearchParams({ manufactured_on: observed });
  if (period) {
    query.set("period", period.period);
    query.set("unit", period.unit);
  }
  const path = "/products/" + selection.barcode + "/expiry-estimate?" + query;
  showDateResult("", "正在計算截止日期…");
  estimateTimer = setTimeout(async () => {
    try {
      const result = await api(path);
      if (revision !== estimateRevision) return;
      showDateResult(result.expiry_date, shelfLife ? "依已保存的期限推算" : "確認入庫後會記住這個保存期限",
        period, observed);
    } catch (error) {
      if (revision === estimateRevision) showDateResult("", error.cause ? error.message : "暫時無法計算，請修改日期後重試。");
    }
  }, 180);
}

function showCandidates() {
  if (!detectedDates) {
    dateChoice.replaceChildren();
    byId("candidates").hidden = true;
    return [];
  }
  const { expiry, manufacture, unlabeled } = detectedDates;
  const kind = dateKind.value;
  const preferred = detectedDates[kind];
  const other = kind === "expiry" ? manufacture : expiry;
  const dates = kind
    ? (preferred.length ? preferred : unlabeled.length ? unlabeled : other)
    : [...new Set([...expiry, ...manufacture, ...unlabeled])].sort();
  dateChoice.replaceChildren(new Option("選擇日期", ""));
  for (const date of dates) dateChoice.add(new Option(date, date));
  byId("candidates").hidden = dates.length < 2;
  if (!dateEdited) observedDate.value = dates.length === 1 ? dates[0] : "";
  if (dates.includes(observedDate.value)) dateChoice.value = observedDate.value;
  return dates;
}

function readDateResult(result) {
  const datesFromApi = result.date_candidates || [];
  const manufactured = result.manufacture_candidates || [];
  detectedDates = result.observed_dates || {
    expiry: [], manufacture: manufactured,
    unlabeled: datesFromApi.filter((date) => !manufactured.includes(date)),
    month_days: result.manufacture_month_days || [],
  };
  dateEdited = false;
  if (shelfLife && !kindPicked) {
    dateKind.value = detectedDates?.expiry.length ? "expiry" : "manufacture";
  }
  const dates = showCandidates();
  updateDateResult();
  const status = dateScanStatus;
  if (dates.length) {
    status.textContent = dates.length === 1 ? "已填入 " + dates[0] + "，請核對。" : "讀到多個日期，請選擇或修正。";
  } else if (detectedDates?.month_days.length) {
    status.textContent = "讀到月日 " + detectedDates.month_days.join("、") + "，請補上完整日期。";
  } else {
    status.textContent = datePhotoUrl ? "這張照片未讀到完整日期，請重拍或手動填寫。" : "";
  }
  show("");
}

dateKind.addEventListener("change", () => {
  kindPicked = true;
  showCandidates();
  updateDateResult();
});
observedDate.addEventListener("input", () => {
  dateEdited = true;
  updateDateResult();
});
dateChoice.addEventListener("change", () => {
  if (!dateChoice.value) return;
  observedDate.value = dateChoice.value;
  dateEdited = true;
  updateDateResult();
});
periodAmount.addEventListener("input", updateDateResult);
periodUnit.addEventListener("change", updateDateResult);

function setProduct(result) {
  selection = { barcode: result.barcode, request_id: requestId() };
  shelfLife = result.shelf_life;
  byId("product").textContent = result.name ? result.name + " · " + result.barcode : result.barcode;
  byId("new-product").hidden = Boolean(result.name);
  byId("name").required = !result.name;
  itemForm.hidden = false;
  readDateResult(result);
}

function clearItem() {
  itemForm.hidden = true;
  itemForm.reset();
  setDatePreview();
  ++dateScanRevision;
  scanningDate = false;
  dateScanStatus.textContent = "";
  selection = null;
  shelfLife = null;
  detectedDates = null;
  dateEdited = false;
  kindPicked = false;
  showCandidates();
  updateDateResult();
}

function scanFile(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  run(async () => {
    clearItem();
    await setProduct(await upload("/scan", file, ["product_not_found"], { barcode_only: "1" }));
  }, "正在辨識商品…");
}

const gallery = byId("gallery-photo");
photo.addEventListener("change", () => scanFile(photo));
gallery.addEventListener("change", () => scanFile(gallery));
byId("gallery-button").addEventListener("click", () => gallery.click());

byId("barcode-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const barcode = byId("manual-barcode").value;
  run(async () => {
    clearItem();
    const result = await api("/products/" + encodeURIComponent(barcode), { acceptError: ["product_not_found"] });
    await setProduct(result);
  }, "正在查詢商品…");
});

const datePhoto = byId("date-photo");
datePhoto.addEventListener("change", async () => {
  const file = datePhoto.files[0];
  datePhoto.value = "";
  if (!file || !selection) return;
  const revision = ++dateScanRevision;
  const kind = dateKind.value;
  const status = dateScanStatus;
  setDatePreview(file);
  scanningDate = true;
  ++estimateRevision;
  clearTimeout(estimateTimer);
  showDateResult();
  status.textContent = "正在辨識日期…";
  try {
    const result = await upload("/scan-dates", file, [], { kind });
    if (revision !== dateScanRevision) return;
    scanningDate = false;
    readDateResult(result);
  } catch (error) {
    if (revision !== dateScanRevision) return;
    scanningDate = false;
    updateDateResult();
    status.textContent = error.cause ? error.message : "日期照片未完成上傳，請重拍或手動填寫。";
  }
});

itemForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!selection || scanningDate || !dateResult) return;
  const { expiry, period, manufactured } = dateResult;
  run(async () => {
    await post("/operations", {
      action: "in", ...selection, name: byId("name").value.trim(),
      expiry_date: expiry, private: byId("private").checked,
      storage_area: byId("storage-area").value,
      manufactured_on: manufactured, remember_shelf_life: Boolean(period),
      shelf_life_period: period,
    });
    clearItem();
    await refresh();
    show("");
  });
});

for (const decision of ["confirm", "cancel"]) {
  byId(decision).addEventListener("click", () => run(async () => {
    if (!current?.pending) return;
    const done = await post("/operations/" + current.pending.operation_id + "/" + decision);
    await refresh();
    show(decision === "cancel" ? "已取消。" : "已完成" +
      (done.action === "in" ? "入庫" : "取出") + "，庫存編號 #" + done.inventory_id + "。");
  }));
}

run(refresh);
setInterval(() => { if (current && !document.hidden) run(refresh); }, 15000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) run(refresh); });
