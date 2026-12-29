"use strict";
const $ = id => document.getElementById(id);
const F = FIRES, B = BURNED, EV = EVENTS, L0 = LAYERS, MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const CONF = ["low", "nominal", "high"], fmt = n => n.toLocaleString("en-GB");
const END = {"S-NPP": "2 November 2026"};                       // NASA ended the record on this day
const day0 = Date.parse(F.day0), iso = d => new Date(day0 + d * 864e5).toISOString().slice(0, 10);
const Y = new Int16Array(F.n), M = new Int8Array(F.n);
for (let i = 0; i < F.n; i++) { const s = iso(F.d[i]); Y[i] = +s.slice(0, 4); M[i] = +s.slice(5, 7) - 1; }
const className = Object.fromEntries(L0.classes.map(k => [k.code, k.name]));
const lastYear = +(F.sensors.map(s => s.lastData || s.lastDetection).sort().pop().slice(0, 4));

const ZONE = [`Below ${fmt(L0.zones[0])} m`, `${fmt(L0.zones[0])} to ${fmt(L0.zones[1])} m`, `${fmt(L0.zones[1])} to ${fmt(L0.zones[2])} m`, `Above ${fmt(L0.zones[2])} m`];
const BELT = ["scrub and broad-leaved", "chir pine", "temperate forest", "subalpine and higher"];
const zoneOf = e => e < L0.zones[0] ? 0 : e < L0.zones[1] ? 1 : e < L0.zones[2] ? 2 : 3;
const label = s => s === "MODIS" ? "MODIS" : "VIIRS " + s, UP = d => d === "Bar Swat" ? "Bar Swat (Upper Swat)" : d;
const BURN = ["No clear image", "Burn seen", "No burn seen"], RING = [{color: "#767676", dashArray: "1 4"}, {color: "#005a8c"}, {color: "#005a8c", dashArray: "5 4"}];
let current = [], burnedNow = [], eventsAll = [], eventsNow = [], unitIsTehsil = false, shownDistrict = "-1", yearBack = null;
/* ---------- filters ---------- */
const opt = (el, list) => { el.innerHTML = list.map(([v, t]) => `<option value="${v}">${t}</option>`).join(""); };
opt($("f-dist"), [[-1, "All districts"], ...L0.districts.map((d, i) => [i, UP(d)])]);
opt($("f-sensor"), F.sensors.map((s, i) => [i, `${label(s.name)} (from ${s.first.slice(0, 4)})`]));
opt($("f-zone"), [[-1, "All elevations"], ...ZONE.map((z, i) => [i, `${z}, ${BELT[i]}`])]);
opt($("f-lc"), [[-1, "All classes"], ...L0.classes.filter(k => k.fires).map(k => [k.code, k.name])]);
const months = new Set();
MONTHS.forEach((m, i) => {
  const b = document.createElement("button");
  b.type = "button"; b.textContent = m; b.setAttribute("aria-pressed", "false");
  b.onclick = () => { months.has(i) ? months.delete(i) : months.add(i); b.setAttribute("aria-pressed", months.has(i)); draw(); };
  b.id = "m" + i;
  $("f-months").append(b);
});
function setYears(keep) {
  const a = +F.sensors[$("f-sensor").value].first.slice(0, 4), list = [];
  for (let y = a; y <= lastYear; y++) list.push([y, y]);
  const old = [+$("f-y0").value, +$("f-y1").value];
  opt($("f-y0"), list); opt($("f-y1"), list);
  $("f-y0").value = keep ? Math.max(a, old[0]) : a;
  $("f-y1").value = keep ? Math.max(a, old[1]) : lastYear;
}
$("f-sensor").onchange = () => { setYears(false); draw(); };
$("f-y0").onchange = () => { if (+$("f-y0").value > +$("f-y1").value) $("f-y1").value = $("f-y0").value; draw(); };
$("f-y1").onchange = () => { if (+$("f-y1").value < +$("f-y0").value) $("f-y0").value = $("f-y1").value; draw(); };
["f-dist", "f-zone", "f-lc", "f-conf"].forEach(k => { $(k).onchange = draw; });
$("f-burn").onchange = () => { draw(); if (+$("f-burn").value >= 0 && !map.hasLayer(fires)) map.addLayer(fires); };
$("filters").addEventListener("reset", () => setTimeout(() => {
  months.clear(); document.querySelectorAll("#f-months button").forEach(b => b.setAttribute("aria-pressed", "false"));
  setYears(false); draw();
}));

