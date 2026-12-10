// EHDS Bridge UI: plain JS, no build step.
const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const STATUS_LABEL = { rule: "rule", llm_proposed: "LLM proposed", needs_review: "needs review", failed: "failed" };
const chip = (s) => `<span class="chip ${s}">${STATUS_LABEL[s] || s}</span>`;
const SYS = { "http://loinc.org": "LOINC", "http://www.whocc.no/atc": "ATC", "http://hl7.org/fhir/sid/icd-10": "ICD-10",
  "http://snomed.info/sct": "SNOMED CT", "http://hl7.org/fhir/administrative-gender": "FHIR gender" };
const SYSKEY = { "http://loinc.org": "loinc", "http://www.whocc.no/atc": "atc", "http://hl7.org/fhir/sid/icd-10": "icd10", "http://snomed.info/sct": "snomed" };

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || res.statusText);
  return body;
}
const post = (path, data = {}) => api(path, { method: "POST", body: JSON.stringify(data) });

function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show" + (err ? " err" : "");
  clearTimeout(t._h);
  t._h = setTimeout(() => (t.className = "toast"), 4200);
}

async function busy(btn, fn) {
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Working…";
  try { await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = label; }
}

// ---------------------------------------------------------------- status + tabs
async function loadStatus() {
  const s = await api("/api/status");
  const review = await api("/api/review");
  $("#reviewCount").textContent = review.length || "";
  $("#status").innerHTML = [
    `LLM: ${s.llm_mode === "mock" ? "mock (no model)" : esc(s.model) + " via Ollama (local)"}`,
    `Validator: ${s.hl7_validator ? "HL7 CLI + structural + own checks" : "structural + own IPS checks"}`,
    `Auto-accept: ${s.auto_accept ? "≥ " + s.threshold : "off"}`,
  ].map((x) => `<span class="pill">${x}</span>`).join("");
}

let current = "source";
function show(tab) {
  current = tab;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $("#main").innerHTML = `<div class="empty">Loading…</div>`;
  VIEWS[tab]().catch((e) => ($("#main").innerHTML = `<div class="empty">${esc(e.message)}</div>`));
  loadStatus();
}
document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));

// ---------------------------------------------------------------- 1 source
async function viewSource() {
  const d = await api("/api/schema");
  const runs = await api("/api/runs");
  let html = `<div class="row spread"><div><h2>Legacy source</h2>
    <p class="lead">Synthetic legacy HIS database: Serbian column names, local lab codes, free-text dosing and history.</p></div>
    <div class="row"><button class="btn danger" id="resetBtn">Reset demo</button>
    <button class="btn primary" id="analyzeBtn">${runs.length ? "Analyze again" : "Analyze"}</button></div></div>
    <div class="panel"><h3 style="margin-top:0">Vendor schema notes</h3><pre style="border:0;background:none;padding:0;white-space:pre-wrap">${esc(d.notes)}</pre></div>`;
  for (const [table, info] of Object.entries(d.schema)) {
    const cols = info.columns.map((c) => c.name);
    html += `<div class="panel"><div class="row spread"><h3 style="margin:0" class="mono">${table}</h3><span class="muted small">${info.row_count} rows</span></div>
      <table><tr>${cols.map((c) => `<th class="mono">${c}</th>`).join("")}</tr>
      ${d.samples[table].map((r) => `<tr>${cols.map((c) => `<td>${esc(r[c] === "" ? "∅ (empty)" : r[c])}</td>`).join("")}</tr>`).join("")}</table></div>`;
  }
  $("#main").innerHTML = html;
  $("#analyzeBtn").onclick = (e) => busy(e.target, async () => {
    const r = await post("/api/run", { allow_llm: true });
    toast(`Run #${r.run_id}: ${r.metrics.llm_calls} LLM calls, ${r.metrics.needs_review + r.metrics.llm_proposed} items waiting for review`);
    show("board");
  });
  $("#resetBtn").onclick = (e) => busy(e.target, async () => {
    if (!confirm("Clear all rules, runs and the audit log? The legacy database stays.")) return;
    await post("/api/reset");
    toast("Demo reset: rule store is empty");
    show("source");
  });
}

