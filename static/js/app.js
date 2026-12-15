const menuToggle = document.querySelector("[data-menu-open]");
const fiscalSuccess = document.querySelector("[data-fiscal-success]");
if (fiscalSuccess && typeof fiscalSuccess.showModal === "function") {
  fiscalSuccess.showModal();
  document.querySelector("[data-fiscal-success-fallback]").hidden = true;
}

document.querySelector("[data-fiscal-form-errors]")?.focus();
const fiscalForm = document.querySelector("[data-create-fiscal-year]");
if (fiscalForm) {
  const submit = fiscalForm.querySelector("[data-fiscal-submit]");
  const caption = submit.querySelector("span");
  fiscalForm.addEventListener("submit", () => {
    submit.disabled = true;
    caption.textContent = "در حال ایجاد سال مالی…";
  });
  window.addEventListener("pageshow", () => {
    submit.disabled = false;
    caption.textContent = "ایجاد سال مالی";
  });
}

const shareDialog = document.querySelector("[data-share-dialog]");
for (const form of document.querySelectorAll("[data-share-form]")) {
  form.addEventListener("submit", async (event) => {
    if (!shareDialog || typeof shareDialog.showModal !== "function") return;
    event.preventDefault();
    const panel = shareDialog.querySelector("[data-share-panel]");
    const status = shareDialog.querySelector("[data-share-status]");
    const data = new FormData(form);
    const filters = document.getElementById(form.dataset.shareFilterForm);
    if (filters) {
      for (const [name, value] of new FormData(filters)) data.set(name, value);
    }
    panel.hidden = true;
    status.textContent = "در حال ساخت لینک…";
    shareDialog.showModal();
    try {
      const response = await fetch(form.action, {method: "POST", body: data, headers: {Accept: "application/json"}});
      if (response.redirected || !response.headers.get("Content-Type")?.includes("application/json")) {
        throw new Error("لینک ساخته نشد. صفحه را تازه کنید و دوباره تلاش کنید.");
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "لینک ساخته نشد.");
      panel.querySelector("[data-share-link]").value = result.url;
      panel.querySelector("[data-share-message]").value = result.message;
      panel.querySelector("[data-share-local]").hidden = !result.local_only;
      panel.hidden = false;
      status.textContent = "لینک آماده ارسال است.";
    } catch (error) {
      status.textContent = error instanceof TypeError ? `ارتباط با ${document.body.dataset.appName} برقرار نشد. دوباره تلاش کنید.` : error.message;
    }
  });
}

for (const panel of document.querySelectorAll("[data-share-panel]")) {
  const status = panel.parentElement.querySelector("[data-share-status]");
  const link = panel.querySelector("[data-share-link]");
  const message = panel.querySelector("[data-share-message]");
  for (const button of panel.querySelectorAll("[data-share-copy]")) {
    button.addEventListener("click", async () => {
      const isLink = button.dataset.shareCopy === "link";
      const field = isLink ? link : message;
      try {
        await navigator.clipboard.writeText(field.value);
        status.textContent = isLink ? "لینک کپی شد." : "متن آماده کپی شد.";
      } catch {
        field.focus();
        field.select();
        status.textContent = "متن انتخاب شد. از گزینه کپی مرورگر یا دستگاه استفاده کنید.";
      }
    });
  }
  const native = panel.querySelector("[data-share-native]");
  native.hidden = typeof navigator.share !== "function";
  native.addEventListener("click", async () => {
    try {
      await navigator.share({text: message.value});
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = "ارسال مستقیم در دسترس نیست. متن را کپی کنید.";
    }
  });
}

function setMenu(open) {
  document.body.classList.toggle("menu-open", open);
  menuToggle?.setAttribute("aria-expanded", String(open));
}
menuToggle?.addEventListener("click", () => setMenu(!document.body.classList.contains("menu-open")));
document.querySelector("[data-menu-close]")?.addEventListener("click", () => setMenu(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("menu-open")) {
    setMenu(false);
    menuToggle?.focus();
  }
});