/* ---------- map ---------- */
const map = L.map("map", {preferCanvas: true, zoomSnap: .25});
const credit = "Fires: NASA FIRMS. Burned area: NASA MCD64A1. Fire events: Su (2026), doi:10.5281/zenodo.21807914, CC BY 4.0. Districts and tehsils: OCHA COD-AB (CC BY-IGO), modified. Land cover: ESA WorldCover 2021 (CC BY 4.0). Terrain: Copernicus DEM GLO-30.";
map.attributionControl.setPrefix("Leaflet").addAttribution("Terrain: Copernicus DEM");
map.createPane("base").style.zIndex = 150; map.createPane("mask").style.zIndex = 220; map.createPane("lines").style.zIndex = 390;
const terrain = L.imageOverlay(L0.terrain, L0.terrainBounds, {pane: "base"}).addTo(map);
const osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 18, attribution: "&copy; <a href='https://www.openstreetmap.org/copyright'>OpenStreetMap</a> contributors"});
const cover = L.imageOverlay(L0.cover, L0.coverBounds, {opacity: .6});
const lineRenderer = L.svg({pane: "lines"});
const outline = L.geoJSON(L0.outline, {interactive: false, renderer: lineRenderer, style: {color: "#1a1a1a", weight: 1.3, fill: false}}).addTo(map);
outline.eachLayer(l => l.bindTooltip(l.feature.properties.district, {permanent: true, direction: "center", className: "dist"}));
const maskRenderer = L.svg({pane: "mask", padding: 1});
L.geoJSON(L0.outside, {interactive: false, renderer: maskRenderer, style: {stroke: false, fillColor: "#f7f6f3", fillOpacity: .86}}).addTo(map);
const points = L.layerGroup().addTo(map), repeat = L.layerGroup(), burnt = L.layerGroup(), fires = L.layerGroup();
const base = {"Terrain": terrain};
if (location.protocol.startsWith("http")) base["OpenStreetMap"] = osm;       // that service refuses pages opened from a file
L.control.layers(Object.keys(base).length > 1 ? base : {},
  {"Fire detections": points, "Years with detections (2 km)": repeat, "Burned area": burnt, "Fire events": fires, "Land cover 2021": cover, "District names and lines": outline}, {collapsed: innerWidth < 950, position: innerWidth < 950 ? "topright" : "bottomright"}).addTo(map);
L.control.scale({imperial: false}).addTo(map);
const home = outline.getBounds();
const PAD = {padding: [14, 14]};
map.setMaxBounds(L.latLngBounds(L0.terrainBounds).pad(.15)); map.options.minZoom = 7;
map.fitBounds(home, PAD);
const STEP = [[1, "#fbd98a"], [2, "#f0a552"], [4, "#d9604e"], [7, "#8f403d"], [10, "#442817"]];
const stepColour = n => STEP.filter(k => n >= k[0]).pop()[1];
function legend() {
  const sw = (c, t) => `<span><i style="background:${c}"></i>${t}</span>`, out = [];
  if (map.hasLayer(points)) out.push(`<span><i class="dot"></i>Fire detection (pixel centre)</span>`);
  if (map.hasLayer(repeat)) out.push("<span>Years with detections in a 2 km cell:</span>" + STEP.map((k, i) => sw(k[1], STEP[i + 1] ? (STEP[i + 1][0] - 1 > k[0] ? `${k[0]} to ${STEP[i + 1][0] - 1}` : k[0]) : `${k[0]} or more`)).join(""));
  if (map.hasLayer(burnt)) out.push(sw("#6b2d14", "Burned 500 m pixel"));
  if (map.hasLayer(fires)) out.push(`<span>Fire event (circle grows with size):</span>`, ...[[1, "ring"], [2, "ring dash"], [0, "ring dots"]].map(([k, c]) => `<span><i class="${c}"></i>${BURN[k].toLowerCase()}</span>`));
  if (map.hasLayer(cover)) out.push(L0.classes.map(k => sw(k.colour, k.name)).join(""));
  $("legend").innerHTML = out.join("");
}
map.on("overlayadd overlayremove", () => { legend(); drawMap(); }); legend();
const clock = t => String(t).padStart(4, "0").replace(/(..)$/, ":$1");
function popup(i) {
  return `<b>${iso(F.d[i])}, ${clock(F.t[i])} UTC</b><br>${F.sensors[F.s[i]].name}, ${F.k[i] ? "day" : "night"}, ${CONF[F.c[i]]} confidence` +
    `<br>Fire radiative power: ${F.f[i]} MW<br>${L0.tehsils[F.h[i]].name}, ${L0.districts[F.r[i]]} district, ${fmt(F.e[i])} m` +
    `<br>Main land cover: ${className[F.l[i]] || "unknown"} (${F.q[i]}% of pixel)${F.p[i] ? "<br>Near-real-time data, provisional" : ""}`;
}

