"use strict";

const labels = {
  en: {
    portfolio: "← Portfolio", title: "Semantic Job Discovery", intro: "Explore open roles by the work they require and the public evidence that supports a match. Scores estimate compatibility.",
    remote: "Workplace", employment: "Employment", policy: "AI policy", reload: "Reload", refresh: "Discover jobs", upload: "Open report", any: "Any",
    jobUrl: "Official job URL", evaluate: "Evaluate listing", ranked: "Ranked opportunities", hidden: "Hidden opportunities",
    review: "Needs review", capabilities: "Capability evidence", empty: "No opportunities in this view.", noReport: "No report is available. Open a generated report to see opportunities.",
    loading: "Checking sources and evaluating evidence…", failed: "Could not complete the request.", status: "Report generated", errors: "Source errors", failures: "Evaluation failures", new: "New high-fit opportunities",
    role: "Company and role", score: "Fit score", confidence: "Evidence confidence", eligibility: "Eligibility", office: "Workplace", details: "Details", apply: "Official application",
    dates: "Posted / verified", location: "Location", availability: "Availability", japan: "Remote from Japan", compensation: "Compensation", mandatory: "Mandatory qualifications",
    tasks: "Responsibility-to-evidence map", gaps: "Skill gaps", why: "Discovery rationale", strategy: "Application strategy", questions: "Questions for the employer",
    source: "Official listing source", evidence: "Evidence", unknown: "Unknown", match: "Capability match",
  },
  ja: {
    portfolio: "← ポートフォリオ", title: "職務内容から探す求人", intro: "実際の職務と公開実績を照合して求人を探します。スコアは適合度の目安です。",
    remote: "勤務形態", employment: "雇用形態", policy: "AI利用方針", reload: "再読み込み", refresh: "求人を更新", upload: "レポートを開く", any: "すべて",
    jobUrl: "公式求人URL", evaluate: "求人を評価", ranked: "おすすめ求人", hidden: "意外な適合求人",
    review: "要確認", capabilities: "能力の根拠", empty: "該当する求人はありません。", noReport: "レポートがありません。生成済みレポートを開いてください。",
    loading: "求人情報と根拠を確認中…", failed: "処理を完了できませんでした。", status: "レポート作成日時", errors: "取得エラー", failures: "評価エラー", new: "新しい高適合求人",
    role: "企業・職種", score: "適合度", confidence: "根拠の確度", eligibility: "応募資格", office: "勤務形態", details: "詳細", apply: "公式応募ページ",
    dates: "掲載日 / 確認日時", location: "勤務地", availability: "募集状況", japan: "日本からのリモート勤務", compensation: "報酬", mandatory: "必須要件",
    tasks: "職務と根拠の対応", gaps: "スキルの不足", why: "発見理由", strategy: "応募方法", questions: "企業に確認すること",
    source: "求人の出典", evidence: "根拠", unknown: "不明", match: "職務への適合度",
  },
};

const byId = (id) => document.getElementById(id);
const t = (key) => labels[byId("language").value][key];
let report;
let local = false;
let statusKey = "noReport";
let busy = false;

function node(tag, value) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  return element;
}

function shown(value) {
  return value && value !== "UNKNOWN" ? value : t("unknown");
}

function link(value, text) {
  try {
    const url = new URL(value);
    if (url.protocol === "https:" && !url.username && !url.password) {
      const anchor = node("a", text);
      anchor.href = url.href;
      anchor.rel = "noopener noreferrer";
      return anchor;
    }
  } catch { /* URL は外部入力として検証する。 */ }
  return node("span", t("unknown"));
}

function capabilityLinks(container, capability) {
  if (!capability) return;
  container.append(node("p", capability.description), node("p", capability.limitations));
  for (const file of capability.files || []) {
    const path = file.path.split("/").map(encodeURIComponent).join("/");
    container.append(link(capability.repository_url + "/blob/" + encodeURIComponent(capability.revision) + "/" + path, file.path), node("br"));
  }
}

function details(job, capabilities) {
  const root = node("div");
  root.className = "job-details";
  const overview = node("div");
  const mapping = node("div");
  const nextSteps = node("div");
  for (const [key, value] of [
    ["dates", shown(job.posting_date) + " / " + shown(job.last_verified)],
    ["availability", job.availability], ["location", job.location], ["match", job.scores.capability + "%"],
    ["japan", job.japan_remote_eligibility], ["compensation", job.compensation],
    ["policy", job.ai_compatibility], ["why", job.discovery_reason],
    ["strategy", job.assessment.strategy],
  ]) {
    const line = node("p");
    line.append(node("strong", t(key) + " "), document.createTextNode(shown(value)));
    overview.append(line);
  }
  overview.append(link(job.source_url, t("source")));
  for (const item of job.assessment.ai_policy || []) overview.append(node("blockquote", item.quote));
  for (const [name, rows] of [
    ["tasks", job.assessment.tasks], ["gaps", job.unmatched_responsibilities],
    ["mandatory", job.mandatory_requirements], ["questions", job.assessment.questions],
  ]) {
    if (!rows?.length) continue;
    const column = name === "tasks" ? mapping : nextSteps;
    column.append(node("h3", t(name)));
    const list = node("ul");
    for (const item of rows || []) {
      const li = node("li", typeof item === "string" ? item : item.text);
      if (typeof item !== "string") {
        li.append(node("small", shown(item.classification || item.status)), node("blockquote", item.quote));
        if (item.rationale) li.append(node("p", item.rationale));
        for (const id of item.evidence_ids || []) capabilityLinks(li, capabilities.get(id));
      }
      list.append(li);
    }
    column.append(list);
  }
  root.append(mapping, nextSteps, overview);
  return root;
}

