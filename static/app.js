"use strict";

const $ = (selector) => document.querySelector(selector);

let state = null;
let pendingAiRawText = null;
let initialized = false;
const filters = { month: "", type: "", category: "" };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatCents(cents) {
  const sign = cents < 0 ? "-" : "";
  const value = Math.abs(cents);
  return `${sign}${Math.floor(value / 100)}.${String(value % 100).padStart(2, "0")}`;
}

function showMessage(text, isError = false) {
  const box = $("#message");
  box.textContent = text;
  box.className = isError ? "message error" : "message";
  box.hidden = false;
  clearTimeout(showMessage.timer);
  showMessage.timer = setTimeout(() => {
    box.hidden = true;
  }, 4000);
}

function handleError(error) {
  const message = error && error.message ? error.message : String(error);
  showMessage(message, true);
  console.error(error);
}

async function api(path, options = {}) {
  const opts = { ...options };
  if (opts.body && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
    opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  }
  const response = await fetch(path, opts);
  let data = null;
  try {
    data = await response.json();
  } catch (error) {
    data = null;
  }
  if (!response.ok) {
    throw new Error((data && data.error) || `请求失败（${response.status}）`);
  }
  return data;
}

function categoryList(type) {
  return (state.categories && state.categories[type]) || [];
}

function fillCategorySelect(select, type, selected) {
  const categories = categoryList(type);
  select.replaceChildren();
  for (const category of categories) {
    select.append(new Option(category, category));
  }
  if (selected && categories.includes(selected)) {
    select.value = selected;
  }
}

function renderFormOptions() {
  const typeSelect = $("#entry-type");
  const categorySelect = $("#category");
  fillCategorySelect(categorySelect, typeSelect.value, categorySelect.value);
  if (!$("#date").value) {
    $("#date").value = state.today;
  }
}

function renderFilterCategoryOptions() {
  const select = $("#filter-category");
  const current = filters.category;
  const categories = [
    ...new Set([
      ...categoryList("expense"),
      ...categoryList("income"),
    ]),
  ];
  select.replaceChildren(new Option("全部类别", ""));
  for (const category of categories) {
    select.append(new Option(category, category));
  }
  if (categories.includes(current)) {
    select.value = current;
  } else {
    filters.category = "";
    select.value = "";
  }
}

function renderAiAvailability() {
  const input = $("#ai-text");
  const button = $("#ai-submit");
  const hint = $("#ai-hint");
  const enabled = Boolean(state.ai_enabled);
  input.maxLength = state.max_sentence_length || 200;
  input.disabled = !enabled;
  button.disabled = !enabled;
  if (enabled) {
    hint.textContent = `最多 ${state.max_sentence_length || 200} 个字符。模型只负责抽取，结果必须经你确认才会入账。`;
  } else {
    hint.textContent = "未配置模型：设置 LLM_BASE_URL 和 LLM_MODEL 后重启即可使用；手工表单不受影响。";
  }
}