const persian = new Intl.NumberFormat("fa-IR");
function numberRows(container) {
  [...container.children].filter((row) => !row.hidden).forEach((row, index) => {
    const label = row.querySelector("[data-index]");
    if (label) label.textContent = persian.format(index + 1);
  });
}

document.addEventListener("click", (event) => {
  const target = event.target instanceof Element ? event.target : event.target.parentElement;
  const button = target?.closest("button[data-add], button[data-remove]");
  const group = button?.closest("[data-formset]");
  if (!group) return;
  const prefix = group.dataset.formset;
  const rows = Array.from(group.children).find((child) => child.hasAttribute("data-rows"));
  const total = group.querySelector(`input[name="${prefix}-TOTAL_FORMS"]`);
  if (!rows || !total) return;

  if (button.hasAttribute("data-add")) {
    const index = Number(total.value);
    const limit = Number(group.querySelector(`input[name="${prefix}-MAX_NUM_FORMS"]`)?.value);
    const template = Array.from(group.children).find((child) => child.matches("template[data-empty]"));
    if (!template || !Number.isInteger(index) || index < 0 || (limit > 0 && index >= limit)) return;
    let markup = template.innerHTML.split(`${prefix}-${group.dataset.emptyToken}`).join(`${prefix}-${index}`);
    if (prefix === "lines") markup = markup.split("ROWINDEX").join(String(index));
    rows.insertAdjacentHTML("beforeend", markup);
    event.preventDefault();
    total.value = String(index + 1);
    const method = rows.lastElementChild.querySelector("[data-settlement-method]");
    if (method) showSettlementFields(method);
    for (const input of rows.lastElementChild.querySelectorAll("[data-money-input]")) renderMoneyInput(input);
    if (prefix === "lines") updateWeight(rows.lastElementChild);
    if (prefix.startsWith("charges-")) updateWeight(group.closest("[data-row]"));
    rows.lastElementChild.querySelector("input:not([type=hidden]):not([type=checkbox]), select")?.focus();
  } else {
    const row = button.closest("[data-row]");
    const flag = row.querySelector('input[name$="-DELETE"]');
    if (flag) {
      flag.checked = true;
      for (const control of row.querySelectorAll("input, select, textarea")) {
        if (control !== flag) control.disabled = true;
      }
    }
    row.hidden = true;
    Array.from(group.children).find((child) => child.hasAttribute("data-add"))?.focus();
    if (prefix.startsWith("charges-")) updateWeight(group.closest("[data-row]"));
  }
  numberRows(rows);
});

for (const row of document.querySelectorAll("[data-row][hidden]")) {
  const flag = row.querySelector('input[name$="-DELETE"]');
  for (const control of row.querySelectorAll("input, select, textarea")) {
    if (control !== flag) control.disabled = true;
  }
}

function showSettlementFields(method) {
  const row = method.closest("[data-row]");
  const instrument = method.selectedOptions[0]?.dataset.instrument;
  const gold = instrument === "gold";
  const goldObligation = Boolean(row.closest("[data-gold-obligation]"));
  const linked = Boolean(row.closest('[data-formset="payments"]'));
  const states = {
    usd_rate: instrument === "usd",
    gold_rate: Boolean(instrument) && ((gold && !goldObligation) || (!gold && goldObligation)),
    unit: gold,
    purity: gold,
  };
  for (const [name, visible] of Object.entries(states)) {
    const field = row.querySelector(`[name="${method.name.replace(/method$/, name)}"]`);
    if (!field) continue;
    field.closest(".field").hidden = !visible;
    field.required = visible && (name !== "gold_rate" || linked);
  }
}

for (const method of document.querySelectorAll("[data-settlement-method]")) {
  if (!method.closest("[hidden]")) showSettlementFields(method);
}