const filters = {remote: "workplace_type", employment: "employment_type", policy: "ai_compatibility"};

function render() {
  document.documentElement.lang = byId("language").value;
  for (const element of document.querySelectorAll("[data-label]")) element.textContent = t(element.dataset.label);
  byId("refresh").textContent = t(local ? "refresh" : "reload");
  byId("manual").hidden = !local;
  const oldestVerification = Date.now() - 7 * 86400000;
  const jobs = (report?.jobs || []).filter((job) =>
    job.availability === "ACTIVE" && Date.parse(job.last_verified) >= oldestVerification);
  for (const [id, key] of Object.entries(filters)) {
    const select = byId(id);
    const selected = select.value;
    select.replaceChildren(new Option(t("any"), ""));
    for (const value of [...new Set(jobs.map((job) => job[key] || "UNKNOWN"))].sort()) {
      select.add(new Option(shown(value), value));
    }
    select.value = [...select.options].some((option) => option.value === selected) ? selected : "";
  }
  byId("status").textContent = statusKey ? t(statusKey) : [
    t("status") + " " + report.generated_at,
    t("errors") + " " + (report.source_errors || []).map((error) => error.board + " (" + error.reason + ")").join(", "),
    t("failures") + " " + report.evaluation_failures, t("new") + " " + (report.new_high_fit || []).length,
  ].join(" · ");
  const capabilities = new Map((report?.capabilities || []).map((cap) => [cap.id, cap]));
  const filtered = jobs.filter((job) => Object.entries(filters).every(([id, key]) =>
    !byId(id).value || (job[key] || "UNKNOWN") === byId(id).value));
  for (const [id, predicate] of [
    ["ranked", (job) => job.recommended && !job.assessment.unconventional.length],
    ["hidden", (job) => job.recommended && job.assessment.unconventional.length],
    ["review", (job) => !job.recommended],
  ]) {
    const section = byId(id);
    section.replaceChildren(node("h2", t(id)));
    const selected = filtered.filter(predicate);
    if (!selected.length) {
      section.append(node("p", t("empty")));
      continue;
    }
    const frame = node("div");
    frame.className = "table";
    const table = node("table");
    const header = table.createTHead().insertRow();
    for (const key of ["role", "score", "confidence", "eligibility", "office", "details", "apply"]) {
      const th = node("th", t(key));
      th.scope = "col";
      header.append(th);
    }
    const body = table.createTBody();
    for (const job of selected) {
      const row = body.insertRow();
      row.insertCell().append(node("strong", job.title), node("small", job.company));
      const meter = node("meter");
      meter.max = 100;
      meter.value = job.scores.compatibility;
      meter.setAttribute("aria-label", t("score"));
      row.insertCell().append(meter, node("span", job.scores.compatibility + "%"));
      row.insertCell().textContent = job.scores.evidence_confidence + "%";
      row.insertCell().append(node("span", shown(job.employment_eligibility)), node("small", shown(job.mandatory_compliance)));
      row.insertCell().append(node("span", shown(job.workplace_type)), node("small", shown(job.employment_type)));
      const button = node("button", t("details"));
      button.className = "detail-toggle";
      button.setAttribute("aria-expanded", "false");
      row.insertCell().append(button);
      row.insertCell().append(link(job.application_url, t("apply")));
      const panel = body.insertRow();
      panel.hidden = true;
      panel.className = "details-row";
      const cell = panel.insertCell();
      cell.colSpan = header.cells.length;
      cell.append(details(job, capabilities));
      button.addEventListener("click", () => {
        panel.hidden = !panel.hidden;
        button.setAttribute("aria-expanded", String(!panel.hidden));
      });
    }
    frame.append(table);
    section.append(frame);
  }
  byId("capabilities").replaceChildren(node("h2", t("capabilities")));
  for (const capability of capabilities.values()) {
    const panel = node("details");
    panel.append(node("summary", capability.description), node("p", capability.implementation),
      node("small", [capability.verification_status, capability.provenance, capability.last_updated].join(" · ")));
    capabilityLinks(panel, capability);
    byId("capabilities").append(panel);
  }
}

function useReport(value) {
  if (!Array.isArray(value.jobs) || !Array.isArray(value.capabilities)) throw Error("Invalid report");
  report = value;
  statusKey = "";
  try {
    render();
  } catch (error) {
    report = undefined;
    throw error;
  }
}

async function load(path, payload) {
  if (busy) return;
  busy = true;
  statusKey = "loading";
  render();
  try {
    const response = await fetch(path, payload === undefined ? {cache: "no-store"} : {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
    });
    if (!response.ok) {
      statusKey = response.status === 404 && !payload ? "noReport" : "failed";
    } else {
      useReport(await response.json());
    }
  } catch {
    statusKey = "failed";
  } finally {
    busy = false;
    render();
  }
}

byId("language").addEventListener("change", render);
for (const id of Object.keys(filters)) byId(id).addEventListener("change", render);
byId("refresh").addEventListener("click", () => local ? load("api/refresh", {}) : load("report.json"));
byId("manual").addEventListener("submit", (event) => {
  event.preventDefault();
  load("api/evaluate", {url: byId("url").value});
});
byId("import").addEventListener("change", async (event) => {
  try {
    const file = event.target.files[0];
    if (!file || file.size > 12_000_000) return;
    useReport(JSON.parse(await file.text()));
  } catch {
    statusKey = "failed";
    render();
  }
});
render();
fetch("api/status").then(async (response) => {
  if (response.ok && response.headers.get("Content-Type")?.includes("application/json")) local = (await response.json()).local === true;
}).catch(() => {}).finally(() => load("report.json"));
