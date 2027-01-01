// Shows what camcraft_panel.py answers. No feed is worked out here: every number comes from camcraft_feeds.py.
"use strict";
const $ = id => document.getElementById(id), KEY = new URLSearchParams(location.search).get("key") || "";
const LABEL = { "feed":"Feed", "spindle_rpm":"Spindle", "stepdown":"Stepdown", "links.approach.ramp_feed":"Ramp feed", "links.approach.ramp_rpm":"Ramp spindle" };
const LIMIT = { "cutting force":"cutting force", "force slope":"how fast the force rises", "max chip thickness":"the thickest chip allowed",
  "feed rate":"your max feed", "the min ramp chip":"the thinnest ramp chip allowed" };
const LIMITS = [["Fmax", "Max cutting force", "N"], ["slopeMax", "Max force rise per degree", "N/deg"], ["nmax", "Max spindle speed", "rpm"], ["vfmax", "Max feed", "mm/min"],
  ["pmax", "Spindle power", "kW"], ["tmax", "Spindle torque", "Nm"], ["deflMax", "Max tool deflection", "mm"], ["deflFinish", "Max deflection, finishing", "mm"]];
let S = null, open = null, off = new Set(), seen = "", dirty = false;

async function ask(what, body){
  const r = await fetch("api/" + what, { method:"POST", headers:{ "X-Key":KEY, "Content-Type":"application/json" }, body:JSON.stringify(body || {}) });
  const d = await r.json();
  if(d.error) throw new Error(d.error);
  return d;
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if(cls) e.className = cls; if(text !== undefined) e.textContent = text; return e; };
function say(t, kind){ $("msg").textContent = t || ""; $("msg").className = "msg" + (kind ? " " + kind : "") + (t ? "" : " hidden"); }

/* units: the job's own, as CamCraft shows it */
const inch = () => S && S.units === "inch";
const isRpm = p => p.endsWith("rpm"), unit = p => isRpm(p) ? "rpm" : p === "stepdown" ? (inch() ? "in" : "mm") : (inch() ? "in/min" : "mm/min");
function show(p, v){
  if(v === null || v === undefined) return "not set";
  if(!isRpm(p) && inch()) v /= 25.4;
  const d = p === "stepdown" ? (inch() ? 4 : 3) : isRpm(p) || !inch() ? 0 : 1;
  return v.toLocaleString("en-US", { maximumFractionDigits:d, useGrouping:false });
}
const len = v => inch() ? (v / 25.4).toFixed(4) + " in" : +v.toFixed(3) + " mm";

function applyLook(L){
  const r = document.documentElement.style, t = L.theme;
  for(const [k, v] of Object.entries(t)) if(typeof v === "string" && v[0] === "#") r.setProperty("--" + k, v);
  r.setProperty("--radius", t.radius + "px"); r.setProperty("--scale", L.scale);
  r.setProperty("--bevel", t.bevel ? `inset 1px 1px 0 ${t.bevel.highlight}, inset -1px -1px 0 ${t.bevel.shadow}` : "none");
  r.colorScheme = t.dark ? "dark" : "light";
}

const live = o => o.values.filter(v => !v.failed && !v.own);
const changes = o => live(o).some(v => v.changed);
function reason(o){
  if(o.kept && o.contour) return "";
  const f = o.values.find(v => v.failed), own = o.values.find(v => v.own);
  if(own) return "Kept. The thread mill numbers have not been cut, so the panel does not write them";
  if(f) return "Kept. No cut of this size fits your limits";
  if(/^two operations/.test(o.kept)) return "Kept. Two operations have this name; rename one in CamCraft";
  return "Kept. " + (o.kept || "").replace(/^a taper /, "a tapered tool ").replace(/^a /, "A ").replace(" is not covered", " is not covered by the optimizer");
}
function why(o){
  const v = live(o)[0];
  if(!changes(o)) return "Already at its best feed";
  if(!v.changed) return "Changes the " + live(o).filter(x => x.changed).map(x => LABEL[x.path].toLowerCase()).join(" and ") + " only";
  return v.limit ? "Limited by " + (LIMIT[v.limit] || v.limit) : "";
}