// ---------------------------------------------------------------- 2 board
async function viewBoard() {
  const items = await api("/api/board");
  if (!items.length) { $("#main").innerHTML = `<div class="empty">No run yet. Go to Source and click Analyze.</div>`; return; }
  const count = (s) => items.filter((i) => i.status === s).length;
  let html = `<div class="row spread"><div><h2>Mapping board</h2>
    <p class="lead">Every source field/value of the latest run. Status reflects the current rule store.</p></div>
    <button class="btn primary" id="toReview">Open review queue</button></div>
    <div class="grid" style="margin-bottom:14px">
      ${["rule", "llm_proposed", "needs_review", "failed"].map((s) => `<div class="stat"><div class="n">${count(s)}</div><div class="l">${chip(s)}</div></div>`).join("")}
      <div class="stat"><div class="n">${items.filter((i) => i.llm_called).length}</div><div class="l">items sent to the LLM in that run</div></div>
    </div>`;
  const groups = {};
  items.forEach((i) => (groups[`${i.table}.${i.column}`] ||= []).push(i));
  for (const [g, list] of Object.entries(groups)) {
    html += `<div class="panel"><h3 style="margin-top:0" class="mono">${g}</h3><table>
      <tr><th style="width:24%">Source value</th><th style="width:110px">Status</th><th>Target</th><th style="width:70px">Conf.</th><th>How</th></tr>
      ${list.map((i) => `<tr><td class="mono">${esc(i.value)}</td><td>${chip(i.status)}</td>
        <td>${i.target_code ? `<b>${esc(SYS[i.target_system] || "")} ${esc(i.target_code)}</b> <span class="muted">${esc(i.target_display || "")}</span>` : esc(i.summary || i.note || "–")}</td>
        <td>${i.confidence != null ? Number(i.confidence).toFixed(2) : ""}</td>
        <td class="small">${esc(i.method_now || i.method)}${i.llm_called ? ` <span class="pill">LLM</span>` : ""}${i.guard ? `<div class="muted">${esc(i.guard)}</div>` : ""}</td></tr>`).join("")}
      </table></div>`;
  }
  $("#main").innerHTML = html;
  $("#toReview").onclick = () => show("review");
}

