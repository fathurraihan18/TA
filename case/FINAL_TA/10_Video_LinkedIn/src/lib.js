// Shared drawing helpers for the ARMOR educational video (reference style: flat colours, thin ink, Computer Modern text).
const NS = 'http://www.w3.org/2000/svg';
const W = 1080, H = 1920;
const C = {
  ink: '#1d1b1c', inkSoft: '#49484b', gray: '#5b5856', grayLight: '#9a9a9a', navy: '#15204f',
  blue: '#1f5fd0', blueMid: '#4a6fb5', blueLight: '#c4d4fc', csf: '#d9e6ff', fluid: '#a8c4f0',
  red: '#d02b2e', redLabel: '#c4373b', gold: '#a97a0c', goldFill: '#f2ce69',
  skin: '#f4cca4', skinDark: '#ecbc94', muscle: '#f4ac9c', muscleBg: '#f1d4c6', fat: '#fce4bc', fatPale: '#fcf0dc',
  bone: '#f1e5cb', boneDark: '#ccbeaa', hatch: '#8b7b5d', cord: '#f1d0cc', band: '#ecedf3', green: '#2e7d32',
  RA: '#c62828', LA: '#f2b705', RL: '#2e7d32', leadI: '#1f5fd0', leadII: '#d02b2e', leadIII: '#a97a0c',
};
const $ = (tag, attrs = {}, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
};
const G = (parent, attrs = {}) => $('g', attrs, parent);
const set = (e, attrs) => { for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (t) => { t = clamp(t); return t * t * (3 - 2 * t); };
const ease = (t) => { t = clamp(t); return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
const seg = (t, a, b) => clamp((t - a) / (b - a));
const gauss = (x, mu, sg) => Math.exp(-0.5 * ((x - mu) / sg) ** 2);
const fmt = (v, d = 0) => { const s = Math.abs(v).toFixed(d); return (v < 0 && +s !== 0 ? '\u2212' : '') + s; };
const thou = (n) => { const s = String(Math.round(n)); return s.length > 4 ? s.slice(0, s.length - 3) + '\u2009' + s.slice(-3) : s; };

// text: f = r|i|b|bi, size px, anchor start|middle|end
function T(parent, str, x, y, o = {}) {
  const t = $('text', {
    x, y, 'font-size': o.size || 21, 'text-anchor': o.anchor || 'start', fill: o.fill || C.ink,
    class: 'f' + (o.f || 'r'),
  }, parent);
  if (o.rot) t.setAttribute('transform', `rotate(${o.rot} ${x} ${y})`);
  if (o.halo) { t.setAttribute('stroke', '#fff'); t.setAttribute('stroke-width', 7); t.setAttribute('stroke-linejoin', 'round'); t.setAttribute('paint-order', 'stroke'); }
  t.textContent = str;
  return t;
}
// rich text: array of {t, f, fill, id}; returns {el, spans}
function RT(parent, segs, x, y, o = {}) {
  const t = $('text', { x, y, 'font-size': o.size || 36, 'text-anchor': o.anchor || 'middle', fill: o.fill || C.ink, class: 'fr' }, parent);
  const spans = segs.map((s) => {
    const sp = $('tspan', { class: 'f' + (s.f || 'r'), fill: s.fill || o.fill || C.ink }, t);
    sp.textContent = s.t;
    return sp;
  });
  return { el: t, spans };
}
function line(parent, x1, y1, x2, y2, o = {}) {
  return $('line', { x1, y1, x2, y2, stroke: o.stroke || C.ink, 'stroke-width': o.w || 1.6, 'stroke-linecap': o.cap || 'round', ...(o.dash ? { 'stroke-dasharray': o.dash } : {}) }, parent);
}
function path(parent, d, o = {}) {
  return $('path', { d, fill: o.fill || 'none', stroke: o.stroke === undefined ? C.ink : o.stroke, 'stroke-width': o.w === undefined ? 2 : o.w, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', ...(o.dash ? { 'stroke-dasharray': o.dash } : {}), ...(o.extra || {}) }, parent);
}
function rect(parent, x, y, w, h, o = {}) {
  return $('rect', { x, y, width: w, height: h, rx: o.rx || 0, fill: o.fill || 'none', stroke: o.stroke === undefined ? C.ink : o.stroke, 'stroke-width': o.w === undefined ? 2 : o.w, ...(o.dash ? { 'stroke-dasharray': o.dash } : {}) }, parent);
}
function circle(parent, cx, cy, r, o = {}) {
  return $('circle', { cx, cy, r, fill: o.fill || 'none', stroke: o.stroke === undefined ? C.ink : o.stroke, 'stroke-width': o.w === undefined ? 2 : o.w, ...(o.dash ? { 'stroke-dasharray': o.dash } : {}) }, parent);
}
function arrow(parent, x1, y1, x2, y2, o = {}) {
  const g = G(parent);
  const a = Math.atan2(y2 - y1, x2 - x1), hl = o.head || 14, hw = o.hw || 0.42;
  const bx = x2 - Math.cos(a) * hl * 0.8, by = y2 - Math.sin(a) * hl * 0.8;
  line(g, x1, y1, bx, by, { stroke: o.stroke || C.ink, w: o.w || 2.4, cap: 'butt' });
  $('path', { d: `M${x2},${y2} L${x2 - hl * Math.cos(a - hw)},${y2 - hl * Math.sin(a - hw)} L${x2 - hl * 0.7 * Math.cos(a)},${y2 - hl * 0.7 * Math.sin(a)} L${x2 - hl * Math.cos(a + hw)},${y2 - hl * Math.sin(a + hw)} Z`, fill: o.stroke || C.ink }, g);
  return g;
}
// leader: dot on the object at (ox,oy), straight line to (lx,ly), label next to the end
function leader(parent, ox, oy, lx, ly, label, o = {}) {
  const g = G(parent);
  const col = o.color || C.ink;
  line(g, ox, oy, lx, ly, { stroke: o.line || col, w: o.w || 1.3 });
  circle(g, ox, oy, 2.8, { fill: o.line || col, stroke: 'none' });
  const side = o.anchor || (lx >= ox ? 'start' : 'end');
  const t = T(g, label, lx + (side === 'start' ? 5 : -5), ly + (o.dy === undefined ? 6.5 : o.dy), { size: o.size || 21, anchor: side, fill: o.textFill || col, f: o.f || 'r' });
  return g;
}
// pattern defs
let _uid = 0;
const uid = (p) => p + (++_uid);
function defs(svg) {
  const d = $('defs', {}, svg);
  const hp = (id, stroke, gap, w, rot) => {
    const p = $('pattern', { id, width: gap, height: gap, patternUnits: 'userSpaceOnUse', patternTransform: `rotate(${rot})` }, d);
    $('line', { x1: 0, y1: 0, x2: 0, y2: gap, stroke, 'stroke-width': w }, p);
  };
  hp('hBone', '#9a8a68', 8, 1.1, 45);
  hp('hBone2', '#9a8a68', 8, 1.1, -45);
  hp('hMetal', '#7d8794', 5, 1.0, 45);
  hp('hMuscle', '#d98d7d', 7, 1.0, 30);
  hp('hGray', '#9a9a9a', 8, 1.0, 45);
  const lg = $('linearGradient', { id: 'bgGradPx', gradientUnits: 'userSpaceOnUse', x1: 0, y1: 0, x2: 0, y2: 540 }, d);
  [[0, 230], [60, 231], [120, 235], [200, 238], [300, 244], [400, 249], [500, 251], [540, 255]].forEach(([y, v]) => $('stop', { offset: y / 540, 'stop-color': `rgb(${v},${v},${v})` }, lg));
  return d;
}
function inset(parent, cx, cy, r, drawFn, o = {}) {
  const id = uid('clip');
  const d = parent.ownerSVGElement.querySelector('defs');
  const cp = $('clipPath', { id }, d);
  circle(cp, cx, cy, r, { stroke: 'none', fill: '#000' });
  const g = G(parent);
  circle(g, cx, cy, r, { fill: o.bg || '#fff', stroke: 'none' });
  const inner = G(g, { 'clip-path': `url(#${id})` });
  drawFn(inner, cx, cy, r);
  circle(g, cx, cy, r, { stroke: C.ink, w: 2.4 });
  return { g, inner };
}
// dashed zoom lines from a source point (sx,sy) to tangents of circle (cx,cy,r)
function zoomLines(parent, sx, sy, cx, cy, r, o = {}) {
  const dx = sx - cx, dy = sy - cy, d = Math.hypot(dx, dy), phi = Math.atan2(dy, dx), al = Math.acos(clamp(r / d, 0, 1));
  [-1, 1].forEach((k) => {
    const a = phi + k * al;
    line(parent, sx, sy, cx + r * Math.cos(a), cy + r * Math.sin(a), { stroke: o.stroke || '#a2a2a2', w: 1.5, dash: o.dash || '7 6', cap: 'butt' });
  });
}
// ------------------------------------------------------------------ graph widget
class Graph {
  constructor(parent, o) {
    Object.assign(this, { tmax: 16, ymin: 0, ymax: 1, ...o });
    this.g = G(parent);
    this.under = G(this.g); this.mid = G(this.g); this.over = G(this.g);
  }
  X(t) { return this.x + (t / this.tmax) * this.w; }
  Y(v) { return this.y + this.h - ((v - this.ymin) / (this.ymax - this.ymin)) * this.h; }
  axes(o = {}) {
    const { x, y, w, h } = this;
    line(this.over, x, y - 8, x, y + h, { w: 2.2, cap: 'butt' });
    line(this.over, x - 1, y + h, x + w, y + h, { w: 2.2, cap: 'butt' });
    if (o.top) line(this.over, x, y - 8, x + w, y - 8, { w: 1.6, cap: 'butt' });
    for (let k = 0; k <= 16; k += (o.tick || 4)) {
      const tx = this.X(k * this.tmax / 16);
      line(this.over, tx, y + h, tx, y + h + 7, { w: 1.6, cap: 'butt' });
    }
    T(this.over, '0', x, y + h + 23, { size: 17, f: 'i', anchor: 'middle', fill: C.gray });
    T(this.over, `${this.tmax} s`, x + w, y + h + 23, { size: 17, f: 'i', anchor: 'middle', fill: C.gray });
    if (o.ylabel) T(this.over, o.ylabel, x - 8, y - 14, { size: 17, f: 'i', fill: C.gray });
  }
  band(t0, t1, fill = C.band, ytop, ybot) {
    return rect(this.under, this.X(t0), ytop === undefined ? this.y - 6 : this.Y(ytop), this.X(t1) - this.X(t0), (ybot === undefined ? this.y + this.h : this.Y(ybot)) - (ytop === undefined ? this.y - 6 : this.Y(ytop)), { fill, stroke: 'none' });
  }
  hline(v, o = {}) {
    line(this.under, this.x, this.Y(v), this.x + this.w, this.Y(v), { stroke: o.stroke || '#d9a5a1', w: 1.4, dash: '6 5', cap: 'butt' });
    if (o.label) T(this.over, o.label, this.x - 10, this.Y(v) + 6, { size: 17, f: 'i', anchor: 'end', fill: o.fill || C.gray });
  }
  curve(fn, o = {}) {
    const n = o.n || 600, pts = [];
    for (let i = 0; i <= n; i++) { const t = (i / n) * this.tmax; pts.push([this.X(t), this.Y(fn(t))]); }
    return path(this.mid, 'M' + pts.map((p) => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join('L'), { stroke: o.stroke || C.ink, w: o.w || 2.2, extra: o.extra });
  }
  cursor(o = {}) {
    const vl = line(this.over, 0, 0, 0, 0, { stroke: '#6b6b6b', w: 1.3, dash: '4 4', cap: 'butt' });
    const dots = (o.dots || [C.ink]).map((fill) => {
      const g = G(this.over);
      circle(g, 0, 0, 9, { fill: '#fff', stroke: 'none' });
      circle(g, 0, 0, 6.2, { fill, stroke: 'none' });
      return g;
    });
    this._cur = { vl, dots };
    return this._cur;
  }
  setCursor(t, vals) {
    const c = this._cur, x = this.X(t);
    const ys = vals.map((v) => this.Y(v));
    c.dots.forEach((d, i) => d.setAttribute('transform', `translate(${x},${ys[i]})`));
    set(c.vl, { x1: x, x2: x, y1: Math.min(...ys), y2: this.y + this.h });
  }
}
// ------------------------------------------------------------------ page header (title / subtitle / brand row) and footer
function logo(parent, cx, cy, r) {
  const g = G(parent);
  circle(g, cx, cy, r, { fill: C.navy, stroke: 'none' });
  circle(g, cx, cy, r - 3.2, { fill: 'none', stroke: '#6f86d8', w: 1.4 });
  const k = r / 19;
  path(g, `M${cx - 13 * k},${cy + 1 * k} L${cx - 6 * k},${cy + 1 * k} L${cx - 3.5 * k},${cy - 9 * k} L${cx + 1 * k},${cy + 10 * k} L${cx + 4 * k},${cy - 3 * k} L${cx + 6 * k},${cy + 1 * k} L${cx + 13 * k},${cy + 1 * k}`, { stroke: '#fff', w: 2 * k });
  return g;
}
// tiny embedded tag, like the reference's small brand stickers on objects
function tag(parent, cx, cy, s = 1, rot = 0) {
  const g = G(parent, { transform: `translate(${cx},${cy}) rotate(${rot}) scale(${s})` });
  rect(g, -17, -5.5, 34, 11, { rx: 2.5, fill: '#fff', stroke: C.ink, w: 0.9 });
  circle(g, -11, 0, 3.4, { fill: C.navy, stroke: 'none' });
  T(g, 'ARMOR', -6, 2.6, { size: 6.2, f: 'b', fill: C.navy });
  return g;
}
function header(svg, c) {
  const g = G(svg);
  rect(g, 0, 0, W, H, { fill: '#fff', stroke: 'none' });
  rect(g, 0, 0, W, 700, { fill: 'url(#bgGradPx)', stroke: 'none' });
  const t1 = T(g, c.title[0], 540, 222, { size: 50.3, anchor: 'middle', fill: '#0b090a' });
  const t2 = T(g, c.title[1], 540, 282, { size: 50.3, anchor: 'middle', fill: '#0b090a' });
  T(g, c.sub, 540, 330, { size: 24.3, anchor: 'middle', fill: '#5d5855' });
  logo(g, 77, 398, 19);
  T(g, 'ARMOR', 102, 407, { size: 27, f: 'b', fill: C.navy, anchor: 'start' }).setAttribute('class', 'fsans');
  T(g, c.note, 1022, 405, { size: 20.8, f: 'i', anchor: 'end', fill: '#5c595d' });
  return g;
}
function footer(svg, y, segs, size = 22) {
  return RT2(svg, segs, 540, y, { size, fill: '#5a5045' });
}
function setLoadedFonts() { return document.fonts.ready; }

// ---- extra helpers -------------------------------------------------------------------------------
// Catmull-Rom spline through points -> "C" commands (no leading M)
function spline(pts, tension = 0.5) {
  let d = '';
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    const c1 = [p1[0] + (p2[0] - p0[0]) * tension / 3 * 2 / 2, p1[1] + (p2[1] - p0[1]) * tension / 3 * 2 / 2];
    const c2 = [p2[0] - (p3[0] - p1[0]) * tension / 3 * 2 / 2, p2[1] - (p3[1] - p1[1]) * tension / 3 * 2 / 2];
    d += `C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d;
}
const M = (p) => `M${p[0].toFixed(1)},${p[1].toFixed(1)}`;
const Ln = (p) => `L${p[0].toFixed(1)},${p[1].toFixed(1)}`;
const poly = (pts) => 'M' + pts.map((p) => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join('L');
// equation text with optional extra gaps (dx before a segment)
function RT2(parent, segs, x, y, o = {}) {
  const t = $('text', { x, y, 'font-size': o.size || 36, 'text-anchor': o.anchor || 'middle', fill: o.fill || C.ink, class: 'fr' }, parent);
  const spans = segs.map((s) => {
    const sp = $('tspan', { class: 'f' + (s.f || 'r'), fill: s.fill || o.fill || C.ink }, t);
    if (s.dx) sp.setAttribute('dx', s.dx);
    if (s.dy) sp.setAttribute('dy', s.dy);
    if (s.fs) sp.setAttribute('font-size', s.fs);
    sp.textContent = s.t;
    return sp;
  });
  return { el: t, spans };
}
function heartShape(parent, x, y, s = 1, rot = -25) {
  const g = G(parent, { transform: `translate(${x},${y}) rotate(${rot}) scale(${s})` });
  path(g, 'M-14,-46 C-18,-72 -34,-80 -30,-96', { stroke: C.ink, w: 14 / s * 0.5, fill: 'none' });
  path(g, 'M-14,-46 C-18,-72 -34,-80 -30,-96', { stroke: '#b9c8ee', w: 10 / s * 0.5, fill: 'none' });
  path(g, 'M12,-46 C16,-78 40,-84 52,-68', { stroke: C.ink, w: 16 / s * 0.5, fill: 'none' });
  path(g, 'M12,-46 C16,-78 40,-84 52,-68', { stroke: '#f08c84', w: 12 / s * 0.5, fill: 'none' });
  path(g, 'M0,-40 C-10,-64 -48,-62 -52,-26 C-56,8 -26,38 2,62 C30,40 58,12 52,-24 C48,-60 10,-64 0,-40 Z', { fill: '#f4a6a0', w: 2.4 / s * 0.7 });
  path(g, 'M-12,-36 C-24,-20 -30,2 -22,22', { stroke: '#fbd0cb', w: 3 / s * 0.7 });
  path(g, 'M2,-38 C8,-10 12,20 6,50', { stroke: '#d97a75', w: 1.6 / s * 0.7 });
  return g;
}
function electrodePad(parent, x, y, col, o = {}) {
  const g = G(parent, { transform: `translate(${x},${y})` });
  circle(g, 0, 0, 29, { fill: '#f8f4ea', stroke: C.ink, w: 1.8 });
  circle(g, 0, 0, 19, { fill: '#ffffff', stroke: '#b9b2a2', w: 1 });
  circle(g, 0, 0, 10, { fill: col, stroke: C.ink, w: 1.6 });
  circle(g, -3, -3, 2.6, { fill: 'rgba(255,255,255,.55)', stroke: 'none' });
  return g;
}
function wire(parent, pts, col, w = 3.4) {
  const d = M(pts[0]) + spline(pts);
  path(parent, d, { stroke: C.ink, w: w + 2.4 });
  path(parent, d, { stroke: col, w });
}

function leadTag(parent, x, y, label, fill, tc) {
  const g = G(parent, { transform: `translate(${x},${y})` });
  rect(g, -20, -12, 40, 24, { rx: 6, fill, stroke: C.ink, w: 1.8 });
  T(g, label, 0, 6, { size: 15.5, f: 'b', anchor: 'middle', fill: tc }).setAttribute('class', 'fsans');
  return g;
}