function showAiDraft(draft) {
  pendingAiRawText = draft.raw_text;
  $("#confirm-raw").textContent = draft.raw_text;
  $("#confirm-type").value = draft.type;
  $("#confirm-amount").value = draft.amount_display;
  $("#confirm-date").value = draft.date;
  $("#confirm-note").value = draft.note || "";
  fillCategorySelect($("#confirm-category"), draft.type, draft.category);
  $("#confirm-form").hidden = false;
  $("#confirm-form").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function closeConfirm(clearText = false) {
  pendingAiRawText = null;
  $("#confirm-form").hidden = true;
  if (clearText) {
    $("#ai-text").value = "";
  }
}

function renderEntries(entries) {
  const box = $("#entries");
  box.replaceChildren();
  if (!entries.length) {
    box.append(el("p", "empty", "当前筛选下还没有账目。"));
    return;
  }
  for (const entry of entries) {
    const row = el("article", `entry ${entry.type}`);
    const body = el("div", "entry-body");

    const head = el("div", "entry-head");
    const sign = entry.type === "income" ? "+" : "-";
    head.append(
      el(
        "span",
        `entry-amount ${entry.type}`,
        `${sign}${entry.amount_display}`
      )
    );
    head.append(el("span", "type-badge", entry.type_label));
    head.append(el("span", "entry-cat", entry.category));
    head.append(el("span", "entry-date", entry.date));

    const detail = el("div", "entry-detail");
    if (entry.note) {
      detail.append(el("span", "entry-note", `备注：${entry.note}`));
    }
    detail.append(
      el(
        "span",
        entry.source === "ai" ? "entry-source ai" : "entry-source",
        entry.source === "ai" ? "AI 记账" : "手工"
      )
    );

    body.append(head, detail);
    if (entry.raw_text) {
      body.append(el("p", "entry-raw", `原句：${entry.raw_text}`));
    }
    row.append(body);

    const remove = el("button", "ghost danger", "删除");
    remove.type = "button";
    remove.addEventListener("click", async () => {
      if (!confirm("删除这一笔？删除后不可恢复。")) return;
      try {
        await api(`/api/entries/${encodeURIComponent(entry.id)}`, {
          method: "DELETE",
        });
        await refresh();
        showMessage("已删除账目");
      } catch (error) {
        handleError(error);
      }
    });
    row.append(remove);
    box.append(row);
  }
}

function renderSummary(summary) {
  $("#summary-period").textContent = summary.month || "全部时间";
  $("#summary-income").textContent = formatCents(summary.income_cents);
  $("#summary-expense").textContent = formatCents(summary.expense_cents);
  const balance = $("#summary-balance");
  balance.textContent = formatCents(summary.balance_cents);
  balance.className = summary.balance_cents < 0 ? "negative" : "";

  const budgetInput = $("#budget-input");
  const budgetSave = $("#budget-save");
  const budgetClear = $("#budget-clear");
  const budgetStatus = $("#budget-status");
  const budgetBar = $("#budget-bar");
  const hasMonth = Boolean(summary.month);
  const budgetCents = summary.budget_cents;
  const expenseCents = summary.expense_cents;

  budgetInput.disabled = !hasMonth;
  budgetSave.disabled = !hasMonth;
  budgetClear.disabled = !hasMonth || budgetCents == null;
  budgetBar.style.width = "0%";
  budgetBar.className = "";

  if (!hasMonth) {
    budgetInput.value = "";
    budgetStatus.textContent = "选择月份后可以设置该月的预算。";
  } else if (budgetCents == null) {
    budgetInput.value = "";
    budgetStatus.textContent = "这个月还没有设置预算。";
  } else {
    budgetInput.value = formatCents(budgetCents);
    const percent = Math.min(100, Math.round((expenseCents / budgetCents) * 100));
    budgetBar.style.width = `${percent}%`;
    if (summary.budget_over) {
      budgetBar.className = "over";
      budgetStatus.textContent =
        `已花 ${formatCents(expenseCents)} / 预算 ${formatCents(budgetCents)}，` +
        `超支 ${formatCents(Math.abs(summary.budget_remaining_cents))}`;
    } else {
      budgetStatus.textContent =
        `已花 ${formatCents(expenseCents)} / 预算 ${formatCents(budgetCents)}，` +
        `剩余 ${formatCents(summary.budget_remaining_cents)}`;
    }
  }

  const categoryBox = $("#summary-categories");
  categoryBox.replaceChildren();
  for (const category of categoryList("expense")) {
    const cents = summary.expense_by_category[category] || 0;
    const item = el("li");
    item.append(el("span", "", category));
    item.append(el("span", "", `${formatCents(cents)} 元`));
    categoryBox.append(item);
  }
}

async function loadCore() {
  state = await api("/api/state");
  if (!initialized) {
    if (!filters.month) {
      filters.month = state.today.slice(0, 7);
    }
    $("#filter-month").value = filters.month;
    initialized = true;
  }
  $("#today-label").textContent = state.today;
  renderFormOptions();
  renderFilterCategoryOptions();
  renderAiAvailability();
}

async function applyFilters() {
  const entryQuery = new URLSearchParams();
  if (filters.month) entryQuery.set("month", filters.month);
  if (filters.type) entryQuery.set("type", filters.type);
  if (filters.category) entryQuery.set("category", filters.category);
  const summaryQuery = new URLSearchParams();
  if (filters.month) summaryQuery.set("month", filters.month);
  const entrySuffix = entryQuery.toString() ? `?${entryQuery}` : "";
  const summarySuffix = summaryQuery.toString() ? `?${summaryQuery}` : "";
  const [entriesData, summary] = await Promise.all([
    api(`/api/entries${entrySuffix}`),
    api(`/api/summary${summarySuffix}`),
  ]);
  renderEntries(entriesData.entries);
  renderSummary(summary);
}

async function refresh() {
  await loadCore();
  await applyFilters();
}

function setupFilters() {
  $("#filter-month").addEventListener("change", (event) => {
    filters.month = event.target.value;
    applyFilters().catch(handleError);
  });
  $("#clear-month").addEventListener("click", () => {
    filters.month = "";
    $("#filter-month").value = "";
    applyFilters().catch(handleError);
  });
  $("#filter-type").addEventListener("change", (event) => {
    filters.type = event.target.value;
    applyFilters().catch(handleError);
  });
  $("#filter-category").addEventListener("change", (event) => {
    filters.category = event.target.value;
    applyFilters().catch(handleError);
  });
  $("#clear-filters").addEventListener("click", () => {
    filters.type = "";
    filters.category = "";
    $("#filter-type").value = "";
    $("#filter-category").value = "";
    applyFilters().catch(handleError);
  });
}

function setupBudget() {
  $("#budget-save").addEventListener("click", async () => {
    if (!filters.month) {
      showMessage("请先选择月份，再设置预算。", true);
      return;
    }
    const amount = $("#budget-input").value.trim();
    if (!amount) {
      showMessage("请先填写预算金额。", true);
      return;
    }
    try {
      await api("/api/budget", {
        method: "PUT",
        body: { month: filters.month, amount },
      });
      await applyFilters();
      showMessage("已保存月度预算");
    } catch (error) {
      handleError(error);
    }
  });

  $("#budget-clear").addEventListener("click", async () => {
    if (!filters.month) return;
    try {
      await api(`/api/budget/${encodeURIComponent(filters.month)}`, {
        method: "DELETE",
      });
      await applyFilters();
      showMessage("已清除月度预算");
    } catch (error) {
      handleError(error);
    }
  });
}

function setupForms() {
  $("#entry-type").addEventListener("change", (event) => {
    fillCategorySelect($("#category"), event.target.value, null);
  });
  $("#confirm-type").addEventListener("change", (event) => {
    fillCategorySelect($("#confirm-category"), event.target.value, null);
  });

  $("#entry-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      type: $("#entry-type").value,
      amount: $("#amount").value,
      category: $("#category").value,
      date: $("#date").value,
      note: $("#note").value,
    };
    try {
      await api("/api/entries", { method: "POST", body: payload });
      event.target.reset();
      $("#date").value = state.today;
      await refresh();
      showMessage("已记一笔");
    } catch (error) {
      handleError(error);
    }
  });

  $("#ai-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#ai-text");
    const button = $("#ai-submit");
    const text = input.value.trim();
    if (!text) return;
    const originalLabel = button.textContent;
    input.disabled = true;
    button.disabled = true;
    button.textContent = "解析中…";
    try {
      const data = await api("/api/ai/parse", { method: "POST", body: { text } });
      showAiDraft(data.draft);
      showMessage("模型给出草稿，请核对后确认入账");
    } catch (error) {
      handleError(error);
    } finally {
      button.textContent = originalLabel;
      renderAiAvailability();
    }
  });

  $("#confirm-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      type: $("#confirm-type").value,
      amount: $("#confirm-amount").value,
      category: $("#confirm-category").value,
      date: $("#confirm-date").value,
      note: $("#confirm-note").value,
      source: "ai",
      raw_text: pendingAiRawText,
    };
    try {
      await api("/api/entries", { method: "POST", body: payload });
      closeConfirm(true);
      await refresh();
      showMessage("已按 AI 草稿入账");
    } catch (error) {
      handleError(error);
    }
  });

  $("#confirm-cancel").addEventListener("click", () => closeConfirm(false));
}

async function init() {
  setupFilters();
  setupBudget();
  setupForms();
  await refresh();
}

init().catch(handleError);