/* ---------- charts ---------- */
const tip = $("tip");
function showTip(e, html) {
  tip.innerHTML = html; tip.hidden = false;
  const r = e.target.getBoundingClientRect(), x = e.clientX || r.x + r.width / 2, y = e.clientY || r.y + 20;
  tip.style.left = Math.min(x + 12, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = y - 34 + "px";
}
function niceStep(m) { const p = 10 ** Math.floor(Math.log10(Math.max(m, 4) / 4)); return Math.max(1, [1, 2, 5, 10].map(k => k * p).find(s => m / s <= 5) || 10 * p); }
function bars(el, items, name, o = {}) {
  const unit = o.unit || "detections", show = v => o.dec ? v.toLocaleString("en-GB", {maximumFractionDigits: 1, minimumFractionDigits: 1}) : fmt(v);
  const W = Math.max(280, el.clientWidth), H = 190, l = 44, b = 24, t = 18, max = Math.max(1, ...items.map(d => d.v));
  const step = niceStep(max), top = Math.ceil(max / step) * step, y = v => t + (H - t - b) * (1 - v / top);
  const bw = (W - l - 4) / items.length, w = Math.min(30, bw - 2), every = Math.ceil(36 / bw), peak = items.findIndex(d => d.v === max);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="${name}"><defs><pattern id="hatch-${el.id}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="#fff"/><rect width="3" height="6" fill="${o.colour || "#d55e00"}"/></pattern></defs>`;
  for (let v = 0; v <= top; v += step) s += `<line x1="${l}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="#e0e0e0"/><text x="${l - 6}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`;
  items.forEach((d, i) => {
    const x = l + i * bw + (bw - w) / 2, h = y(0) - y(d.v), r = Math.min(4, h, w / 2);
    if (h > 0) s += `<path style="fill:${d.part ? `url(#hatch-${el.id});stroke:${o.colour || "#d55e00"}` : o.colour || "#d55e00"}" d="M${x},${y(0)}v${r - h}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}v${h - r}z"/>`;
    if (i === peak && d.v) s += `<text class="val" x="${x + w / 2}" y="${y(d.v) - 5}" text-anchor="middle">${show(d.v)}</text>`;
    if (i % every === 0) s += `<text x="${x + w / 2}" y="${H - 7}" text-anchor="middle">${d.k}</text>`;
    s += `<rect class="hit" tabindex="0" role="img" aria-label="${d.k}: ${show(d.v)} ${unit}${d.part ? ", incomplete" : ""}" data-i="${i}" x="${l + i * bw}" y="${t}" width="${bw}" height="${H - t - b}"/>`;
  });
  el.innerHTML = s + "</svg>";
  el.querySelectorAll(".hit").forEach(h => {
    const d = items[h.dataset.i], f = e => showTip(e, `<b>${d.k}</b>: ${show(d.v)} ${unit}${d.part ? "<br>" + d.part : ""}`);
    h.onmousemove = f; h.onfocus = f; h.onmouseleave = h.onblur = () => { tip.hidden = true; };
    if (o.click) { h.style.cursor = "pointer"; h.onclick = () => { tip.hidden = true; o.click(+h.dataset.i); }; h.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); h.onclick(); } }; }
  });
}