// ---------------------------------------------------------------- 3 review
function reviewCard(r) {
  const ev = r.evidence || {};
  const cands = ev.candidates || [];
  const isDosage = r.target_resource === "Dosage";
  const isRegex = r.match_type === "regex";
  const raw = ev.quote || ev.source_raw || r.source_value;
  const proposal = r.target_code
    ? `<b>${esc(SYS[r.target_system] || r.target_system)} ${esc(r.target_code)}</b> – ${esc(r.target_display)}`
    : `<span class="muted">no proposal</span>`;
  const candHtml = cands.length
    ? cands.map((c) => `<label><input type="radio" name="c${r.id}" value="${esc(c.code)}" ${c.code === r.target_code ? "checked" : ""}>
        <span class="mono">${esc(c.code)}</span> ${esc(c.display)} <span class="muted small">score ${c.score}</span></label>`).join("")
    : `<span class="muted small">no candidates</span>`;
  const editHtml = isDosage
    ? `<div class="row small">Dose <input type="number" step="0.5" min="0" id="dose${r.id}" value="1" style="width:70px">
        <select id="unit${r.id}"><option value="tbl">tablet</option><option value="kaps">capsule</option><option value="">unit</option></select>
        Times per day <input type="number" min="1" id="freq${r.id}" value="1" style="width:60px">
        <label><input type="checkbox" id="prn${r.id}"> as needed</label>
        <label><input type="checkbox" id="textonly${r.id}"> keep text only</label></div>`
    : `<div class="small muted" style="margin-bottom:4px">Choose a candidate from the terminology tool, or search:</div>
       <div class="cands" id="cands${r.id}">${candHtml}</div>
       <div class="row small" style="margin-top:6px"><input type="text" id="q${r.id}" placeholder="search ${esc(SYS[r.target_system] || "")}…">
       <button class="btn" data-search="${r.id}">Search</button></div>
       ${isRegex ? `<div class="small" style="margin-top:8px">Learned pattern (regex) <input type="text" id="re${r.id}" value="${esc(r.source_value)}" style="width:60%" class="mono"></div>` : ""}`;
  return `<div class="card ${r.review === "auto" ? "auto" : ""}" id="card${r.id}">
    <div class="row spread"><div class="mono small muted">${esc(r.source_system)} · ${esc(r.source_table)}.${esc(r.source_column)} · rule #${r.id}</div>
      ${chip(r.review === "auto" ? "llm_proposed" : "needs_review")}</div>
    <div class="kv">
      <div>Raw source value</div><div class="mono"><b>${esc(raw)}</b></div>
      ${ev.quote ? `<div>Source quote</div><div class="quote">“${esc(ev.quote)}” <span class="muted small">(anamneza #${esc(ev.anamneza_id)}, patient #${esc(ev.patient_id)})</span></div>` : ""}
      <div>Proposed mapping</div><div>${isDosage ? '<span class="muted">structured dosage needed</span>' : proposal}</div>
      <div>Confidence</div><div>${r.confidence != null ? Number(r.confidence).toFixed(2) : "–"} <span class="muted small">(${esc(r.created_by)})</span></div>
      <div>Reasoning</div><div>${esc(ev.reasoning || "–")}</div>
      ${ev.guard ? `<div>Guard</div><div style="color:var(--red)">${esc(ev.guard)}</div>` : ""}
      ${!isDosage && cands.length ? `<div>Candidates</div><div class="small">${cands.slice(0, 4).map((c) => `${esc(c.code)} ${esc(c.display)}`).join(" · ")}</div>` : ""}
    </div>
    <div class="row">
      <button class="btn good" data-confirm="${r.id}" ${(!r.target_code && !isDosage) || isDosage ? "disabled" : ""}>Confirm</button>
      <button class="btn" data-edit="${r.id}">Edit</button>
      <button class="btn danger" data-reject="${r.id}">Reject</button>
    </div>
    <div class="edit ${(!r.target_code || isDosage) ? "open" : ""}" id="edit${r.id}">${editHtml}
      <div class="row" style="margin-top:8px"><button class="btn primary" data-save="${r.id}">Save as rule</button></div></div>
  </div>`;
}

async function viewReview() {
  const queue = await api("/api/review");
  const auto = queue.filter((r) => r.review === "auto");
  const need = queue.filter((r) => r.review !== "auto");
  let html = `<div class="row spread"><div><h2>Review queue</h2>
    <p class="lead">Human-in-the-loop. Every confirmation becomes a deterministic rule; the LLM is not asked about this value again.</p></div>
    ${auto.length ? `<button class="btn primary" id="bulk">Confirm ${auto.length} high-confidence proposals (≥ 0.9)</button>` : ""}</div>`;
  if (!queue.length) html += `<div class="empty">Queue is empty. Everything is covered by confirmed rules.<br><br><button class="btn primary" id="runAgain">Run again</button></div>`;
  if (need.length) html += `<h3>Needs review (${need.length})</h3>` + need.map(reviewCard).join("");
  if (auto.length) html += `<h3>LLM proposed, high confidence (${auto.length})</h3>` + auto.map(reviewCard).join("");
  $("#main").innerHTML = html;
  const byId = Object.fromEntries(queue.map((r) => [r.id, r]));

  if ($("#bulk")) $("#bulk").onclick = (e) => busy(e.target, async () => { const r = await post("/api/rules/confirm-proposals"); toast(r.toast); show("review"); });
  if ($("#runAgain")) $("#runAgain").onclick = () => show("compare");
  const done = async (r) => { toast(r.toast); $(`#card${r.rule.id}`).remove(); loadStatus(); };

  document.querySelectorAll("[data-confirm]").forEach((b) => (b.onclick = () => busy(b, async () => done(await post(`/api/rules/${b.dataset.confirm}/confirm`)))));
  document.querySelectorAll("[data-reject]").forEach((b) => (b.onclick = () => busy(b, async () => done(await post(`/api/rules/${b.dataset.reject}/reject`, { reason: "rejected in review UI" })))));
  document.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => $(`#edit${b.dataset.edit}`).classList.toggle("open")));
  document.querySelectorAll("[data-search]").forEach((b) => (b.onclick = () => busy(b, async () => {
    const r = byId[b.dataset.search];
    const res = await api(`/api/terminology/search?system=${SYSKEY[r.target_system]}&text=${encodeURIComponent($(`#q${r.id}`).value)}`);
    $(`#cands${r.id}`).innerHTML = res.map((c) => `<label><input type="radio" name="c${r.id}" value="${esc(c.code)}"> <span class="mono">${esc(c.code)}</span> ${esc(c.display)} <span class="muted small">score ${c.score}</span></label>`).join("") || `<span class="muted small">no matches</span>`;
  })));
  document.querySelectorAll("[data-save]").forEach((b) => (b.onclick = () => busy(b, async () => {
    const r = byId[b.dataset.save];
    const body = {};
    if (r.target_resource === "Dosage") {
      body.payload = $(`#textonly${r.id}`).checked ? { text_only: true }
        : { dose: Number($(`#dose${r.id}`).value) || null, unit: $(`#unit${r.id}`).value, frequency: Number($(`#freq${r.id}`).value) || null,
            period_unit: "d", as_needed: $(`#prn${r.id}`).checked };
    } else {
      const sel = document.querySelector(`input[name=c${r.id}]:checked`);
      if (!sel) throw new Error("Choose a candidate code first, or Reject to leave the value unmapped");
      body.target_code = sel.value;
      if ($(`#re${r.id}`)) body.source_value = $(`#re${r.id}`).value;
    }
    done(await post(`/api/rules/${r.id}/confirm`, body));
  })));
}