const pendingPreviews = new WeakMap();
function updateWeight(row) {
  const invoicePreview = row?.querySelector("[data-invoice-line-preview]");
  if (invoicePreview) {
    updateInvoicePreview(row, invoicePreview);
    return;
  }
  const output = row?.querySelector("[data-weight-preview]");
  if (!output) return;
  const amount = row.querySelector('[name$="-weight"], [name="weight"]')?.value;
  const unit = row.querySelector('[name$="-unit"], [name="unit"]')?.value;
  const source = row.querySelector('[name$="-source"]')?.value;
  const target = row.querySelector('[name$="-target"]')?.value;
  const previous = pendingPreviews.get(row);
  if (previous) {
    window.clearTimeout(previous.timer);
    previous.controller.abort();
  }
  output.textContent = "";
  if (!amount || !unit) return;
  const controller = new AbortController();
  const timer = window.setTimeout(async () => {
    const query = new URLSearchParams({amount, unit});
    if (source && target) {
      query.set("source", source);
      query.set("target", target);
    }
    try {
      const response = await fetch(`${output.dataset.weightPreview}?${query}`, {signal: controller.signal});
      if (!response.ok) return;
      const data = await response.json();
      const base = `${data.grams} گرم · ${data.mithqals} مثقال`;
      output.textContent = data.after === undefined ? base :
        `${base} · وزن مقصد ${data.after} گرم · اختلاف ${data.difference} گرم`;
    } catch (error) {
      if (error.name !== "AbortError") output.textContent = "";
    }
  }, 200);
  pendingPreviews.set(row, {controller, timer});
}

function updateInvoicePreview(row, output) {
  const previous = pendingPreviews.get(row);
  if (previous) {
    window.clearTimeout(previous.timer);
    previous.controller.abort();
  }
  const amount = row.querySelector('[name$="-weight"]').value.trim();
  const unit = row.querySelector('[name$="-unit"]').value;
  const grams = output.querySelector("[data-line-grams]");
  const equivalent = output.querySelector("[data-line-equivalent]");
  const total = output.querySelector("[data-line-money]");
  const words = output.querySelector("[data-line-money-words]");
  const status = output.querySelector("[data-line-preview-status]");
  if (!amount || !unit) {
    grams.textContent = "—";
    equivalent.textContent = "";
    total.textContent = "—";
    words.textContent = "";
    status.textContent = "";
    return;
  }
  const controller = new AbortController();
  const timer = window.setTimeout(async () => {
    const data = new FormData();
    data.set("weight", amount);
    data.set("unit", unit);
    data.set("purity", row.querySelector("[data-invoice-purity]").value);
    data.set("gram_price", row.querySelector('[name$="-gram_price"]').value);
    const form = row.closest("form");
    data.set("csrfmiddlewaretoken", form.querySelector('[name="csrfmiddlewaretoken"]').value);
    if (form.querySelector("[data-gold-vat]")?.checked &&
        form.querySelector('[name="kind"]').value === "sale" && !form.querySelector('[name="gold_purity"]').value) {
      data.set("gold_vat", "1");
    }
    let count = 0;
    for (const select of row.querySelectorAll('select[name^="charges-"][name$="-type"]')) {
      const chargeRow = select.closest("[data-row]");
      const rate = chargeRow.querySelector('input[name$="-rate"]').value.trim();
      if (!select.value || !rate || chargeRow.hidden) continue;
      data.set(`charges-${count}-type`, select.value);
      data.set(`charges-${count}-rate`, rate);
      count++;
    }
    data.set("charges-TOTAL_FORMS", String(count));
    data.set("charges-INITIAL_FORMS", "0");
    try {
      const request = await fetch(output.dataset.invoiceLinePreview, {method: "POST", body: data, signal: controller.signal});
      const result = await request.json();
      if (controller.signal.aborted || row.hidden) return;
      grams.textContent = result.grams ? `${result.grams} گرم` : "—";
      equivalent.textContent = result.equivalent ? `تبدیل‌شده به عیار ${result.reference_purity} · ${result.equivalent} گرم` : "";
      if (result.gold_total) equivalent.textContent += ` · با درصد طلایی ${result.gold_total} گرم`;
      total.textContent = result.total ? `${result.total} ${result.currency}` : "—";
      words.textContent = result.total_words ?? "";
      status.textContent = result.error ?? (result.tax ? `ارزش افزوده ${result.tax} ${result.currency} · مأخذ ${result.taxable} ${result.currency}` : "");
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = "پیش‌نمایش ردیف در دسترس نیست.";
    }
  }, 200);
  pendingPreviews.set(row, {controller, timer});
}

