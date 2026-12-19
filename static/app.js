const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(p, m = "GET", b) {
  const r = await fetch("/api/" + p, {method: m, headers: {"Content-Type": "application/json", "X-Lang": LANG}, body: b ? JSON.stringify(b) : undefined});
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && !p.startsWith("login")) showAuth();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function toast(m) { const e = $("#toast"); e.textContent = m; e.style.display = "block"; setTimeout(() => e.style.display = "none", 2500); }
const tv = (p, v) => I18N.en[p + v] ? t(p + v) : v;
const tag = r => `<span class="tag ${esc(r || "")}">${esc(r ? tv("risk_", r) : "—")}</span>`;

const TAB_IDS = ["dashboard", "profile", "plan", "log", "family", "sos", "doctor"];
const ROLES = {patient: TAB_IDS, family: ["dashboard", "sos"], doctor: ["dashboard", "doctor"]};
const LOAD = {dashboard: loadDash, profile: loadProfile, plan: loadPlan, log: loadLogs, family: loadFamily, sos: loadSOS, doctor: loadDoc};
let tab = "dashboard", aiOn = null, ME = null, signup = false;

function setBadge() { if (aiOn !== null) $("#ai").textContent = t(aiOn ? "ai_on" : "ai_off"); }
function applyLang() {
  document.documentElement.lang = LANG;
  document.querySelectorAll("[data-i18n]").forEach(e => e.textContent = t(e.dataset.i18n));
  document.querySelectorAll("[data-ph]").forEach(e => e.placeholder = t(e.dataset.ph));
  document.querySelectorAll(".langsel").forEach(x => x.value = LANG);
  setBadge(); whoText(); refreshAuth();
}
document.querySelectorAll(".langsel").forEach(sel => sel.onchange = e => {
  LANG = e.target.value;
  try { localStorage.setItem("lang", LANG); } catch (er) {}
  applyLang(); if (ME) buildNav();
});

