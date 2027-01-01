// Shows what camcraft_panel.py answers. No feed is worked out here: every number comes from camcraft_feeds.py.
"use strict";
const $ = id => document.getElementById(id), KEY = new URLSearchParams(location.search).get("key") || "";
const LABEL = { "feed":"Feed", "spindle_rpm":"Spindle", "stepdown":"Stepdown", "links.approach.ramp_feed":"Ramp feed", "links.approach.ramp_rpm":"Ramp spindle", "links.approach.helix_angle":"Ramp angle" };
const LIMIT = { "cutting force":"cutting force", "force slope":"how fast the force rises", "max chip thickness":"the thickest chip allowed",
  "feed rate":"your max feed", "the min ramp chip":"the thinnest ramp chip allowed" };
const LIMITS = [["Fmax", "Max cutting force", "N"], ["slopeMax", "Max force rise per degree", "N/deg"], ["nmax", "Max spindle speed", "rpm"], ["vfmax", "Max feed", "mm/min"],
  ["pmax", "Spindle power", "kW"], ["tmax", "Spindle torque", "Nm"], ["deflMax", "Max tool deflection", "mm"], ["deflFinish", "Max deflection, finishing", "mm"]];
const NEEDED = ["Fmax", "nmax"];   // the rest may be empty
/* S = the last answer, which is what the screen shows. want = what the person asked for, which may be ahead of it. */
let part = "side";   // which move the force graph shows
let S = null, want = { path:null, ae:{}, limits:null }, open = null, off = new Set(), seen = "", dirty = false, running = false, behind = false, drawing = false;
let bad = {};   // fields whose text is not a number yet: id -> [text, what to do]; nothing is saved meanwhile
const hint = () => Object.values(bad).map(b => b[1]).join(" ");
const ready = () => !!(S && S.ops) && !running && !behind && !dirty && !hint();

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
const isRpm = p => p.endsWith("rpm"), isAngle = p => p.endsWith("angle"), unit = p => isRpm(p) ? "rpm" : isAngle(p) ? "deg" : p === "stepdown" ? (inch() ? "in" : "mm") : (inch() ? "in/min" : "mm/min");
function show(p, v){
  if(v === null || v === undefined) return "not set";
  if(isAngle(p)) return v.toFixed(1);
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

const live = o => o.failed ? [] : o.values.filter(v => !v.own);
const changes = o => live(o).some(v => v.changed);
function reason(o){
  if(o.kept && o.contour) return "";
  const f = o.values.find(v => v.failed), own = o.values.find(v => v.own);
  if(own) return "Kept. The thread mill numbers have not been cut, so the panel does not write them";
  if(f) return `Kept. No feed for its ${f.mode === "side" ? "cut" : o.values.length > 1 ? "ramp" : "helix"} fits your limits, so its feed now breaks one of them. ${o.contour ? "A very thin pass makes a chip too thin to cut: leave more, or check the limits" : (/A stepdown of [\d.]+ mm works/.exec(f.failed) || ["Change its stepover, depth or ramp, or check the limits"])[0]}`;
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
    const a = el("span", "why ask" + (o.failed ? " bad" : "")), i = el("input", "num"), lab = el("label", "", "Radial cut"); i.id = "ae-" + o.name; lab.htmlFor = i.id;
    const ae = want.ae[o.name]; i.value = ae ? +(inch() ? ae / 25.4 : ae).toFixed(4) : ""; i.inputMode = "decimal";
    i.onclick = e => e.stopPropagation();
    field(i, "Radial cut", false, v => read({ ae:{ ...want.ae, [o.name]:v && v * (inch() ? 25.4 : 1) } }));
    a.append(lab, i, el("span", "", inch() ? "in" : "mm"), el("span", "", kept ? (o.failed ? reason(o) : "fill in to get a feed") : why(o)));
    line.append(a);
  }else line.append(el("span", "why" + (o.failed && !o.values.some(v => v.own) ? " bad" : ""), kept ? reason(o) : why(o)));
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
  if(o.graphs.length) d.append(force(o));
  const side = live(o).find(v => v.mode === "side");
  if(side){
    d.append(el("div", "dim num", `${len(side.ae)} wide, ${len(side.ap)} deep, chip ${len(side.hex)}`));
  }
  const ramp = live(o).find(v => v.mode === "ramp");
  if(ramp && !S.rampRpm && ramp.path !== "feed") d.append(el("div", "note", "This CamCraft cannot slow the spindle for the ramp, so the ramp turns at the cutting speed. Watch it for welding."));
  if(ramp) d.append(el("div", "dim num", `Helix ${len(ramp.dia)} wide at ${ramp.angle.toFixed(1)} deg, chip ${len(ramp.fz)}`));
  if(o.note) d.append(el("div", "note", o.note));
  return d;
}