function handleField(event) {
  if (event.target.matches("[data-settlement-method]")) showSettlementFields(event.target);
  if (event.target.matches('[data-gold-vat], [name="kind"], [name="gold_purity"]')) {
    for (const row of event.target.form?.querySelectorAll('[data-invoice-rate-url]:not([hidden])') ?? []) updateWeight(row);
  }
  const charge = event.target.closest('[data-formset^="charges-"]');
  if (charge && event.target.matches('[name$="-type"], [name$="-rate"]')) {
    updateWeight(charge.closest("[data-row]"));
  } else if (event.target.matches('[name$="-weight"], [name="weight"], [name$="-unit"], [name="unit"], [name$="-source"], [name$="-target"], [name$="-purity"], [name$="-gram_price"]')) {
    updateWeight(event.target.closest("[data-row]"));
  }
}
document.addEventListener("input", handleField);
document.addEventListener("change", handleField);
for (const output of document.querySelectorAll("[data-weight-preview], [data-invoice-line-preview]")) {
  if (!output.closest("[hidden]")) updateWeight(output.closest("[data-row]"));
}

const wordsScript = document.querySelector("#money-words-dictionary");
const words = wordsScript ? JSON.parse(wordsScript.textContent) : null;
const pendingRates = new WeakMap();

function normalizedAmount(value) {
  return value.trim().replace(/[۰-۹٠-٩]/g, (digit) => String(digit.charCodeAt(0) & 15))
    .replace(/[٬,]/g, "").replace("٫", ".").replace("−", "-");
}