function buildNav() {
  const allowed = ROLES[$("#role").value];
  $("#nav").innerHTML = allowed.map(id => `<button data-t="${id}">${t("tab_" + id)}</button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b => b.onclick = () => show(b.dataset.t));
  show(allowed.includes(tab) ? tab : allowed[0]);
}
function show(id) {
  tab = id;
  document.querySelectorAll("section").forEach(s => s.classList.toggle("on", s.id === id));
  document.querySelectorAll("#nav button").forEach(b => b.classList.toggle("on", b.dataset.t === id));
  LOAD[id]().catch(e => toast(e.message));
}
$("#role").onchange = buildNav;

/* ---------- dashboard + profile ---------- */
const PF = ["name", "age", "gender", "surgery", "surgeon", "hospital", "surgery_date", "discharge_date", "allergies", "emergency_contact", "emergency_phone"];
const cell = (k, v) => v ? `<div><small class="muted">${esc(k)}</small><br><b>${esc(v)}</b></div>` : "";
function renderPcard(p) {
  const el = $("#pcard");
  if (!p || !p.name) {
    el.innerHTML = `<div class="card center"><p class="muted">${t("no_profile")}</p><div class="row center">${$("#role").value === "patient" ? `<button id="demo2">${t("load_demo")}</button><button class="ghost" id="goprof">${t("create_profile")}</button>` : ""}</div></div>`;
    if ($("#demo2")) $("#demo2").onclick = loadDemo;
    if ($("#goprof")) $("#goprof").onclick = () => show("profile");
    return;
  }
  let pod = "";
  if (p.surgery_date) { const n = Math.floor((Date.now() - new Date(p.surgery_date)) / 864e5); if (n >= 0) pod = `${t("postop")} ${n}`; }
  const tel = (p.emergency_phone || "").replace(/[^\d+]/g, "");
  el.innerHTML = `<div class="card"><div class="row" style="justify-content:space-between"><h3 style="margin:0">👤 ${esc(p.name)}${p.age ? ", " + esc(p.age) : ""}${p.gender ? " · " + esc(p.gender) : ""}</h3>${pod ? `<span class="tag low">${esc(pod)}</span>` : ""}</div>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin-top:12px">
    ${cell(t("p_surgery"), p.surgery)}${cell(t("p_surgeon"), p.surgeon)}${cell(t("p_hospital"), p.hospital)}${cell(t("p_sdate"), p.surgery_date)}${cell(t("p_ddate"), p.discharge_date)}${cell(t("p_allergies"), p.allergies)}
    ${p.emergency_contact ? `<div><small class="muted">${t("emerg")}</small><br><b>${esc(p.emergency_contact)}</b> ${tel ? `<a href="tel:${tel}">📞 ${esc(p.emergency_phone)}</a>` : ""}</div>` : ""}</div></div>`;
}
async function loadDash() {
  const d = await api("dashboard"), role = $("#role").value;
  renderPcard(d.profile);
  const canSee = role !== "family" || d.family_can_view;
  $("#stats").innerHTML = `
    <div class="stat">${t("s_adherence")}<b>${d.adherence}%</b></div>
    <div class="stat">${t("s_risk")}<b>${d.latest ? tag(d.latest.risk) : "—"}</b></div>
    <div class="stat">${t("s_sos")}<b>${d.open_sos.length}</b></div>
    <div class="stat">${t("s_visit")}<b style="font-size:16px">${d.next_appt ? esc(d.next_appt.date + " " + d.next_appt.time) : "—"}</b></div>`;
  $("#alerts").innerHTML = d.alerts.length ? d.alerts.map(a => `<div class="item"><span>${tag(a.risk)} ${esc(a.ts)}${canSee ? " — " + esc(a.ai_note) : ""}</span></div>`).join("") : `<span class="muted">${t("no_alerts")}</span>`;
  $("#recent").innerHTML = !canSee ? `<span class="muted">${t("not_authorized")}</span>` :
    d.recent.map(l => `<div class="item"><span>${esc(l.ts)} · ${t("pain")} ${l.pain}/10 · ${l.fever}°C · ${t("swelling")}: ${esc(tv("sw_", l.swelling))} · ${l.sleep}h</span>${tag(l.risk)}</div>`).join("") || `<span class="muted">${t("no_reports")}</span>`;
  $("#lastsum").textContent = d.summary ? d.summary.ts + ": " + d.summary.text : t("none_yet");
}
async function loadProfile() {
  const p = await api("profile");
  PF.forEach(k => $("#p_" + k).value = p[k] || "");
}
$("#pform").onsubmit = async e => {
  e.preventDefault();
  const b = {}; PF.forEach(k => b[k] = $("#p_" + k).value);
  try { await api("profile", "POST", b); toast(t("profile_saved")); } catch (er) { toast(er.message); }
};
async function loadDemo() {
  if (!confirm(t("confirm_demo"))) return;
  try { await api("demo", "POST"); toast(t("demo_loaded")); show("dashboard"); } catch (e) { toast(e.message); }
}
$("#demo").onclick = loadDemo;
$("#reset").onclick = async () => {
  if (!confirm(t("confirm_clear"))) return;
  try { await api("reset", "POST"); toast(t("cleared")); show("profile"); } catch (e) { toast(e.message); }
};

/* ---------- plan ---------- */
async function loadPlan() {
  const items = await api("plan");
  if (!items.length) { $("#planlist").innerHTML = `<p class="muted">${t("no_plan")}</p>`; return; }
  const days = {}; items.forEach(i => (days[i.day] ||= []).push(i));
  $("#planlist").innerHTML = Object.keys(days).map(d => `<div class="card"><h3>${t("day")} ${d}</h3>` + days[d].map(i =>
    `<div class="item ${i.done ? "done" : ""}"><span><span class="cat">${esc(tv("cat_", i.category))}</span>${esc(i.task)}</span><input type="checkbox" style="width:22px" data-id="${i.id}" ${i.done ? "checked" : ""}></div>`).join("") + "</div>").join("");
  document.querySelectorAll("#planlist input").forEach(c => c.onchange = async () => { await api(`plan/${c.dataset.id}/toggle`, "POST"); loadPlan(); });
}
$("#sample").onclick = () => $("#dis").value = t("sample");
$("#gen").onclick = async () => {
  $("#gen").disabled = true; $("#gen").textContent = t("generating");
  try { const r = await api("plan/generate", "POST", {text: $("#dis").value}); toast(r.ai ? t("plan_ai") : t("plan_basic")); await loadPlan(); }
  catch (e) { toast(e.message); }
  $("#gen").disabled = false; $("#gen").textContent = t("gen_plan");
};

/* ---------- check-in ---------- */
$("#pain").oninput = e => $("#pv").textContent = e.target.value;
$("#logform").onsubmit = async e => {
  e.preventDefault();
  const b = {pain: +$("#pain").value, fever: +$("#fever").value, swelling: $("#swelling").value, sleep: +$("#sleep").value, appetite: $("#appetite").value, notes: $("#notes").value};
  try {
    const r = await api("logs", "POST", b);
    $("#logres").innerHTML = `<div class="card">${tag(r.risk)} <p>${esc(r.message)}</p>${r.risk === "high" ? `<p><b>${t("contact_now")}</b></p>` : ""}</div>`;
    $("#notes").value = ""; loadLogs();
  } catch (er) { toast(er.message); }
};
async function loadLogs() {
  const l = await api("logs");
  $("#loghist").innerHTML = l.map(x => `<div class="item"><span>${esc(x.ts)} · ${t("pain")} ${x.pain} · ${x.fever}°C · ${esc(tv("sw_", x.swelling))}</span>${tag(x.risk)}</div>`).join("") || `<span class="muted">${t("nothing_yet")}</span>`;
}

/* ---------- family ---------- */
$("#famform").onsubmit = async e => {
  e.preventDefault();
  try { await api("family", "POST", {name: $("#fname").value, relation: $("#frel").value, phone: $("#fphone").value}); e.target.reset(); toast(t("fam_added")); loadFamily(); }
  catch (er) { toast(er.message); }
};
async function loadFamily() {
  const f = await api("family");
  $("#famlist").innerHTML = f.length ? f.map(m => `<div class="card item"><span><b>${esc(m.name)}</b> ${esc(m.relation)} ${esc(m.phone)}<br><small class="muted">${m.can_view ? t("can_view") : t("paused")}</small></span>
    <span class="row"><button class="ghost" data-t="${m.id}">${m.can_view ? t("pause") : t("allow")}</button><button class="del" data-d="${m.id}">${t("remove")}</button></span></div>`).join("") : `<p class="muted">${t("no_family")}</p>`;
  document.querySelectorAll("[data-t]").forEach(b => { if (b.closest("#famlist")) b.onclick = async () => { await api(`family/${b.dataset.t}/toggle`, "POST"); loadFamily(); }; });
  document.querySelectorAll("[data-d]").forEach(b => b.onclick = async () => { await api(`family/${b.dataset.d}`, "DELETE"); loadFamily(); });
}

/* ---------- SOS ---------- */
$("#sosbtn").onclick = () => {
  if (!confirm(t("confirm_sos"))) return;
  const send = async (lat, lng) => {
    try {
      const r = await api("sos", "POST", {lat, lng});
      $("#sosres").innerHTML = `<p><b>🚨 SOS #${r.id} — ${t("sos_sent")}</b> ${lat ? `${t("location")}: <a target="_blank" rel="noopener" href="https://maps.google.com/?q=${lat},${lng}">${t("view_map")}</a>` : t("no_location")}</p><p>${t("notified")}: ${r.notified.map(n => esc(n.name)).join(", ")}</p>`;
      loadSOS();
    } catch (e) { toast(e.message); }
  };
  if (navigator.geolocation) navigator.geolocation.getCurrentPosition(p => send(p.coords.latitude, p.coords.longitude), () => send(null, null), {timeout: 5000});
  else send(null, null);
};
async function loadSOS() {
  const s = await api("sos");
  $("#soslist").innerHTML = s.map(x => `<div class="item"><span>#${x.id} · ${esc(x.ts)} · ${esc(tv("st_", x.status))}</span>${x.status === "OPEN" ? `<button class="ghost" data-r="${x.id}">${t("mark_resolved")}</button>` : ""}</div>`).join("") || `<span class="muted">${t("none")}</span>`;
  document.querySelectorAll("[data-r]").forEach(b => b.onclick = async () => { await api(`sos/${b.dataset.r}/resolve`, "POST"); loadSOS(); });
}