// ---------------------------------------------------------------- 4 output
async function viewOutput() {
  const out = await api("/api/output");
  if (!out.run_id) { $("#main").innerHTML = `<div class="empty">No Bundles yet. Run Analyze first.</div>`; return; }
  let html = `<div class="row spread"><div><h2>IPS Patient Summary Bundles</h2>
    <p class="lead">Run #${out.run_id}. FHIR R4 document Bundles (IPS profiles; production target: HL7 Europe Patient Summary / EEHRxF). Only confirmed rules are used.</p></div>
    <button class="btn primary" id="gen">Generate Bundles (rules only, no LLM)</button></div>`;
  for (const [pid, b] of Object.entries(out.bundles)) {
    const v = out.validation[pid];
    const pat = b.entry.find((e) => e.resource.resourceType === "Patient").resource;
    html += `<div class="panel"><div class="row spread"><div><b>${esc(pat.name[0].given[0])} ${esc(pat.name[0].family)}</b>
      <span class="muted small">patient #${pid} · ${b.entry.length} entries</span></div>
      <span class="badge ${v.valid ? "ok" : "bad"}">${v.valid ? "valid" : "invalid"} · ${v.errors.length} errors · ${v.warnings.length} warnings</span></div>
      <div class="small muted">Validators: ${esc(v.validators.join(" · "))}</div>
      ${v.errors.length || v.warnings.length ? `<ul class="issues small">${v.errors.map((i) => `<li class="error">${esc(i.message)}</li>`).join("")}${v.warnings.map((i) => `<li class="warning">${esc(i.message)}</li>`).join("")}</ul>` : ""}
      ${b.entry.map((e) => { const r = e.resource; const code = (r.code || r.medicationCodeableConcept || r.type || {}).coding?.[0];
        return `<details><summary><b>${r.resourceType}</b> ${code ? `<span class="mono small">${esc(code.code)}</span> ${esc(code.display)}` : ""}</summary><pre>${esc(JSON.stringify(r, null, 2))}</pre></details>`; }).join("")}
      <details><summary class="muted">Whole Bundle JSON</summary><pre>${esc(JSON.stringify(b, null, 2))}</pre></details>
    </div>`;
  }
  $("#main").innerHTML = html;
  $("#gen").onclick = (e) => busy(e.target, async () => {
    const r = await post("/api/run", { allow_llm: false });
    toast(`Run #${r.run_id}: ${r.metrics.bundles_valid}/${r.metrics.bundles_total} Bundles valid, ${r.metrics.llm_calls} LLM calls`);
    show("output");
  });
}