function attachJalaliCalendar(input) {
  const months = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];
  const weekdays = ["ش", "ی", "د", "س", "چ", "پ", "ج"];
  const panel = document.createElement("section");
  panel.className = "jalali-calendar";
  panel.id = `${input.id}_calendar`;
  panel.hidden = true;
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", "انتخاب تاریخ شمسی");
  panel.innerHTML = `
    <div class="calendar-controls">
      <button type="button" data-calendar-step="-1" aria-label="ماه قبل">‹</button>
      <select aria-label="ماه شمسی"></select>
      <input type="number" step="1" inputmode="numeric" aria-label="سال شمسی">
      <button type="button" data-calendar-step="1" aria-label="ماه بعد">›</button>
    </div>
    <div class="calendar-week" aria-hidden="true"></div>
    <div class="calendar-days"></div>
    <p class="form-hint" role="status"></p>`;
  input.parentElement.classList.add("jalali-calendar-field");
  input.insertAdjacentElement("afterend", panel);
  input.setAttribute("aria-haspopup", "dialog");
  input.setAttribute("aria-controls", panel.id);
  input.setAttribute("aria-expanded", "false");
  const monthInput = panel.querySelector("select");
  const yearInput = panel.querySelector('input[type="number"]');
  const days = panel.querySelector(".calendar-days");
  const status = panel.querySelector("[role=status]");
  for (const [index, title] of months.entries()) monthInput.add(new Option(title, String(index + 1)));
  for (const title of weekdays) {
    const day = document.createElement("span");
    day.textContent = title;
    panel.querySelector(".calendar-week").append(day);
  }
  let pending;
  let active;

  function selectedDate() {
    return normalizedAmount(input.value).replaceAll("-", "/").split("/").map(Number);
  }

  function closeCalendar(restoreFocus = false) {
    pending?.abort();
    panel.hidden = true;
    input.setAttribute("aria-expanded", "false");
    if (restoreFocus) input.focus();
  }

  async function loadMonth(year, month) {
    pending?.abort();
    const request = new AbortController();
    pending = request;
    status.textContent = "در حال بارگیری تقویم";
    try {
      const url = new URL(input.dataset.jalaliCalendar, location.href);
      if (year && month) {
        url.searchParams.set("year", year);
        url.searchParams.set("month", month);
      }
      const response = await fetch(url, {signal: request.signal});
      if (!response.ok || response.redirected) throw new Error("Calendar unavailable");
      const result = await response.json();
      if (request.signal.aborted) return;
      active = result;
      monthInput.value = String(result.month);
      yearInput.value = String(result.year);
      yearInput.min = result.min_year;
      yearInput.max = result.max_year;
      panel.querySelector('[data-calendar-step="-1"]').disabled = result.year === result.min_year && result.month === 1;
      panel.querySelector('[data-calendar-step="1"]').disabled = result.year === result.max_year && result.month === 12;
      days.replaceChildren();
      for (let index = 0; index < result.offset; index++) days.append(document.createElement("span"));
      for (let date = 1; date <= result.days; date++) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.calendarDay = String(date);
        button.textContent = persian.format(date);
        button.setAttribute("aria-label", `${persian.format(date)} ${months[result.month - 1]} ${String(result.year)}`);
        const isSelected = selectedDate().join("/") === [result.year, result.month, date].join("/");
        button.setAttribute("aria-pressed", String(isSelected));
        if (result.today.join("/") === [result.year, result.month, date].join("/")) button.setAttribute("aria-current", "date");
        days.append(button);
      }
      status.textContent = "";
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = "تقویم باز نشد. تاریخ شمسی را می‌توان دستی وارد کرد.";
    }
  }

  function openCalendar() {
    if (!panel.hidden) return;
    panel.hidden = false;
    input.setAttribute("aria-expanded", "true");
    const [year, month] = selectedDate();
    if (year >= 1200 && year <= 1600 && month >= 1 && month <= 12) loadMonth(year, month);
    else loadMonth();
  }

  input.addEventListener("click", openCalendar);
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" && panel.hidden) {
      event.preventDefault();
      openCalendar();
    }
  });
  panel.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || !active) return;
    if (button.dataset.calendarDay) {
      input.value = [active.year, active.month, Number(button.dataset.calendarDay)]
        .map((value) => String(value).padStart(2, "0")).join("/");
      input.dispatchEvent(new Event("change", {bubbles: true}));
      closeCalendar(true);
      return;
    }
    const index = active.year * 12 + active.month - 1 + Number(button.dataset.calendarStep);
    loadMonth(Math.floor(index / 12), index % 12 + 1);
  });
  monthInput.addEventListener("change", () => { if (active) loadMonth(active.year, Number(monthInput.value)); });
  yearInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      yearInput.dispatchEvent(new Event("change"));
    }
  });
  yearInput.addEventListener("change", () => {
    if (active && yearInput.value && yearInput.checkValidity()) loadMonth(Number(yearInput.value), active.month);
    else if (active) yearInput.value = String(active.year);
  });
  document.addEventListener("pointerdown", (event) => {
    if (!panel.hidden && event.target !== input && !panel.contains(event.target)) closeCalendar();
  });
  input.parentElement.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) {
      event.preventDefault();
      closeCalendar(true);
    }
  });
}

for (const input of document.querySelectorAll("[data-jalali-calendar]")) attachJalaliCalendar(input);

function amountWords(value) {
  const [whole, fraction = ""] = value.replace(/^[+-]/, "").split(".");
  const parts = [];
  for (let end = whole.length, index = 0; end > 0; end -= 3, index++) {
    const group = Number(whole.slice(Math.max(0, end - 3), end));
    if (!group) continue;
    const remainder = group % 100;
    const small = remainder < 20 ? [remainder ? words.small[remainder] : ""] :
      [words.tens[Math.floor(remainder / 10)], remainder % 10 ? words.small[remainder % 10] : ""];
    const part = [words.hundreds[Math.floor(group / 100)], ...small].filter(Boolean).join(" و ");
    parts.unshift([part, words.scales[index]].filter(Boolean).join(" "));
  }
  const decimals = fraction.replace(/0+$/, "");
  const sign = value.startsWith("-") && (parts.length || decimals) ? "منفی " : "";
  const fractionWords = decimals ? ` ممیز ${Array.from(decimals, (digit) => words.small[Number(digit)]).join(" ")}` : "";
  return sign + (parts.join(" و ") || words.small[0]) + fractionWords;
}

