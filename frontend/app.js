"use strict";

// ---------------------------------------------------------------------------
// Small helpers
// ---------------------------------------------------------------------------
const $ = (sel) => document.querySelector(sel);
const userInput = $("#user-id");

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function userId() {
  return (userInput.value || "demo-user").trim();
}

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-Dev-User-ID": userId(),
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    const detail = data?.error?.message || data?.detail || res.statusText;
    throw new Error(detail);
  }
  return data;
}

function toast(message) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 4000);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------------------
// System badges — proves which providers are actually live
// ---------------------------------------------------------------------------
async function loadSystemInfo() {
  const box = $("#system-badges");
  try {
    const info = await api("/api/v1/system/info");
    const llmCls = info.llm.real ? "badge-real" : "badge-mock";
    const embCls = info.embedding.real ? "badge-real" : "badge-mock";
    box.innerHTML = `
      <span class="badge ${llmCls}">LLM: <b>${esc(info.llm.model)}</b> ${info.llm.real ? "● real" : "○ mock"}</span>
      <span class="badge ${embCls}">Embed: <b>${esc(info.embedding.model)}</b> · ${info.embedding.dimension}d ${info.embedding.real ? "● real" : "○ fake"}</span>
      <span class="badge badge-muted">env: ${esc(info.app_env)}</span>
    `;
  } catch (e) {
    box.innerHTML = `<span class="badge badge-mock">API unreachable — is the server running?</span>`;
  }
}

// ---------------------------------------------------------------------------
// Conversation state
// ---------------------------------------------------------------------------
let threadId = null;

async function ensureThread() {
  if (threadId) return threadId;
  const data = await api("/api/v1/conversations", { method: "POST" });
  threadId = data.thread_id;
  $("#thread-label").textContent = threadId;
  return threadId;
}

async function newConversation() {
  threadId = null;
  $("#chat-log").innerHTML = "";
  $("#pipeline").innerHTML = `<div class="empty-hint">New thread. Send a message to watch the layers work.</div>`;
  $("#thread-label").textContent = "creating…";
  try {
    await ensureThread();
  } catch (e) {
    toast(e.message);
  }
}

function addBubble(role, text) {
  const log = $("#chat-log");
  if (log.querySelector(".empty-hint")) log.innerHTML = "";
  const el = document.createElement("div");
  el.className = `msg ${role}`;
  el.textContent = text;
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
  return el;
}

// ---------------------------------------------------------------------------
// Send a message + drive the pipeline visualization
// ---------------------------------------------------------------------------
async function sendMessage(text) {
  $("#send").disabled = true;
  addBubble("user", text);
  const thinking = addBubble("pending", "thinking…");
  setTurnStatus("running");

  try {
    await ensureThread();
    const data = await api(`/api/v1/conversations/${threadId}/messages`, {
      method: "POST",
      body: { content: text },
    });
    thinking.remove();
    addBubble("assistant", data.response || "(no response)");
    await renderPipeline(data.memory || {}, data);
    setTurnStatus("done");
  } catch (e) {
    thinking.remove();
    toast(e.message);
    setTurnStatus("idle");
  } finally {
    $("#send").disabled = false;
  }
}

function setTurnStatus(state) {
  const el = $("#turn-status");
  el.className = "turn-status " + (state === "idle" ? "" : state);
  el.textContent = state === "running" ? "running…" : state === "done" ? "complete" : "idle";
}