function row(o){
  const kept = !live(o).length, box = el("div", "op" + (kept ? " kept" : "") + (open === o.name ? " open" : "")), line = el("div", "line");
  const pick = el("span");
  if(!kept && changes(o)){
    const c = el("input"); c.type = "checkbox"; c.checked = !off.has(o.name); c.setAttribute("aria-label", "Change " + o.name);
    c.onclick = e => { e.stopPropagation(); c.checked ? off.delete(o.name) : off.add(o.name); foot(); };
    pick.append(c);
  }
  const name = el("span", "name", o.name); name.title = o.name;
  const f = live(o)[0], now = f ? f.now : o.feed;
  line.append(pick, name, el("span", "r num" + (kept ? " dim" : ""), show("feed", now)));
  line.append(el("span", "arrow", f && f.changed ? "→" : ""), el("span", "r new num", f && f.changed ? show("feed", f.new) : ""));
  if(o.contour){
    const a = el("span", "why ask"), i = el("input", "num"), lab = el("label", "", "Radial cut"); i.id = "ae-" + o.name; lab.htmlFor = i.id;
    i.value = S.ae[o.name] !== undefined ? +(inch() ? S.ae[o.name] / 25.4 : S.ae[o.name]).toFixed(4) : ""; i.inputMode = "decimal";
    i.onclick = e => e.stopPropagation();
    i.onchange = () => { const v = parseFloat(i.value.replace(",", ".")); read({ ae:{ ...S.ae, [o.name]:v > 0 ? v * (inch() ? 25.4 : 1) : null } }); };
    a.append(lab, i, el("span", "", inch() ? "in" : "mm"), el("span", "", kept ? (o.values.length ? reason(o) : "fill in to get a feed") : why(o)));
    line.append(a);
  }else line.append(el("span", "why", kept ? reason(o) : why(o)));
  if(!kept){ line.onclick = () => { open = open === o.name ? null : o.name; draw(); }; line.tabIndex = 0; line.onkeydown = e => { if(e.key === "Enter" && e.target === line) line.onclick(); }; }
  box.append(line);
  if(open === o.name && !kept) box.append(detail(o));
  return box;
}

function detail(o){
  const d = el("div", "detail"), t = el("table"), h = el("tr");
  ["", "Now", "Proposed", ""].forEach(x => h.append(el("th", "", x))); t.append(h);
  for(const v of live(o)){
    const r = el("tr");
    r.append(el("td", "", LABEL[v.path] || v.path), el("td", "num", show(v.path, v.now)), el("td", "num" + (v.changed ? " ch" : ""), v.changed ? show(v.path, v.new) : "same"), el("td", "u", unit(v.path)));
    t.append(r);
  }
  d.append(t);
  const side = live(o).find(v => v.mode === "side");
  if(side){
    const c = el("div", "cap num", `Cutting force ${Math.round(side.F)} N of ${S.limits.Fmax} N`), m = el("div", "meter"), i = el("i");
    i.style.width = Math.min(100, 100 * side.F / S.limits.Fmax) + "%"; m.append(i); d.append(c, m);
    d.append(el("div", "dim num", `${len(side.ae)} wide, ${len(side.ap)} deep, chip ${len(side.hex)}`));
  }
  const ramp = live(o).find(v => v.mode === "ramp");
  if(ramp && !S.rampRpm && ramp.path !== "feed") d.append(el("div", "note", "This CamCraft cannot slow the spindle for the ramp, so the ramp turns at the cutting speed. Watch it for welding."));
  if(ramp) d.append(el("div", "dim num", `Helix ${len(ramp.dia)} wide at ${ramp.angle.toFixed(1)} deg, chip ${len(ramp.fz)}`));
  if(o.note) d.append(el("div", "note", o.note));
  return d;
}