function moneyUnit(input) {
  const base = input.form?.dataset.documentCurrency ?? document.body.dataset.baseCurrency ?? "";
  const row = input.closest("[data-row]") || input.form;
  switch (input.dataset.moneyInput) {
    case "settlement": {
      const method = row?.querySelector("[data-settlement-method]");
      const instrument = method?.selectedOptions[0]?.dataset.instrument;
      return instrument === "usd" ? "دلار" : instrument === "cash" ? base : "";
    }
    case "instrument": {
      const instrument = row?.querySelector("[data-money-instrument]")?.value;
      return instrument === "usd" ? "دلار" : instrument === "cash" ? base : "";
    }
    case "charge":
      return row?.querySelector('select[name$="-type"]')?.selectedOptions[0]?.hasAttribute("data-charge-money") ? base : "";
    default:
      return base;
  }
}

function renderMoneyInput(input) {
  if (!input || input.disabled || !words) return;
  let output = input.parentElement.querySelector("[data-money-words]");
  if (!output) {
    output = document.createElement("small");
    output.className = "money-words";
    output.dataset.moneyWords = "";
    output.id = `${input.id}_money_words`;
    input.insertAdjacentElement("afterend", output);
    const described = input.getAttribute("aria-describedby");
    input.setAttribute("aria-describedby", [described, output.id].filter(Boolean).join(" "));
  }
  const value = normalizedAmount(input.value);
  const currency = moneyUnit(input);
  if (!currency || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value) || value.length > 40) {
    output.textContent = "";
    return;
  }
  const cursor = normalizedAmount(input.value.slice(0, input.selectionStart)).length;
  const grouped = value.replace(/^([+-]?\d+)(?=\.|$)/, (whole) => whole.replace(/\B(?=(\d{3})+(?!\d))/g, ","));
  if (input.value !== grouped) {
    input.value = grouped;
    if (input === document.activeElement) {
      let index = 0;
      let digits = 0;
      while (index < grouped.length && digits < cursor) {
        if (grouped[index++] !== ",") digits++;
      }
      input.setSelectionRange(index, index);
    }
  }
  output.textContent = `${amountWords(value)} ${currency}`;
}

for (const input of document.querySelectorAll("[data-money-input]")) renderMoneyInput(input);
document.addEventListener("input", (event) => {
  const input = event.target;
  if (!input.matches("[data-money-input]")) return;
  if (input.name.endsWith("-gram_price")) {
    pendingRates.get(input)?.abort();
    delete input.dataset.autoRate;
    const status = input.closest("[data-row]")?.querySelector("[data-invoice-rate-status]");
    if (status) status.textContent = "";
  }
  renderMoneyInput(input);
});

document.addEventListener("change", (event) => {
  const select = event.target;
  if (select.matches('[data-settlement-method], [data-money-instrument], select[name^="charges-"][name$="-type"]')) {
    const row = select.closest("[data-row]") || select.form;
    for (const input of row.querySelectorAll("[data-money-input]")) renderMoneyInput(input);
  }
  if (select.matches("[data-invoice-purity]")) fillInvoiceRate(select);
});

async function fillInvoiceRate(select) {
  const row = select.closest("[data-invoice-rate-url]");
  const input = row.querySelector('[name$="-gram_price"]');
  const status = row.querySelector("[data-invoice-rate-status]");
  pendingRates.get(input)?.abort();
  if (input.dataset.autoRate === input.value || input.value === "0") {
    input.value = "";
    delete input.dataset.autoRate;
    renderMoneyInput(input);
    updateWeight(row);
  }
  if (!select.value) {
    status.textContent = "";
    return;
  }
  const controller = new AbortController();
  pendingRates.set(input, controller);
  status.textContent = "در حال دریافت نرخ طلاسنج";
  try {
    const url = new URL(`../${select.value}/`, new URL(row.dataset.invoiceRateUrl, location.href));
    const response = await fetch(url, {signal: controller.signal, cache: "no-store"});
    if (!response.ok || response.redirected) throw new Error("Gold rate unavailable");
    const quote = await response.json();
    if (controller.signal.aborted || row.hidden) return;
    if (quote.rate !== undefined) {
      input.value = quote.rate;
      renderMoneyInput(input);
      input.dataset.autoRate = input.value;
      updateWeight(row);
    }
    status.textContent = quote.status;
  } catch (error) {
    if (error.name !== "AbortError") status.textContent = "نرخ طلاسنج در دسترس نیست. نرخ هر گرم را وارد کنید.";
  }
}