// ---------------------------------------------------------------------------
// Pipeline rendering — every value here comes straight from the API response.
// The sequential reveal is purely presentational; the DATA is never invented.
// ---------------------------------------------------------------------------
async function renderPipeline(mem, full) {
  const pipe = $("#pipeline");
  const st = mem.short_term || {};
  const lt = mem.long_term || {};
  const cls = mem.classification || {};
  const retrieved = lt.retrieved || [];
  const topFact = profileTopFact(mem.structured_profile);

  pipe.innerHTML = `
    <div class="tiles">
      ${tile("🧠", "Short-term", `${st.message_count ?? 0} msgs`, "this session only")}
      ${tile("📇", "Profile", topFact || "—", "structured")}
      ${tile("🔍", "Recalled", `${retrieved.length}`, "by meaning")}
    </div>

    <div class="block">
      <div class="block-title">Recalled for this message <span class="bt-sub">· injected into Claude’s prompt</span></div>
      ${renderRetrieval(lt)}
    </div>

    <div class="block">
      <div class="block-title">This turn <span class="bt-sub">· what was saved, and where</span></div>
      ${renderTurn(cls, mem.decisions || [], lt, mem)}
      ${pendingLine(mem, full)}
    </div>

    <details class="more">
      <summary>Memory text given to Claude</summary>
      <div class="more-body">
        ${mem.assembled_context ? `<pre class="context">${esc(mem.assembled_context)}</pre>` : `<span class="none">empty</span>`}
      </div>
    </details>

    <details class="more" id="storage">
      <summary>🗄 Stored in the database — live from Redis &amp; Postgres</summary>
      <div class="more-body" id="storage-body"><span class="none">open to load the real records…</span></div>
    </details>
  `;
  pipe.scrollTop = 0;

  const sd = $("#storage");
  if (sd) sd.addEventListener("toggle", () => { if (sd.open) loadStorage(); });
}

async function loadStorage() {
  const body = $("#storage-body");
  if (!body) return;
  body.innerHTML = `<span class="none">loading live records…</span>`;
  try {
    body.innerHTML = renderStorageBody(await api("/api/v1/system/storage"));
  } catch (e) {
    body.innerHTML = `<span class="none">failed: ${esc(e.message)}</span>`;
  }
}

function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function renderStorageBody(s) {
  const struct = s.structured_redis || {};
  const facts = profileFacts(struct);
  const structHtml = Object.keys(facts).length ? kv(facts) : `<span class="none">empty</span>`;

  const lt = s.long_term_redis || [];
  const ltHtml = lt.length
    ? lt.map((m) => `<div class="db-item">“${esc(m.content)}” <span class="tag">${esc(m.memory_type)}</span>${
        m.source_thread_id && m.source_thread_id !== threadId ? ` <span class="badge-old">earlier session</span>` : ""
      }</div>`).join("")
    : `<span class="none">no records yet</span>`;

  const audit = s.audit_postgres || [];
  const auditHtml = audit.length
    ? audit.map((a) => `<div class="db-item"><span class="tag">${esc(a.layer)}</span> ${esc(a.operation)} <span class="db-time">${esc(fmtTime(a.created_at))}</span></div>`).join("")
    : `<span class="none">no rows yet</span>`;

  return `
    <div class="more-h">📇 Structured profile · RedisJSON</div>${structHtml}
    <div class="more-h">🔍 Long-term memories · Redis vector store (${lt.length})</div>${ltHtml}
    <div class="more-h">🗄 Audit trail · PostgreSQL (${audit.length})</div>${auditHtml}
  `;
}

function tile(icon, label, value, sub) {
  return `<div class="tile">
    <div class="tile-top">${icon} ${esc(label)}</div>
    <div class="tile-val">${esc(value)}</div>
    <div class="tile-sub">${esc(sub)}</div>
  </div>`;
}

function profileTopFact(p) {
  if (!p) return null;
  const tp = p.travel_preferences || {};
  if (tp.seat_preference && tp.seat_preference !== "no_preference") return tp.seat_preference + " seat";
  if (tp.meal_preference) return tp.meal_preference;
  const loy = Object.keys(p.loyalty_programs || {});
  if (loy.length) return loy[0];
  if (Array.isArray(tp.preferred_airlines) && tp.preferred_airlines.length) return tp.preferred_airlines[0];
  return null;
}

function pendingLine(mem, full) {
  if (!(mem.pending_prompt || full.pending_confirmation)) return "";
  return `<div class="amber-line">⏳ Waiting for your confirmation before saving sensitive info.</div>`;
}