/* ---------- doctor ---------- */
$("#apform").onsubmit = async e => {
  e.preventDefault();
  try { await api("appts", "POST", {date: $("#adate").value, time: $("#atime").value, mode: $("#amode").value, note: $("#anote").value}); e.target.reset(); toast(t("appt_added")); loadDoc(); }
  catch (er) { toast(er.message); }
};
$("#sumbtn").onclick = async () => {
  $("#sumbtn").disabled = true; $("#sumbtn").textContent = t("generating");
  try { await api("summary", "POST"); toast(t("sum_shared")); await loadDoc(); } catch (e) { toast(e.message); }
  $("#sumbtn").disabled = false; $("#sumbtn").textContent = t("gen_summary");
};
async function loadDoc() {
  const [a, s] = await Promise.all([api("appts"), api("summaries")]);
  $("#aplist").innerHTML = a.map(x => `<div class="card item"><span>📅 <b>${esc(x.date)} ${esc(x.time)}</b> · ${esc(tv("mode_", x.mode))} ${esc(x.note)}</span><button class="del" data-a="${x.id}">${t("cancel")}</button></div>`).join("") || `<p class="muted">${t("no_appts")}</p>`;
  document.querySelectorAll("[data-a]").forEach(b => b.onclick = async () => { await api(`appts/${b.dataset.a}`, "DELETE"); loadDoc(); });
  $("#sumlist").innerHTML = s.map(x => `<div class="item"><span><small class="muted">${esc(x.ts)}</small><br>${esc(x.text)}</span></div>`).join("");
}