/* "12,000" is twelve thousand and "0,02" a decimal comma, as in the Fusion panel. */
function number(t){
  if(/^[1-9]\d{0,2}(,\d{3})+(\.\d*)?$/.test(t)) return Number(t.replace(/,/g, ""));
  return /^(\d+\.?\d*|\.\d+|\d*,\d+)$/.test(t) ? Number(t.replace(",", ".")) : NaN;
}
/* A typed number counts when the field is left or Enter is pressed. Anything else stays in the field, marked, and blocks Save. */
function field(i, name, needed, set){
  i.dataset.was = i.value;
  if(bad[i.id]){ i.value = bad[i.id][0]; i.setAttribute("aria-invalid", "true"); }
  const commit = () => {
    if(drawing) return;
    const t = i.value.trim(), v = t ? number(t) : null, same = i.value === i.dataset.was, wrong = !same && (t ? !(v > 0) : needed), had = !!bad[i.id];
    if(wrong) bad[i.id] = [i.value, `${name}: type a number above 0${needed ? "" : ", or leave it empty"}. Nothing is saved until then.`]; else delete bad[i.id];
    i.toggleAttribute("aria-invalid", wrong);
    if(wrong || (same && had)){ if(!running) say(hint()); foot(); }
    if(!wrong && !same){ i.dataset.was = i.value; set(v); }
  };
  i.onblur = commit; i.onkeydown = e => { if(e.key === "Enter") commit(); };
}

/* The Fusion panel's "Force over one revolution": each hump is one tooth. Now is the thin line, proposed the filled one, the limit dashed. */
function force(o){
  const G = o.graphs.find(x => x.mode === part) || o.graphs[0], box = el("div", "force"), head = el("div", "fhead"), a = G.now, b = G.next;
  const word = G.mode === "side" ? "cut" : o.graphs.length > 1 ? "ramp" : "bore";
  head.append(el("b", "", "Force over one revolution"));
  if(o.graphs.length > 1) for(const x of o.graphs){
    const t = el("button", "tab" + (x === G ? " on" : ""), x.mode === "side" ? "Cut" : "Ramp"); t.type = "button"; t.setAttribute("aria-pressed", x === G); t.id = "tab-" + x.mode;
    t.onclick = () => { part = x.mode; draw(); $("tab-" + part).focus(); }; head.append(t);
  }
  const W = 440, H = 150, L = 30, B = 132, T = 10, top = Math.max(G.max, a ? a.peak : 0, b.peak) * 1.12, X = i => L + (W - L - 2) * i, Y = v => B - (B - T) * v / top;
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", `0 0 ${W} ${H}`); s.setAttribute("role", "img");
  s.setAttribute("aria-label", `Force over one turn. Now peaks at ${a ? Math.round(a.peak) : "unknown"} N, proposed at ${Math.round(b.peak)} N, limit ${Math.round(G.max)} N`);
  const put = (tag, cls, at, text) => { const e = document.createElementNS(s.namespaceURI, tag); e.setAttribute("class", cls); for(const k in at) e.setAttribute(k, at[k]); if(text !== undefined) e.textContent = text; s.append(e); };
  const path = F => "M" + F.concat(F[0]).map((v, i) => X(i / F.length).toFixed(1) + " " + Y(v).toFixed(1)).join("L");
  put("rect", "plot", { x:L, y:T, width:W - L - 2, height:B - T });
  for(const q of [90, 180, 270]) put("path", "grid", { d:`M${X(q / 360)} ${T}V${B}` });
  for(const q of [0, 90, 180, 270, 360]) put("text", "tick", { x:X(q / 360), y:H - 4, "text-anchor":q ? q < 360 ? "middle" : "end" : "start" }, q + "\u00b0");
  put("text", "tick", { x:L - 4, y:B, "text-anchor":"end" }, "0"); put("text", "tick", { x:L - 4, y:Y(G.max) + 4, "text-anchor":"end" }, Math.round(G.max));
  put("path", "fill", { d:path(b.force) + `L${X(1)} ${B}L${X(0)} ${B}Z` });
  if(a) put("path", "was", { d:path(a.force) });
  put("path", "next", { d:path(b.force) }); put("path", "max", { d:`M${L} ${Y(G.max)}H${W - 2}` });
  const key = el("div", "key num");
  for(const [c, x] of [["was", a ? `Now ${Math.round(a.peak)} N` : "Now: not known"], ["next", `Proposed ${Math.round(b.peak)} N`], ["max", `${G.bends ? "Bending limit" : "Limit"} ${Math.round(G.max)} N`]]){ const k = el("span", c); k.append(el("i"), x); key.append(k); }
  const used = Math.round(100 * b.peak / G.max);
  box.append(head, s, key, el("div", "num" + (used >= 90 ? " tight" : ""), `${used >= 90 ? "Tight: the" : "The"} proposed ${word} peaks at ${used} % of the ${G.bends ? "bending limit of this tool" : "force limit"}.`),
    el("div", "dim", (G.mode === "ramp" ? "Ramps and bores get 75 % of your limit. " : "") + "Calculated for a steady cut, not measured on your machine." + (S.limits.tir > 0 ? " Runout is not drawn: one tooth will peak higher." : "")));
  return box;
}