function prettyOutcome(o) {
  const map = {
    write_long_term: "remembered",
    write_structured: "saved to profile",
    write_both_long_term_and_structured: "saved",
    supersede_existing: "updated",
    update_existing: "updated",
    delete_existing: "deleted",
    request_confirmation: "needs confirm",
    short_term_only: "kept in chat",
    ignore: "ignored",
  };
  return map[o] || o || "ignored";
}

function outcomeColor(o) {
  if (!o) return "grey";
  if (o.includes("structured") || o.includes("both")) return "green";
  if (o.includes("long_term") || o.includes("supersede")) return "blue";
  if (o.includes("confirmation")) return "amber";
  if (o.includes("delete")) return "red";
  return "grey";
}

function destFor(o) {
  if (!o) return ["— ignored"];
  if (o.includes("both")) return ["📇 Structured", "🔍 Long-term"];
  if (o.includes("structured")) return ["📇 Structured"];
  if (o.includes("supersede")) return ["🔍 Long-term (updated)"];
  if (o.includes("long_term")) return ["🔍 Long-term"];
  if (o.includes("confirmation")) return ["⏳ pending your OK"];
  if (o.includes("delete")) return ["🗑 removed"];
  if (o.includes("short_term")) return ["🧠 Short-term only"];
  return ["— ignored"];
}

function renderSaved(decisions) {
  if (!decisions.length) {
    return `<div class="turn-row"><span class="turn-k">memory</span><span class="none">nothing to save</span></div>`;
  }
  const rows = decisions.map((d) => {
    const cand = d.candidate || {};
    const content = cand.content ? `“${esc(cand.content)}”` : "(this message)";
    const dest = destFor(d.outcome).map((x) => `<span class="dest">${x}</span>`).join("");
    return `<div class="saved-row">${content} <span class="arrow">→</span> ${dest}</div>`;
  }).join("");
  return `<div class="turn-row top"><span class="turn-k">memory</span><div class="saved">${rows}</div></div>`;
}

function usedChip(on, label, detail) {
  const cls = on ? "uchip on" : "uchip off";
  const d = on && detail !== undefined && detail !== "" ? ` <b>${esc(detail)}</b>` : "";
  return `<span class="${cls}">${on ? "✓" : "○"} ${esc(label)}${d}</span>`;
}

function renderUsed(mem) {
  // What actually went into Claude's prompt this turn (parsed from the real
  // assembled context, so short-term is shown as used alongside the others).
  const ctx = mem.assembled_context || "";
  const stMsgs = (mem.short_term || {}).message_count ?? 0;
  const ltN = ((mem.long_term || {}).retrieved || []).length;
  const fN = Object.keys(profileFacts(mem.structured_profile)).length;
  const chips = [
    usedChip(ctx.includes("CURRENT SESSION"), "🧠 Short-term", `${stMsgs} msgs`),
    usedChip(ctx.includes("RELEVANT LONG-TERM"), "🔍 Long-term", ltN || ""),
    usedChip(ctx.includes("CONFIRMED STRUCTURED"), "📇 Structured", fN || ""),
  ].join("");
  return `<div class="turn-row top"><span class="turn-k">used</span><div class="used">${chips}</div></div>`;
}

function renderTurn(cls, decisions, lt, mem) {
  const request = [pill(cls.intent || "general", "blue")];
  if (cls.origin || cls.destination) {
    request.push(`<span class="route">${esc(cls.origin || "?")} → ${esc(cls.destination || "?")}</span>`);
  }
  const status = lt.degraded ? pill("degraded", "amber") : pill("healthy", "green");
  return `
    <div class="turn-row"><span class="turn-k">request</span><span>${request.join(" ")}</span></div>
    ${renderSaved(decisions)}
    ${renderUsed(mem)}
    <div class="turn-row"><span class="turn-k">status</span><span>${status}</span></div>
  `;
}