const marketRates = document.querySelector("[data-market-prices]");
if (marketRates) {
  const strip = marketRates.querySelector("[data-market-strip]");
  const repeat = strip.cloneNode(true);
  repeat.setAttribute("aria-hidden", "true");
  repeat.querySelector('[role="status"]').removeAttribute("role");
  marketRates.querySelector("[data-market-track]").append(repeat);
  const quoteDisplays = [strip, repeat].map((row) => ({
    gram: row.querySelector("[data-gram-price]"),
    mithqal: row.querySelector("[data-mithqal-price]"),
    gramWords: row.querySelector("[data-gram-words]"),
    mithqalWords: row.querySelector("[data-mithqal-words]"),
    units: row.querySelectorAll("[data-market-unit]"),
    sourceTime: row.querySelector("[data-market-time]"),
    status: row.querySelector("[data-market-status]"),
  }));
  const pause = marketRates.querySelector("[data-market-pause]");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let pending = false;
  let timer;

  function applyMotionPreference() {
    marketRates.classList.toggle("is-moving", !reducedMotion.matches);
    repeat.hidden = reducedMotion.matches;
    pause.hidden = reducedMotion.matches;
  }

  reducedMotion.addEventListener("change", applyMotionPreference);
  applyMotionPreference();
  pause.addEventListener("click", () => {
    const paused = marketRates.classList.toggle("is-paused");
    const label = paused ? "ادامه حرکت نوار" : "توقف حرکت نوار";
    pause.setAttribute("aria-label", label);
    pause.setAttribute("aria-pressed", String(paused));
    pause.title = label;
  });
  marketRates.addEventListener("animationend", (event) => {
    if (event.animationName === "market-update") event.target.classList.remove("updated");
  });

  function showPrice(display, value) {
    if (display.textContent === value) return;
    display.textContent = value;
    if (!reducedMotion.matches) display.closest(".market-rate").classList.add("updated");
  }

  function showStatus(message, fresh = false) {
    for (const {status} of quoteDisplays) {
      if (status.textContent !== message) status.textContent = message;
      status.classList.toggle("fresh", fresh);
    }
  }

  async function updateMarketPrices() {
    window.clearTimeout(timer);
    if (pending || document.hidden) return;
    pending = true;
    try {
      const response = await fetch(marketRates.dataset.marketPrices, {cache: "no-store"});
      if (!response.ok || response.redirected) throw new Error("Market rates unavailable");
      const quote = await response.json();
      const timestamp = quote.source_updated_at ?? "";
      const fresh = Boolean(timestamp && timestamp !== quoteDisplays[0].sourceTime.dateTime && !quote.status);
      for (const {gram, mithqal, gramWords, mithqalWords, units, sourceTime} of quoteDisplays) {
        showPrice(gram, quote.gram_price ?? "—");
        showPrice(mithqal, quote.mithqal_price ?? "—");
        gramWords.textContent = quote.gram_words ?? "";
        mithqalWords.textContent = quote.mithqal_words ?? "";
        if (quote.currency) for (const unit of units) unit.textContent = quote.currency;
        if (sourceTime.dateTime !== timestamp) {
          sourceTime.textContent = quote.source_time ? `زمان نرخ · ${quote.source_time}` : "";
          sourceTime.dateTime = timestamp;
        }
      }
      showStatus(quote.status || (fresh ? "نرخ به‌روز شد" : ""), fresh);
    } catch {
      showStatus("دریافت نرخ تازه ممکن نشد.");
    } finally {
      pending = false;
      if (!document.hidden) timer = window.setTimeout(updateMarketPrices, 60000);
    }
  }

  document.addEventListener("visibilitychange", updateMarketPrices);
  updateMarketPrices();
}