/* ---------- incomplete years ---------- */
function partial(s, y) {
  const x = F.sensors[s], last = x.lastData || x.lastDetection;
  if (x.name === "NOAA-21" && y === 2023) return "record starts in March 2023";
  if (!L0.complete && y >= 2025) return y === 2025 ? "far west of the Division not covered yet" : "incomplete: file ends in September 2026, far west not covered yet";
  if (x.name === "S-NPP" && y === 2026) return "sensor record ended on 2 November 2026, with outages in April, July and August";
  if (y === +last.slice(0, 4) && last.slice(5) < "12-31") return x.name === "MODIS" && last >= "2026-12-01" ? `data to ${last}; Terra stopped on 1 December 2026` : `data to ${last}`;
  if (x.name === "NOAA-20" && y === 2018) return "record starts in April 2018";
  if (x.name === "MODIS" && y <= 2002) return "mostly one satellite (Terra) before mid-2002";
  return "";
}

/* ---------- main update ---------- */
function filters() {
  const v = k => +$(k).value;
  return {s: v("f-sensor"), a: v("f-y0"), b: v("f-y1"), r: v("f-dist"), z: v("f-zone"), l: v("f-lc"), c: v("f-conf")};
}
function select() {
  const q = filters(), out = [], burnt = [];
  const place = (y, m, r, e, l) => y >= q.a && y <= q.b && (!months.size || months.has(m)) && (q.r < 0 || r === q.r) && (q.z < 0 || zoneOf(e) === q.z) && (q.l < 0 || l === q.l);
  for (let i = 0; i < F.n; i++) if (F.s[i] === q.s && F.c[i] >= q.c && place(Y[i], M[i], F.r[i], F.e[i], F.l[i])) out.push(i);
  for (let i = 0; i < B.n; i++) if (place(B.a[i], B.m[i], B.r[i], B.e[i], B.l[i])) burnt.push(i);
  // events carry no land cover, so they are hidden from the list when a land-cover filter is set
  const ev = q.l >= 0 ? [] : EV.filter(e => place(+e[0].slice(0, 4), +e[0].slice(5, 7) - 1, e[4], e[9], -1)).sort((x, y) => y[6] - x[6]);
  return [out, burnt, ev];
}
const pct = (a, b) => !a || !b ? "0%" : 200 * a < b ? "<1%" : Math.round(100 * a / b) + "%", one = v => v.toLocaleString("en-GB", {minimumFractionDigits: 1, maximumFractionDigits: 1});
const longDate = d => new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", {day: "numeric", month: "long", year: "numeric", timeZone: "UTC"});
function rowsHTML(rows, max, colour) {
  return rows.map(o => `<div class="hbar"><span>${o.k}${o.sub ? `<small>${o.sub}</small>` : ""}</span><div><i style="width:${max ? 100 * o.v / max : 0}%;background:${colour}"></i></div><b>${fmt(o.v)}</b><em>${o.t}</em></div>`).join("");
}
function spark(y, years, top) {
  const w = 4, h = 20;
  return `<svg class="spark" width="${years.length * (w + 1)}" height="${h}" aria-hidden="true">${years.map((k, i) => { const v = y[k] || 0, b = v ? Math.max(1, h * v / top) : 0; return `<rect x="${i * (w + 1)}" y="${h - b}" width="${w}" height="${b}" fill="#d55e00"/>`; }).join("")}</svg>`;
}
const HEAT = [[1, "#fff0cf", "#1a1a1a"], [10, "#fbd98a", "#1a1a1a"], [25, "#f0a552", "#1a1a1a"], [50, "#e07b52", "#1a1a1a"], [100, "#8f403d", "#fff"], [200, "#442817", "#fff"]];