// ---- field renderers -------------------------------------------------------
function kv(obj, fallbacks = {}) {
  const rows = Object.entries(obj).map(([k, v]) => {
    const shown = v === null || v === undefined || v === ""
      ? `<span class="none">${esc(fallbacks[k] || "—")}</span>`
      : esc(v);
    return `<dt>${esc(k)}</dt><dd>${shown}</dd>`;
  });
  return `<dl class="kv">${rows.join("")}</dl>`;
}

function pill(text, color) {
  return `<span class="pill pill-${color}">${esc(text)}</span>`;
}

function profileFacts(p) {
  const facts = {};
  if (!p) return facts;
  const tp = p.travel_preferences || {};
  const hp = p.hotel_preferences || {};
  if (tp.seat_preference && tp.seat_preference !== "no_preference") facts["Seat"] = tp.seat_preference;
  if (tp.cabin_preference && tp.cabin_preference !== "economy") facts["Cabin"] = tp.cabin_preference;
  if (tp.avoid_red_eye) facts["Avoid red-eye"] = "yes";
  if (Array.isArray(tp.preferred_airlines) && tp.preferred_airlines.length) facts["Airlines"] = tp.preferred_airlines.join(", ");
  if (tp.meal_preference) facts["Meal"] = tp.meal_preference;
  if (hp.room_type) facts["Room"] = hp.room_type;
  if (hp.noise_preference) facts["Noise"] = hp.noise_preference;
  if (Array.isArray(hp.location_preferences) && hp.location_preferences.length) facts["Hotel location"] = hp.location_preferences.join(", ");
  if (p.preferred_language && p.preferred_language !== "en") facts["Language"] = p.preferred_language;
  const loy = Object.keys(p.loyalty_programs || {});
  if (loy.length) facts["Loyalty"] = loy.join(", ");
  return facts;
}

function renderRetrieval(lt) {
  if (lt.degraded) {
    return `<div class="amber-line">⚠ Vector store unavailable — answered without recall.</div>`;
  }
  const items = lt.retrieved || [];
  if (items.length === 0) {
    return `<span class="none">Nothing recalled — no related memory yet.</span>`;
  }
  return items.map((it) => {
    const m = it.memory || {};
    const sim = Math.max(0, Math.min(1, Number(it.similarity) || 0));
    const fromEarlier = m.source_thread_id && m.source_thread_id !== threadId;
    const badge = fromEarlier ? ` <span class="badge-old">↩ earlier session</span>` : "";
    const type = m.memory_type ? `<span class="tag">${esc(m.memory_type)}</span> ` : "";
    return `
      <div class="recall">
        <div class="recall-text">${type}“${esc(m.content || "")}”${badge}</div>
        <div class="recall-bar">
          <div class="bar"><span style="width:${(sim * 100).toFixed(0)}%"></span></div>
          <span class="bar-label">${sim.toFixed(2)}</span>
        </div>
      </div>`;
  }).join("");
}

// ---------------------------------------------------------------------------
// Wire up events
// ---------------------------------------------------------------------------
$("#chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("#message");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  sendMessage(text);
});

$("#new-convo").addEventListener("click", newConversation);

$("#reset-data").addEventListener("click", async () => {
  if (!confirm(`Delete ALL saved memory for user "${userId()}"?\n\nThis wipes the structured profile, long-term memories (Redis) and the audit trail (Postgres). Short-term chat is per-conversation and resets on its own.`)) {
    return;
  }
  try {
    const r = await api("/api/v1/system/reset", { method: "POST" });
    threadId = null;
    $("#thread-label").textContent = "no thread";
    $("#chat-log").innerHTML = `<div class="empty-hint">Memory wiped: ${r.memories_deleted} long-term, ${r.audit_rows_deleted} audit rows, profile ${r.profile_deleted ? "removed" : "was empty"}. Clean slate — start recording.</div>`;
    $("#pipeline").innerHTML = `<div class="empty-hint">Clean slate. Send a message to watch the memory layers fill up.</div>`;
    toast("Memory reset — clean slate");
  } catch (e) {
    toast(e.message);
  }
});

loadSystemInfo();