// ---------------------------------------------------------------- 5 compare
async function viewCompare() {
  const runs = await api("/api/runs");
  let html = `<div class="row spread"><div><h2>Run comparison</h2>
    <p class="lead">Same legacy data, re-generated. Confirmed rules replace LLM calls.</p></div>
    <button class="btn primary" id="again">Run again</button></div>`;
  if (runs.length < 1) { $("#main").innerHTML = html + `<div class="empty">No runs yet.</div>`; $("#again").onclick = again; return; }
  const opts = (sel) => runs.map((r) => `<option value="${r.id}" ${r.id === sel ? "selected" : ""}>Run #${r.id} · ${r.finished_at.slice(11, 19)}</option>`).join("");
  html += `<div class="row" style="margin-bottom:12px">Compare <select id="ra">${opts(runs[0].id)}</select> with <select id="rb">${opts(runs[runs.length - 1].id)}</select></div><div id="cmp"></div>`;
  $("#main").innerHTML = html;
  const render = () => {
    const a = runs.find((r) => r.id == $("#ra").value).metrics, b = runs.find((r) => r.id == $("#rb").value).metrics;
    const rowsDef = [
      ["LLM calls", "llm_calls", true], ["Auto-mapped by rules (%)", "auto_mapped_pct", false],
      ["Items needing review", (m) => m.needs_review + m.llm_proposed, true], ["Validation errors", "validation_errors", true],
      ["Validation warnings", "validation_warnings", true], ["Valid Bundles", (m) => `${m.bundles_valid}/${m.bundles_total}`, null],
      ["Source items", "items_total", null],
    ];
    const val = (m, k) => (typeof k === "function" ? k(m) : m[k]);
    $("#cmp").innerHTML = `<div class="panel" style="text-align:center"><div class="muted">LLM calls</div>
      <div class="money">${a.llm_calls} → ${b.llm_calls}</div><div class="muted small">Production runs on rules only: the model never sees patient data.</div></div>
      <div class="panel"><table class="compare"><tr><th></th><th>Run #${$("#ra").value}</th><th>Run #${$("#rb").value}</th><th></th></tr>
      ${rowsDef.map(([l, k, lowerBetter]) => { const x = val(a, k), y = val(b, k); const better = lowerBetter == null ? "" : (lowerBetter ? y < x : y > x) ? "better" : "";
        return `<tr><td>${l}</td><td class="n">${x}</td><td class="n">${y}</td><td class="delta">${better ? "▲ " + better : ""}</td></tr>`; }).join("")}
      </table></div>`;
  };
  $("#ra").onchange = $("#rb").onchange = render;
  render();
  $("#again").onclick = again;
  async function again(e) {
    await busy(e.target, async () => { const r = await post("/api/run", { allow_llm: true }); toast(`Run #${r.run_id}: ${r.metrics.llm_calls} LLM calls`); show("compare"); });
  }
}

// ---------------------------------------------------------------- 6 report
async function viewReport() {
  $("#main").innerHTML = `<div class="row spread"><div><h2>Conformity report</h2>
    <p class="lead">Validator results, rules with provenance, counts and audit log: evidence for the CE technical file.</p></div>
    <div class="row"><a class="btn" href="/api/export/conceptmaps" target="_blank">ConceptMaps (FHIR)</a>
    <a class="btn" href="/api/export/rules" target="_blank">Rules JSON</a>
    <a class="btn" href="/api/export/structuremap" target="_blank">StructureMap (FML)</a>
    <a class="btn primary" href="/report" target="_blank">Open report</a></div></div>
    <iframe src="/report" title="Conformity report"></iframe>`;
}

const VIEWS = { source: viewSource, board: viewBoard, review: viewReview, output: viewOutput, compare: viewCompare, report: viewReport };
show("source");