function draw() {
  [current, burnedNow, eventsAll] = select();
  const wanted = +$("f-burn").value, count = [0, 0, 0];
  eventsAll.forEach(e => count[e[10]]++);
  eventsNow = wanted < 0 ? eventsAll : eventsAll.filter(e => e[10] === wanted);
  const q = filters(), S = F.sensors[q.s], units = unitIsTehsil ? L0.tehsils.map((t, i) => ({name: t.name, d: t.d, area: t.area, i})) : L0.districts.map((d, i) => ({name: UP(d), d: i, area: L0.area[i], i}));
  const blank = () => ({n: 0, days: new Set(), y: {}, tree: 0, ba: 0});
  const byY = {}, byM = Array(12).fill(0), cal = {}, U = units.map(blank), D = Array(L0.districts.length).fill(0), Z = [0, 0, 0, 0], C = {}, days = new Set();
  let night = 0;
  for (const i of current) {
    const y = Y[i], m = M[i], u = U[unitIsTehsil ? F.h[i] : F.r[i]];
    byY[y] = (byY[y] || 0) + 1; byM[m]++; cal[y * 12 + m] = (cal[y * 12 + m] || 0) + 1; days.add(F.d[i]);
    D[F.r[i]]++; Z[zoneOf(F.e[i])]++; C[F.l[i]] = (C[F.l[i]] || 0) + 1; if (!F.k[i]) night++;
    u.n++; u.days.add(F.d[i]); u.y[y] = (u.y[y] || 0) + 1; if (F.l[i] === 10) u.tree++;
  }
  const baY = {};
  for (const i of burnedNow) { baY[B.a[i]] = (baY[B.a[i]] || 0) + B.km2; U[unitIsTehsil ? B.h[i] : B.r[i]].ba += B.km2; }
  const n = current.length, ba = burnedNow.length * B.km2, pm = Math.max(...byM), dm = Math.max(...D), top = L0.districts[D.indexOf(dm)], ev = eventsAll[0];
  const span = q.a === q.b ? `In ${q.a}` : `From ${q.a} to ${q.b}`;

  $("k-n").textContent = fmt(n); $("k-n2").textContent = n ? `${pct(night, n)} at night` : "";
  $("k-days").textContent = fmt(days.size); $("k-days2").textContent = n ? `${one(n / days.size)} detections per such day` : "";
  $("k-ba").textContent = one(ba) + " km²"; $("k-ba2").textContent = "independent of the sensor filter";
  $("k-month").textContent = n ? MONTHS[byM.indexOf(pm)] : "none"; $("k-month2").textContent = n ? `${pct(pm, n)} of detections` : "";
  $("k-dist").textContent = n ? top : "none"; $("k-dist2").textContent = n ? `${pct(dm, n)} of detections` : "";
  $("k-ev").textContent = ev ? one(ev[6]) + " km²" : "none"; $("k-ev2").textContent = ev ? `${L0.tehsils[ev[5]].name}, ${MONTHS[+ev[0].slice(5, 7) - 1]} ${ev[0].slice(0, 4)}` : q.l >= 0 ? "not available by land cover" : "";
  const full = ["January","February","March","April","May","June","July","August","September","October","November","December"];
  $("lead").innerHTML = n ? `${span}, ${label(S.name)} recorded <b>${fmt(n)} fire detections</b> on ${fmt(days.size)} days${q.r < 0 ? ` in Malakand Division; <b>${UP(top)}</b> had ${pct(dm, n)} of them` : ` in ${UP(L0.districts[q.r])}`}. ${months.size === 1 ? "" : `<b>${full[byM.indexOf(pm)]}</b> was the peak month with ${pct(pm, n)}. `}${pct(Z[1], n)} were in the ${ZONE[1]} belt, where chir pine is common.` : "No detections match these filters.";

  const years = [], burnYears = [];
  for (let y = q.a; y <= q.b; y++) {
    years.push({k: y, v: byY[y] || 0, part: partial(q.s, y)});
    burnYears.push({k: y, v: baY[y] || 0, part: y === +B.last.slice(0, 4) && B.last.slice(5) !== "12" ? `data to ${full[+B.last.slice(5) - 1]} ${y}` : ""});
  }
  const pickYear = i => {
    const y = years[i].k;
    if (q.a === y && q.b === y && yearBack) { [$("f-y0").value, $("f-y1").value] = yearBack; yearBack = null; }
    else { if (q.a !== q.b) yearBack = [q.a, q.b]; $("f-y0").value = $("f-y1").value = y; }
    draw();
  };
  bars($("c-year"), years, "Detections per year", {click: pickYear});
  bars($("c-burn"), burnYears, "Burned area per year", {unit: "km²", dec: true, colour: "#6b2d14", click: pickYear});
  bars($("c-month"), MONTHS.map((k, i) => ({k, v: byM[i]})), "Detections per month", {click: i => $("m" + i).click()});
  const nt = l => { const p = l.filter(d => d.part); return p.length ? "Hatched = incomplete or not comparable. " + p.map(d => `${d.k}: ${d.part}`).join("; ") + "." : ""; };
  $("year-note").textContent = nt(years); $("burn-note").textContent = nt(burnYears) || "MODIS MCD64A1, 500 m pixels. Small burns are missed.";

  $("calendar").innerHTML = `<table class="cal"><thead><tr><th>Year</th>${MONTHS.map(m => `<th>${m}</th>`).join("")}<th>Total</th></tr></thead><tbody>${years.slice().reverse().map(d => `<tr><th>${d.k}${d.part ? "*" : ""}</th>${MONTHS.map((m, i) => {
    const v = cal[d.k * 12 + i] || 0, h = v ? HEAT.filter(k => v >= k[0]).pop() : null;
    return `<td${h ? ` style="background:${h[1]};color:${h[2]}"` : ""}>${v || "<i>0</i>"}</td>`;
  }).join("")}<td class="sum">${fmt(d.v)}</td></tr>`).join("")}</tbody></table><p class="hint">${years.some(d => d.part) ? "* Year not comparable or incomplete; see the note under the yearly chart." : ""}</p>`;

  $("c-zone").innerHTML = rowsHTML(Z.map((v, i) => ({k: ZONE[i], sub: BELT[i], v, t: `${pct(v, n)}${q.r < 0 ? ` | ${one(100 * v / L0.zoneArea[i])} per 100 km²` : ""}`})), Math.max(...Z), "#d55e00");
  const cl = L0.classes.map(k => ({k: k.name, v: C[k.code] || 0})).filter(o => o.v).sort((x, y) => y.v - x.v).map(o => ({...o, t: pct(o.v, n)}));
  $("c-lc").innerHTML = rowsHTML(cl, cl.length ? cl[0].v : 0, "#d55e00") || "<p>None.</p>";

  const yk = years.map(d => d.k);
  $("table").tHead.innerHTML = `<tr><th>${unitIsTehsil ? "Tehsil</th><th class='l'>District" : "District"}</th><th>Detections</th><th>Per 100 km²</th><th>Days with detections</th><th>Burned area, km²</th><th>In mainly tree cover</th><th>Highest year</th><th>${q.a} to ${q.b}</th></tr>`;
  $("table").tBodies[0].innerHTML = units.filter(u => q.r < 0 || u.d === q.r).sort((x, y) => U[y.i].n - U[x.i].n || x.name.localeCompare(y.name)).map(u => {
    const d = U[u.i], hy = Object.entries(d.y).sort((x, y) => y[1] - x[1] || x[0] - y[0])[0];
    return `<tr tabindex="0" data-d="${u.d}"><td>${u.name}</td>${unitIsTehsil ? `<td class="l">${UP(L0.districts[u.d])}</td>` : ""}<td>${fmt(d.n)}</td><td>${one(100 * d.n / u.area)}</td><td>${fmt(d.days.size)}</td><td>${one(d.ba)}</td><td>${d.n ? pct(d.tree, d.n) : "none"}</td><td>${hy ? `${hy[0]} (${fmt(hy[1])})` : "none"}</td><td>${hy ? spark(d.y, yk, hy[1]) : ""}</td></tr>`;
  }).join("");
  $("events").tBodies[0].innerHTML = eventsNow.slice(0, 12).map((e, i) => `<tr tabindex="0" data-i="${i}"><td>${longDate(e[0])}</td><td>${longDate(e[1])}</td><td class="l">${UP(L0.districts[e[4]])}</td><td class="l">${L0.tehsils[e[5]].name}</td><td>${one(e[6])}</td><td>${e[7]}</td><td>${fmt(e[9])}</td><td class="l">${BURN[e[10]]}</td></tr>`).join("") || `<tr><td colspan="8">${q.l >= 0 ? "Events have no land-cover class. Set land cover to all classes to see them." : "No fire events match. The event record covers March 2012 to December 2025."}</td></tr>`;
  const clear = count[1] + count[2];
  $("burn-sum").innerHTML = eventsAll.length ? `Burn seen at <b>${fmt(count[1])}</b> of ${fmt(clear)} fire events with clear images${clear ? ` (${pct(count[1], clear)})` : ""}; no burn seen at ${fmt(count[2])}; no clear image for ${fmt(count[0])}.` : "";

  drawMap();
  if ($("f-dist").value !== shownDistrict) {
    shownDistrict = $("f-dist").value; let target = home;
    outline.eachLayer(l => { if (l.feature.properties.district === L0.districts[shownDistrict]) target = l.getBounds(); });
    map.fitBounds(target, PAD);
  }
  const w = [];
  if (!L0.complete) w.push("<b>2025 and 2026 are incomplete.</b> The present files miss the far west of Bajaur and Lower Chitral and end in September 2026. NOAA-21 is not loaded yet.");
  if (END[S.name] && q.b >= 2026) w.push(`<b>${label(S.name)} stopped on ${END[S.name]}.</b> For later fires choose VIIRS NOAA-20${F.sensors.some(x => x.name === "NOAA-21") ? " or NOAA-21" : ""}.`);
  $("warning").innerHTML = w.map(t => `<p>${t}</p>`).join(""); $("warning").hidden = !w.length;
}
function drawMap() {
  [points, repeat, burnt, fires].forEach(g => g.clearLayers());
  if (map.hasLayer(repeat)) {
    const cell = {}, h = .018, w = .0221;
    for (const i of current) { const k = Math.floor(F.y[i] / h) + "," + Math.floor(F.x[i] / w); (cell[k] = cell[k] || new Set()).add(Y[i]); }
    for (const k in cell) {
      const [a, b] = k.split(",").map(Number), ys = [...cell[k]].sort();
      L.rectangle([[a * h, b * w], [(a + 1) * h, (b + 1) * w]], {stroke: false, fillColor: stepColour(ys.length), fillOpacity: .85}).bindPopup(`<b>${ys.length} ${ys.length > 1 ? "years" : "year"} with detections</b><br>${ys.join(", ")}`).addTo(repeat);
    }
  }
  if (map.hasLayer(burnt)) for (const i of burnedNow) {
    const h = B.km2 ** .5 / 111.2 / 2, w = h / Math.cos(B.y[i] * Math.PI / 180);
    L.rectangle([[B.y[i] - h, B.x[i] - w], [B.y[i] + h, B.x[i] + w]], {stroke: false, fillColor: "#6b2d14", fillOpacity: .8}).bindPopup(`<b>Burned in ${MONTHS[B.m[i]]} ${B.a[i]}</b> (day ${B.b[i]} of the year)<br>${L0.tehsils[B.h[i]].name}, ${UP(L0.districts[B.r[i]])}, ${fmt(B.e[i])} m<br>Main land cover: ${className[B.l[i]] || "unknown"}`).addTo(burnt);
  }
  if (map.hasLayer(points)) for (const i of current) L.circleMarker([F.y[i], F.x[i]], {radius: 3.2, color: "#fff", weight: .6, fillColor: "#d55e00", fillOpacity: .85}).bindPopup(() => popup(i)).addTo(points);
  if (map.hasLayer(fires)) for (const e of eventsNow) L.circleMarker([e[3], e[2]], {radius: 3 + 4 * Math.sqrt(e[6]), weight: 1.5, ...RING[e[10]], fillColor: "#56b4e9", fillOpacity: e[10] === 1 ? .25 : .04}).bindPopup(eventText(e)).addTo(fires);
}
const eventText = e => `<b>Fire event, ${longDate(e[0])} to ${longDate(e[1])}</b><br>${L0.tehsils[e[5]].name}, ${UP(L0.districts[e[4]])}, ${fmt(e[9])} m<br>Detected fire pixels: ${one(e[6])} km²<br>${e[10] ? `<b>${BURN[e[10]]}</b> in ${e[12] ? "Landsat" : "Sentinel-2"} images: ${e[11]}% of the fire area changed` : "No clear satellite image for a burn check"}`;
const rowAction = (id, f) => { const h = e => { const r = e.target.closest("tbody tr[tabindex]"); if (r && (e.type === "click" || e.key === "Enter")) f(r); }; $(id).addEventListener("click", h); $(id).addEventListener("keydown", h); };
rowAction("table", r => { $("f-dist").value = $("f-dist").value === r.dataset.d ? -1 : r.dataset.d; draw(); });
rowAction("events", r => {
  const e = eventsNow[r.dataset.i];
  if (!map.hasLayer(fires)) map.addLayer(fires);
  map.setView([e[3], e[2]], 11); L.popup().setLatLng([e[3], e[2]]).setContent(eventText(e)).openOn(map);
  $("map").scrollIntoView({behavior: "smooth", block: "center"});
});
[["t-dist", false], ["t-teh", true]].forEach(([id, v]) => { $(id).onclick = () => { unitIsTehsil = v; $("t-dist").setAttribute("aria-pressed", !v); $("t-teh").setAttribute("aria-pressed", v); draw(); }; });