const chosen = () => S.ops.filter(o => changes(o) && !off.has(o.name)).map(o => o.name);
function foot(){
  const n = chosen().length;
  $("save").disabled = !n || !ready(); $("save").textContent = n ? `Save a copy with ${n} change${n > 1 ? "s" : ""}` : "Save a copy";
  $("dest").textContent = `Writes ${S.copy}. Your job is not changed.`;
}
/* Redraws around the field being typed in: its text, cursor and last counted value stay. */
function draw(){
  const a = document.activeElement, id = a && a.tagName === "INPUT" && a.type !== "checkbox" && a.id, keep = id && [a.value, a.dataset.was, a.selectionStart, a.selectionEnd];
  drawing = true; paint(); drawing = false;
  const i = id && $(id); if(!i) return;
  i.focus({ preventScroll:true });
  if(keep[0] !== keep[1]){ i.value = keep[0]; i.setSelectionRange(keep[2], keep[3]); }
}
function paint(){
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
    if(k === "pmax" && S.limits.usePow === false) continue;   // switched off in the Fusion panel
    const r = el("div", "row"), lab = el("label", "", name), i = el("input", "num"); i.id = "lim-" + k; lab.htmlFor = i.id; i.value = (want.limits || S.limits)[k] ?? ""; i.placeholder = k === "deflMax" ? "auto" : "none"; i.inputMode = "decimal";
    field(i, name, NEEDED.includes(k), v => read({ limits:{ ...(want.limits || S.limits), [k]:v } }));
    r.append(lab, i, el("span", "", u)); L.append(r);
  }
  $("limnote").textContent = S.limitsFrom + " Limits are always in metric units." + (S.unused ? " " + S.unused : "");
  foot();
}

/* One read at a time. What was typed meanwhile is read next, and an answer to an older question is never shown. */
async function read(extra){
  Object.assign(want, extra); behind = true;
  say("Reading the job...", "wait"); $("start").classList.add("hidden"); if(S) foot();
  if(running) return;
  running = true;
  let error = "", asked;
  do{
    asked = JSON.stringify(want); error = "";
    try{ const d = await ask("read", want); if(asked === JSON.stringify(want)){ S = d; dirty = behind = false; } }
    catch(e){ error = e.message; }
  }while(asked !== JSON.stringify(want));
  running = false;
  if(!want.path) return;   // the person went back to the list
  say(error ? error + (S ? " The numbers below are from before your last change. Press Read again." : "") : hint()); draw();
}
function start(recent, found){
  const s = $("start"); s.textContent = "";
  if(!found){
    s.append(el("b", "", "Where is CamCraft?"), el("span", "dim", "Choose camcraft-cli.exe in the folder that has camcraft-ui.exe. The panel asks once."));
    const b = el("button", "btn", "Browse..."); b.onclick = async () => { const d = await ask("locate"); if(d.found) first(); }; s.append(b); return;
  }
  s.append(el("b", "", "Choose a CamCraft job"));
  for(const p of recent){ const b = el("button", "btn job", p.split(/[\\/]/).pop()); b.title = p; b.onclick = () => read({ path:p, ae:{} }); s.append(b); }
  const b = el("button", "btn", "Browse..."); b.onclick = async () => { const d = await ask("browse"); if(d.path) read({ path:d.path, ae:{} }); }; s.append(b);
}
$("reload").onclick = () => read({});
$("other").onclick = async () => { S = null; want.path = null; want.ae = {}; bad = {}; off.clear(); open = null; say(""); start((await ask("look")).recent, true); $("title").textContent = "Cut optimizer"; draw(); };
$("save").onclick = async () => {
  if(!ready()) return;
  const shown = S, asked = JSON.stringify(want); running = true; $("save").disabled = true; say("Saving the copy...", "wait");
  try{ const d = await ask("save", { path:shown.path, ae:shown.ae, limits:shown.limits, seal:shown.seal, names:chosen() }); say(`Saved ${d.saved} with ${d.count} operation${d.count > 1 ? "s" : ""} changed. Open it in CamCraft, press Generate, and read the program before you cut.`, "ok"); }
  catch(e){ say(e.message); }
  running = false;
  if(S !== shown || asked !== JSON.stringify(want)) return want.path ? read({}) : undefined;   // typed, or another job picked, while saving
  try{ S.copy = (await ask("look", { path:S.path })).copy || S.copy; }catch(e){ /* watch says so */ }
  if(S) foot(); scrollTo(0, 0);
};
addEventListener("pagehide", () => { fetch("api/bye", { method:"POST", headers:{ "X-Key":KEY }, keepalive:true }); });
async function watch(){
  try{
    const at = S, d = await ask("look", { path:S && S.path });
    if(JSON.stringify(d.look) !== seen){ seen = JSON.stringify(d.look); applyLook(d.look); }
    if(at && at === S && d.stamp !== S.stamp && !dirty && !running){ dirty = true; foot(); say("The job was saved again in CamCraft. Press Read again to see the new numbers."); }
    return d;
  }catch(e){ say("The panel's helper has stopped. Close this window and open the panel again."); }
}
async function first(){
  const d = await watch(); if(!d) return;
  if(d.path && d.camcraft) await read({ path:d.path, ae:{} }); else { start(d.recent, d.camcraft); draw(); }
}
first().then(() => setInterval(watch, 1500));