const chosen = () => S.ops.filter(o => changes(o) && !off.has(o.name)).map(o => o.name);
function foot(){
  const n = chosen().length;
  $("save").disabled = !n; $("save").textContent = n ? `Save a copy with ${n} change${n > 1 ? "s" : ""}` : "Save a copy";
  $("dest").textContent = `Writes ${S.copy}. Your job is not changed.`;
}
function draw(){
  const job = !!(S && S.ops);
  $("job").classList.toggle("hidden", !job); $("foot").classList.toggle("hidden", !job); $("start").classList.toggle("hidden", job);
  $("reload").classList.toggle("hidden", !job); $("other").classList.toggle("hidden", !job);
  if(!job) return;
  $("title").textContent = S.file; document.title = "Cut optimizer - " + S.file;
  const n = S.ops.filter(changes).length, k = S.ops.filter(o => !live(o).length).length;
  $("sum").textContent = n ? `${n} of ${S.ops.length} operations would change` : "Nothing to change";
  $("sub").textContent = k ? `${k} keep the numbers they have. Feeds in ${unit("feed")}.` : `Feeds in ${unit("feed")}.`;
  const box = $("ops"); box.textContent = "";
  for(const s of [...new Set(S.ops.map(o => o.setup))]){
    const h = el("div", "setup", s), c = el("span", "heads"); c.append(el("span", "", "Now"), el("span"), el("span", "", "Proposed")); h.append(c); box.append(h);
    S.ops.filter(o => o.setup === s).forEach(o => box.append(row(o)));
  }
  const L = $("limrows"); L.textContent = "";
  for(const [k, name, u] of LIMITS){
    const r = el("div", "row"), lab = el("label", "", name), i = el("input", "num"); i.id = "lim-" + k; lab.htmlFor = i.id; i.value = S.limits[k] ?? ""; i.inputMode = "decimal";
    i.onchange = () => { const v = parseFloat(i.value.replace(",", ".")); read({ limits:{ ...S.limits, [k]:v > 0 ? v : null }, typed:true }); };
    r.append(lab, i, el("span", "", u)); L.append(r);
  }
  $("limnote").textContent = S.limitsFrom;
  foot();
}

async function read(extra){
  say("Reading the job...", "wait"); $("start").classList.add("hidden");
  try{ S = { ...S, ...await ask("read", { path:S && S.path, ae:S && S.ae, limits:S && S.limits, ...extra }) }; dirty = false; say(""); draw(); }
  catch(e){ say(e.message); draw(); }
}
function start(recent, found){
  const s = $("start"); s.textContent = "";
  if(!found){
    s.append(el("b", "", "Where is CamCraft?"), el("span", "dim", "Choose camcraft-cli.exe in the folder that has camcraft-ui.exe. The panel asks once."));
    const b = el("button", "btn", "Browse..."); b.onclick = async () => { const d = await ask("locate"); if(d.found) first(); }; s.append(b); return;
  }
  s.append(el("b", "", "Choose a CamCraft job"));
  for(const p of recent){ const b = el("button", "btn job", p.split(/[\\/]/).pop()); b.title = p; b.onclick = () => read({ path:p, ae:{}, limits:undefined }); s.append(b); }
  const b = el("button", "btn", "Browse..."); b.onclick = async () => { const d = await ask("browse"); if(d.path) read({ path:d.path, ae:{}, limits:undefined }); }; s.append(b);
}
$("reload").onclick = () => read({});
$("other").onclick = async () => { S = null; off.clear(); open = null; say(""); start((await ask("look")).recent, true); $("title").textContent = "Cut optimizer"; draw(); };
$("save").onclick = async () => {
  $("save").disabled = true; say("Saving the copy...", "wait");
  try{ const d = await ask("save", { path:S.path, ae:S.ae, limits:S.limits, names:chosen() }); say(`Saved ${d.saved} with ${d.count} operation${d.count > 1 ? "s" : ""} changed. Open it in CamCraft, press Generate, and read the program before you cut.`, "ok"); }
  catch(e){ say(e.message); }
  await name(); foot(); scrollTo(0, 0);
};
async function name(){ const d = await ask("look", { path:S.path }); if(d.copy) S.copy = d.copy; }
async function watch(){
  try{
    const d = await ask("look", { path:S && S.path });
    if(JSON.stringify(d.look) !== seen){ seen = JSON.stringify(d.look); applyLook(d.look); }
    if(S && S.stamp && d.stamp !== S.stamp && !dirty){ dirty = true; say("The job was saved again in CamCraft. Press Read again to see the new numbers."); }
    return d;
  }catch(e){ say("The panel's helper has stopped. Close this window and open the panel again."); }
}
async function first(){
  const d = await watch(); if(!d) return;
  if(d.path && d.camcraft) await read({ path:d.path, ae:{} }); else { start(d.recent, d.camcraft); draw(); }
}
first().then(() => setInterval(watch, 1500));