/* ---------- header: real elevation profile, south to north ---------- */
(() => {
  const p = L0.profile, W = 1000, H = 90, x = i => (i * W / (p.length - 1)).toFixed(1), y = v => (H - H * v / 7900).toFixed(1);
  const area = k => `M0,${H}` + p.map((v, i) => `L${x(i)},${y(v[k])}`).join("") + `L${W},${H}Z`;
  $("ridge").innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Elevation profile of Malakand Division from south to north"><path d="${area(1)}" fill="#3d525e"/><path d="${area(0)}" fill="#546d7a"/></svg><p><span>South, Buner and Malakand</span><span>Highest and median elevation of the Division</span><span>North, Chitral</span></p>`;
})();

$("csv").onclick = () => {
  const rows = ["sensor,date,time_utc,latitude,longitude,district,tehsil,elevation_m,confidence,frp_mw,day_night,main_land_cover,land_cover_share_pct,near_real_time"];
  for (const i of current) rows.push([F.sensors[F.s[i]].name, iso(F.d[i]), clock(F.t[i]), F.y[i], F.x[i], L0.districts[F.r[i]], L0.tehsils[F.h[i]].name, F.e[i], CONF[F.c[i]], F.f[i], F.k[i] ? "day" : "night", className[F.l[i]] || "", F.q[i], F.p[i]].join(","));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.join("\n") + "\n"], {type: "text/csv"}));
  a.download = `malakand_fires_${F.sensors[$("f-sensor").value].name}_${$("f-y0").value}_${$("f-y1").value}.csv`;
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};