/* ---------- login ---------- */
function whoText() { if (ME) $("#who").textContent = `👤 ${ME.name} · ${t("role_" + ME.role)}`; }
function refreshAuth() { $("#abtn").textContent = t(signup ? "create" : "login"); $("#swap").textContent = t(signup ? "swap_have" : "swap_new"); }
function showAuth() { $("#auth").style.display = "flex"; }
function enter(u) { ME = u; $("#role").value = u.role; whoText(); $("#auth").style.display = "none"; tab = "dashboard"; buildNav(); }
function setMode(m) { signup = m; $("#nm").style.display = $("#rl").style.display = m ? "block" : "none"; $("#aerr").textContent = ""; refreshAuth(); }
$("#swap").onclick = e => { e.preventDefault(); setMode(!signup); };
document.querySelectorAll("[data-demo]").forEach(b => b.onclick = () => { setMode(false); $("#a_user").value = b.dataset.demo; $("#a_pass").value = b.dataset.demo + "123"; });
$("#authform").onsubmit = async e => {
  e.preventDefault(); $("#aerr").textContent = "";
  const b = {username: $("#a_user").value, password: $("#a_pass").value};
  if (signup) { b.name = $("#a_name").value; b.role = $("#a_role").value; }
  try { const u = await api(signup ? "register" : "login", "POST", b); $("#a_pass").value = ""; enter(u); }
  catch (er) { $("#aerr").textContent = er.message; }
};
$("#logout").onclick = async () => { try { await api("logout", "POST"); } catch (e) {} ME = null; $("#who").textContent = ""; $("#a_pass").value = ""; setMode(false); showAuth(); };

api("status").then(s => { aiOn = s.ai_enabled; setBadge(); }).catch(() => {});
applyLang();
setMode(false);
api("me").then(u => u.username ? enter(u) : showAuth()).catch(showAuth);