/* ---------- pages ---------- */
function page(notes) {
  $("page-notes").hidden = !notes; $("page-dash").hidden = notes;
  $("tab-notes").setAttribute("aria-pressed", notes); $("tab-dash").setAttribute("aria-pressed", !notes);
  if (!notes) { map.invalidateSize(); draw(); map.fitBounds(home, PAD); }
  scrollTo(0, 0);
}
$("tab-dash").onclick = () => page(false); $("tab-notes").onclick = () => page(true);
$("page-notes").innerHTML = notesHTML(F, L0, B);
$("foot").textContent = `Prepared by Kaleem Mehmood, University of Swat. Built ${longDate(L0.built)}${L0.fetched ? ", FIRMS data downloaded " + longDate(L0.fetched) : ""}. ${credit}`;
const DOI = "10.5281/zenodo.25720078";       // DOI of the published detection table
$("cite").textContent = "Mehmood, K. (2026). Satellite fire detections in Malakand Division, Pakistan, 2001 to 2026 (version 1.0) [Data set]. "
  + (DOI ? `Zenodo. https://doi.org/${DOI}` : "https://kmkamilkhel.github.io/malakand-fire-dashboard/");
$("cite-copy").onclick = async () => {
  const b = $("cite-copy");
  try { await navigator.clipboard.writeText($("cite").textContent); b.textContent = "Copied"; }
  catch { getSelection().selectAllChildren($("cite")); b.textContent = "Selected, press Ctrl+C"; }
  setTimeout(() => { b.textContent = "Copy citation"; }, 2500);
};
let timer; addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(draw, 200); });
setYears(false); draw();
if (location.hash === "#notes") page(true);
