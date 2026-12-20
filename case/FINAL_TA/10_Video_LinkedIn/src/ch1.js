window.CH = window.CH || {};
CH.ch1 = {
  title: ['Does an ECG lead read the heart directly,', 'or only the difference between two stickers?'],
  sub: 'Typical: R wave 1 mV in Lead II, heart rate 75 BPM; amplitudes assumed, not measured',
  note: 'heartbeat shown 3\u00d7 slower; heart and triangle not to scale',
  events() {
    const ev = [];
    for (let k = 0; k < ECG.NBEAT; k++) ev.push({ t: ECG.tR(k), type: 'rpeak', k });
    return ev;
  },
  build(svg) {
    header(svg, this);
    const g = G(svg);
    const cx = 290;
    const X = (dx) => cx + dx;
    // ------------------------------------------------------------- torso (front view; patient's right is on the reader's left)
    const skinStroke = { stroke: C.ink, w: 2.4 };
    const arm = (s) => {
      const P = (dx, y) => [X(s * dx), y];
      const outer = [P(236, 585), P(240, 700), P(246, 820), P(252, 940), P(258, 1090)];
      const inner = [P(182, 1090), P(176, 940), P(170, 820), P(160, 735), P(150, 690)];
      path(g, M(P(205, 540)) + Ln(outer[0]) + spline(outer) + Ln(inner[0]) + spline(inner) + 'Z', { fill: C.skin, stroke: 'none' });
      path(g, M(outer[0]) + spline(outer), skinStroke);
      path(g, M(inner[0]) + spline(inner), skinStroke);
      // forearm crease and soft shading
      path(g, M(P(186, 760)) + spline([P(186, 760), P(196, 840), P(204, 930), P(212, 1020)]), { stroke: '#e0a97f', w: 1.4 });
    };
    arm(-1); arm(1);
    const rightHalf = [[56, 450], [58, 480], [112, 508], [170, 524], [214, 540], [236, 584]];
    const pts = (s, a) => a.map(([dx, y]) => [X(s * dx), y]);
    const sideR = [[150, 692], [148, 780], [140, 860], [132, 940], [130, 1090]];
    // torso fill
    const fillPath = M(pts(-1, [[56, 450]])[0]) + Ln(pts(1, [[56, 450]])[0]) + spline(pts(1, rightHalf)) + Ln(pts(1, sideR)[0]) + spline(pts(1, sideR)) + Ln(pts(-1, sideR.slice().reverse())[0]) + spline(pts(-1, sideR.slice().reverse())) + Ln(pts(-1, rightHalf.slice().reverse())[0]) + spline(pts(-1, rightHalf.slice().reverse())) + 'Z';
    path(g, fillPath, { fill: C.skin, stroke: 'none' });
    [1, -1].forEach((s) => {
      path(g, M(pts(s, rightHalf)[0]) + spline(pts(s, rightHalf)), skinStroke);
      path(g, M(pts(s, sideR)[0]) + spline(pts(s, sideR)), skinStroke);
      // clavicle, pectoral edge, nipple, rib hint
      path(g, M([X(s * 12), 522]) + spline([[X(s * 12), 522], [X(s * 60), 510], [X(s * 118), 516], [X(s * 168), 532]]), { stroke: '#d9a07c', w: 1.7 });
      path(g, M([X(s * 150), 650]) + spline([[X(s * 150), 650], [X(s * 128), 726], [X(s * 80), 752], [X(s * 18), 744]]), { stroke: '#d9a07c', w: 1.7 });
      circle(g, X(s * 84), 718, 5, { fill: '#e2a889', stroke: 'none' });
      path(g, M([X(s * 138), 790]) + spline([[X(s * 138), 790], [X(s * 110), 812], [X(s * 60), 820]]), { stroke: '#e5b28f', w: 1.2 });
      path(g, M([X(s * 134), 830]) + spline([[X(s * 134), 830], [X(s * 105), 852], [X(s * 55), 860]]), { stroke: '#e5b28f', w: 1.2 });
    });
    path(g, M([X(0), 516]) + spline([[X(0), 516], [X(0), 600], [X(0), 744]]), { stroke: '#e5b28f', w: 1.3 });
    path(g, M([X(-8), 924]) + 'C' + `${X(-6)},932 ${X(6)},932 ${X(8)},924`, { stroke: '#d9a07c', w: 1.8 });
    // cutaway window over the chest: ribs, sternum, heart
    const hx = X(26), hy = 722;
    const wid = 'win1';
    const cp = $('clipPath', { id: wid }, svg.querySelector('defs'));
    $('ellipse', { cx: X(8), cy: 726, rx: 118, ry: 132 }, cp);
    const win = G(g, { 'clip-path': `url(#${wid})` });
    rect(win, X(-130), 590, 260, 280, { fill: C.muscle, stroke: 'none' });
    for (let i = 0; i < 6; i++) {
      [1, -1].forEach((s) => {
        const y0 = 622 + i * 38;
        path(win, M([X(s * 8), y0]) + spline([[X(s * 8), y0], [X(s * 60), y0 - 8], [X(s * 110), y0 + 20], [X(s * 140), y0 + 58]]), { stroke: C.ink, w: 9 });
        path(win, M([X(s * 8), y0]) + spline([[X(s * 8), y0], [X(s * 60), y0 - 8], [X(s * 110), y0 + 20], [X(s * 140), y0 + 58]]), { stroke: C.bone, w: 6.2 });
      });
    }
    rect(win, X(-8), 600, 20, 190, { fill: C.bone, stroke: C.ink, w: 1.6, rx: 8 }); rect(win, X(-8), 600, 20, 190, { fill: 'url(#hBone)', stroke: 'none', rx: 8 });
    this._heartG = G(g);
    ellipse = $('ellipse', { cx: X(8), cy: 726, rx: 118, ry: 132, fill: 'none', stroke: C.ink, 'stroke-width': 2.4 }, g);
    // belt and trousers
    rect(g, X(-132), 1016, 264, 74, { fill: '#4a5568', stroke: C.ink, w: 2.4 });
    rect(g, X(-132), 1010, 264, 18, { fill: '#2b2727', stroke: C.ink, w: 2 });
    rect(g, X(-34), 1011, 26, 16, { fill: C.goldFill, stroke: C.ink, w: 1.6, rx: 2 }); rect(g, X(-28), 1015, 14, 8, { fill: 'none', stroke: C.ink, w: 1.3 });
    // dashed cut lines (like the reference cutaways)
    line(g, 18, 450, 640, 450, { stroke: '#9a9a9a', w: 1.5, dash: '5 5', cap: 'butt' });
    line(g, 18, 1090, 640, 1090, { stroke: '#9a9a9a', w: 1.5, dash: '5 5', cap: 'butt' });
    // wires: RA, LA, RL -> junction -> device
    const raP = [X(-102), 585], laP = [X(102), 585], rlP = [X(-86), 958], J = [X(8), 992];
    wire(g, [[raP[0] + 4, raP[1] + 26], [X(-118), 700], [X(-104), 860], [J[0] - 6, J[1] - 4]], C.RA);
    wire(g, [[laP[0] - 4, laP[1] + 26], [X(122), 720], [X(70), 880], [J[0] + 6, J[1] - 4]], C.LA);
    wire(g, [[rlP[0] + 6, rlP[1] + 24], [X(-60), 985], [J[0] - 2, J[1] - 2]], C.RL);
    path(g, M([J[0], J[1] - 2]) + spline([[J[0], J[1] - 2], [J[0] + 10, 1000], [X(34), 1000]]), { stroke: C.ink, w: 8 }); path(g, M([J[0], J[1] - 2]) + spline([[J[0], J[1] - 2], [J[0] + 10, 1000], [X(34), 1000]]), { stroke: '#555b63', w: 5 });
    electrodePad(g, raP[0], raP[1], C.RA); electrodePad(g, laP[0], laP[1], C.LA); electrodePad(g, rlP[0], rlP[1], C.RL);
    // device on the belt (patient's right side), small screen with the ECG trace
    const dv = G(g, { transform: `translate(${X(22)},996)` });
    rect(dv, 0, 0, 112, 76, { rx: 8, fill: '#dfe3e8', stroke: C.ink, w: 2.4 });
    rect(dv, 8, 8, 96, 44, { rx: 3, fill: '#0f141b', stroke: C.ink, w: 1.6 });
    path(dv, 'M12,30 L32,30 L36,26 L40,36 L44,13 L48,44 L52,30 L60,30 L64,26 L70,34 L76,30 L98,30', { stroke: '#2ee06a', w: 1.8 });
    T(dv, 'NORMAL', 14, 49, { size: 8.5, f: 'b', fill: '#2ee06a' }).setAttribute('class', 'fsans');
    tag(dv, 56, 66, 1.45);
    // lead markers on the wires (colour tags) and leader labels in the white band on the right
    leadTag(g, raP[0] - 2, raP[1] + 52, 'RA', C.RA, '#fff');
    leadTag(g, laP[0] + 2, laP[1] + 52, 'LA', C.LA, '#111');
    leadTag(g, rlP[0] - 40, rlP[1] + 4, 'RL', C.RL, '#fff');
    leader(g, X(22) + 112, 1034, 584, 1062, 'device', { color: C.ink, size: 21 });
    leader(g, hx + 44, hy - 40, 584, 640, 'heart', { color: C.ink, size: 21 });

    // ------------------------------------------------------------- Einthoven triangle (right column)
    const RA = [720, 570], LA = [1020, 570], LL = [870, 830];
    const CEN = [(RA[0] + LA[0] + LL[0]) / 3, (RA[1] + LA[1] + LL[1]) / 3];
    const mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const side = {
      I: { a: RA, b: LA, u: [1, 0], col: C.leadI }, II: { a: RA, b: LL, u: [0.5, 0.8660254], col: C.leadII }, III: { a: LA, b: LL, u: [-0.5, 0.8660254], col: C.leadIII },
    };
    path(g, `M${RA}L${LA}L${LL}Z`, { fill: '#fbf7ee', stroke: 'none' });
    this._tri = G(g);
    Object.values(side).forEach((s) => line(g, s.a[0], s.a[1], s.b[0], s.b[1], { stroke: C.ink, w: 2.4 }));
    // vertex discs
    circle(g, RA[0], RA[1], 13, { fill: C.RA, stroke: C.ink, w: 2 });
    circle(g, LA[0], LA[1], 13, { fill: C.LA, stroke: C.ink, w: 2 });
    circle(g, LL[0], LL[1], 13, { fill: '#fff', stroke: C.ink, w: 2, dash: '4 3' });
    T(g, 'RA', RA[0], RA[1] - 28, { size: 26, f: 'b', anchor: 'middle', fill: C.RA });
    T(g, 'LA', LA[0], LA[1] - 28, { size: 26, f: 'b', anchor: 'middle', fill: '#a07900' });
    T(g, 'LL', LL[0], LL[1] + 46, { size: 26, f: 'b', anchor: 'middle', fill: C.gray });
    T(g, 'not worn', LL[0], LL[1] + 70, { size: 18, f: 'i', anchor: 'middle', fill: C.gray });
    T(g, 'I', mid(RA, LA)[0], RA[1] - 34, { size: 27, f: 'bi', anchor: 'middle', fill: C.leadI });
    T(g, 'II', mid(RA, LL)[0] - 28, mid(RA, LL)[1] + 8, { size: 27, f: 'bi', anchor: 'end', fill: C.leadII });
    T(g, 'III', mid(LA, LL)[0] + 28, mid(LA, LL)[1] + 8, { size: 27, f: 'bi', anchor: 'start', fill: C.leadIII });
    this._hbeat = G(g);
    this._bars = {}; this._perp = {};
    ['I', 'II', 'III'].forEach((k) => {
      this._perp[k] = line(g, 0, 0, 0, 0, { stroke: '#8d8d8d', w: 1.3, dash: '4 4', cap: 'butt' });
    });
    ['I', 'II', 'III'].forEach((k) => {
      const m = mid(side[k].a, side[k].b);
      this._bars[k] = line(g, m[0], m[1], m[0], m[1], { stroke: side[k].col, w: 10, cap: 'round' });
    });
    this._varrow = G(g);
    leader(g, CEN[0] - 6, CEN[1] + 14, 700, 770, 'heart vector', { color: C.ink, size: 21, anchor: 'end' });
    T(g, 'Einthoven\'s triangle, front view', 870, 918, { size: 19, f: 'i', anchor: 'middle', fill: C.gray });
    // formula panel
    const rows = [['Lead I', ' = LA \u2212 RA', C.leadI], ['Lead II', ' = LL \u2212 RA', C.leadII], ['Lead III', ' = LL \u2212 LA', C.leadIII]];
    rows.forEach(([a, b, col], i) => {
      T(g, a, 742, 972 + i * 38, { size: 27, f: 'r', fill: col });
      T(g, b, 858, 972 + i * 38, { size: 27, f: 'r', fill: C.ink });
    });

    // ------------------------------------------------------------- insets (circles) with zoom lines
    const c1 = [270, 1252, 150], c2 = [792, 1252, 160];
    zoomLines(g, raP[0] - 6, raP[1] + 8, c1[0], c1[1], c1[2]);
    zoomLines(g, X(22) + 56, 1074, c2[0], c2[1], c2[2]);
    this._ions = [];
    inset(g, ...c1, (ig, x, y, r) => {
      // skin layers
      rect(ig, x - 170, y + 36, 340, 16, { fill: C.skinDark, stroke: C.ink, w: 1.4 });                      // epidermis
      rect(ig, x - 170, y + 52, 340, 58, { fill: C.muscle, stroke: C.ink, w: 1.4 });                        // dermis
      for (let i = 0; i < 16; i++) circle(ig, x - 150 + (i * 53) % 300, y + 66 + (i * 17) % 36, 2, { fill: '#d97a75', stroke: 'none' });
      rect(ig, x - 170, y + 110, 340, 50, { fill: C.fat, stroke: C.ink, w: 1.4 });                          // fat
      for (let i = 0; i < 7; i++) circle(ig, x - 140 + i * 48, y + 134, 14, { fill: C.fatPale, stroke: '#d9b98a', w: 1.2 });
      rect(ig, x - 170, y + 160, 340, 40, { fill: C.muscleBg, stroke: C.ink, w: 1.4 });                     // muscle
      rect(ig, x - 170, y + 160, 340, 40, { fill: 'url(#hMuscle)', stroke: 'none' });
      // gel, Ag/AgCl, foam, snap
      rect(ig, x - 68, y + 4, 136, 32, { fill: C.csf, stroke: C.ink, w: 1.4 });
      rect(ig, x - 94, y - 14, 38, 18, { fill: '#f8f4ea', stroke: C.ink, w: 1.6 }); rect(ig, x + 56, y - 14, 38, 18, { fill: '#f8f4ea', stroke: C.ink, w: 1.6 });
      rect(ig, x - 56, y - 14, 112, 18, { fill: '#f8f4ea', stroke: C.ink, w: 1.6 });
      rect(ig, x - 40, y - 6, 80, 12, { fill: '#aab2bb', stroke: C.ink, w: 1.4 });
      rect(ig, x - 40, y - 6, 80, 12, { fill: 'url(#hMetal)', stroke: 'none' });
      rect(ig, x - 12, y - 52, 24, 48, { fill: '#c9d0d8', stroke: C.ink, w: 1.8 });
      circle(ig, x, y - 64, 20, { fill: '#c9d0d8', stroke: C.ink, w: 1.8 });
      circle(ig, x, y - 64, 20, { fill: 'url(#hMetal)', stroke: 'none' });
      wire(ig, [[x + 14, y - 74], [x + 60, y - 100], [x + 120, y - 90], [x + 190, y - 120]], C.RA, 3.8);
      // ion dots in the gel and skin
      for (let i = 0; i < 9; i++) {
        const c = circle(ig, 0, 0, 3.4, { fill: C.blue, stroke: 'none' }); this._ions.push({ c, i, x, y });
      }
      this._eflow = [];
      for (let i = 0; i < 4; i++) { const c = circle(ig, 0, 0, 3.4, { fill: C.ink, stroke: 'none' }); this._eflow.push({ c, i, x, y }); }
    });
    leader(g, c1[0] - 14, c1[1] - 40, 112, 1196, 'snap', { color: C.ink, size: 21, anchor: 'end' });
    leader(g, c1[0] - 52, c1[1] + 20, 112, 1262, 'gel', { color: C.ink, size: 21, anchor: 'end' });
    leader(g, c1[0] - 100, c1[1] + 78, 112, 1328, 'skin', { color: C.ink, size: 21, anchor: 'end' });
    T(g, 'an electrode, cut across', c1[0], 1436, { size: 18.5, f: 'i', anchor: 'middle', fill: C.gray });
    // right inset: AD8232 subtraction
    this._amp = {};
    inset(g, ...c2, (ig, x, y, r) => {
      const gx = x - 14;
      path(ig, `M${gx - 34},${y - 46} L${gx - 34},${y + 46} L${gx + 40},${y} Z`, { fill: '#eef2fb', w: 2.6 });
      T(ig, '+', gx - 26, y - 20, { size: 22, f: 'b', anchor: 'middle' }); T(ig, '\u2212', gx - 26, y + 31, { size: 22, f: 'b', anchor: 'middle' });
      T(ig, 'AD8232', gx - 4, y + 6, { size: 11.5, f: 'b', anchor: 'middle' }).setAttribute('class', 'fsans');
      this._amp = { x, y, gx, la: path(ig, 'M0,0', { stroke: '#d9a400', w: 2.6 }), ra: path(ig, 'M0,0', { stroke: C.RA, w: 2.6 }), out: path(ig, 'M0,0', { stroke: C.leadI, w: 3 }) };
      line(ig, gx - 52, y - 34, gx - 34, y - 20, { w: 2 }); line(ig, gx - 52, y + 31, gx - 34, y + 31, { w: 2 });
      line(ig, gx + 4, y + 23, gx + 4, y + 104, { w: 2, stroke: C.RL }); T(ig, 'RL', gx + 14, y + 106, { size: 17, f: 'b', fill: C.RL });
      arrow(ig, gx + 4, y + 62, gx + 4, y + 90, { stroke: C.RL, w: 2, head: 9 });
      T(ig, 'LA', x - 98, y - 80, { size: 17, f: 'b', fill: '#a07900', anchor: 'middle' }); T(ig, 'RA', x - 98, y + 76, { size: 17, f: 'b', fill: C.RA, anchor: 'middle' });
      T(ig, 'out', gx + 86, y - 40, { size: 17, f: 'i', fill: C.leadI, anchor: 'middle' });
    });
    T(g, 'inside the AD8232; noise drawn larger', c2[0], 1436, { size: 18.5, f: 'i', anchor: 'middle', fill: C.gray });
    leader(g, c2[0] + 100, c2[1] - 6, 946, 1188, 'heart only', { color: C.ink, size: 21, anchor: 'start' });
    leader(g, c2[0] - 106, c2[1] - 52, 636, 1166, 'same noise on both', { color: C.ink, size: 21, anchor: 'end' });
    this._c1 = c1; this._c2 = c2;

    // ------------------------------------------------------------- graph
    const gr = new Graph(g, { x: 130, y: 1490, w: 870, h: 150, tmax: 16, ymin: -0.45, ymax: 1.1 });
    gr.axes({ ylabel: 'mV' });
    gr.hline(1, { label: '1', stroke: '#cfcfcf' }); gr.hline(0, { label: '0', stroke: '#cfcfcf' });
    const sig = (key) => (t) => { if (t < ECG.T0 || ECG.at(t).k >= ECG.NBEAT) return 0; return ECG.leads(ECG.at(t).h)[key]; };
    gr.curve(sig('III'), { stroke: C.leadIII, w: 2.2, n: 1600 });
    gr.curve(sig('I'), { stroke: C.leadI, w: 3.2, n: 1600 });
    gr.curve(sig('II'), { stroke: C.leadII, w: 2.2, n: 1600 });
    T(g, 'Lead II', 152, 1512, { size: 19, f: 'i', fill: C.leadII });
    T(g, 'Lead I', 232, 1512, { size: 19, f: 'i', fill: C.leadI }); T(g, 'Lead III', 300, 1512, { size: 19, f: 'i', fill: C.leadIII });
    // RR bracket between beat 3 and 4
    const a = gr.X(ECG.tR(2)), b = gr.X(ECG.tR(3)), yb = 1476;
    line(g, a, yb, b, yb, { w: 1.5 }); line(g, a, yb - 6, a, yb + 6, { w: 1.5 }); line(g, b, yb - 6, b, yb + 6, { w: 1.5 });
    T(g, 'RR 0.80 s, so 60 \u00f7 0.80 = 75 BPM', (a + b) / 2, yb - 10, { size: 18, f: 'i', anchor: 'middle', fill: C.ink });
    gr.cursor({ dots: [C.leadII, C.leadI, C.leadIII] });
    this._gr = gr;
    // ------------------------------------------------------------- equation + footer
    this._eq = RT2(g, [
      { t: 'Lead I ' }, { t: '0.00', f: 'b' }, { t: ' + Lead III ' }, { t: '0.00', f: 'b' }, { t: ' =', dx: 2 }, { t: ' Lead II ', dx: 4 }, { t: '0.00 mV', f: 'b', fill: C.leadII },
    ], 540, 1706, { size: 35.83 });
    footer(g, 1748, [{ t: 'ARMOR records ', f: 'i' }, { t: 'Lead I', f: 'bi', fill: C.leadI }, { t: ' only (LA minus RA); II and III follow, read here at each R peak', f: 'i' }]);

    // ------------------------------------------------------------- per-frame update
    const self = this;
    let snap = [0, 0, 0];
    return {
      update(t) {
        const s = ECG.at(t); const inBeats = t >= ECG.T0 && s.k < ECG.NBEAT;
        const h = inBeats ? s.h : [0, 0];
        const L = ECG.leads(h);
        // R-peak snapshot (hold)
        let kk = -1; for (let k = 0; k < ECG.NBEAT; k++) if (t >= ECG.tR(k)) kk = k;
        if (kk >= 0) { const hh = ECG.vec(0.376, kk); const l = ECG.leads(hh); snap = [l.I, l.III, l.II]; } else snap = [L.I, L.III, L.II];
        const sp = self._eq.spans;
        const r1 = Math.round(snap[0] * 100) / 100, r3 = Math.round(snap[1] * 100) / 100;
        sp[1].textContent = fmt(r1, 2); sp[3].textContent = fmt(r3, 2); sp[6].textContent = fmt(r1 + r3, 2) + ' mV';
        // triangle: vector, bars, perpendiculars
        const SC = 88;
        const tip = [CEN[0] + h[0] * SC, CEN[1] + h[1] * SC];
        ['I', 'II', 'III'].forEach((k) => {
          const sd = side[k], m = mid(sd.a, sd.b), v = L[k] * SC;
          const f = [m[0] + sd.u[0] * v, m[1] + sd.u[1] * v];
          set(self._bars[k], { x2: f[0], y2: f[1] });
          set(self._perp[k], { x1: tip[0], y1: tip[1], x2: f[0], y2: f[1] });
        });
        // heart pulse + vector arrow
        const mag = Math.hypot(h[0], h[1]);
        self._hbeat.innerHTML = '';
        const pulse = 1 + 0.10 * gauss(s.phase, 0.38, 0.03) * (inBeats ? 1 : 0) + 0.04 * gauss(s.phase, 0.6, 0.05) * (inBeats ? 1 : 0);
        heartShape(self._hbeat, CEN[0], CEN[1] + 4, 0.46 * pulse);
        self._varrow.innerHTML = '';
        if (mag > 0.02) arrow(self._varrow, CEN[0], CEN[1], tip[0], tip[1], { stroke: '#2b2523', w: 4.4, head: 17 });
        circle(self._varrow, CEN[0], CEN[1], 4.5, { fill: '#2b2523', stroke: 'none' });
        // torso heart
        self._heartG.innerHTML = '';
        heartShape(self._heartG, hx, hy, 0.95 * pulse);
        // graph cursor
        const tt = clamp(t, 0, 16);
        self._gr.setCursor(tt, [L.II, L.I, L.III]);
        // ions in the electrode inset: drift toward the pad with the cardiac drive
        const drive = clamp(0.25 + 1.4 * mag, 0, 1);
        self._ions.forEach((o) => {
          const ph = ((t * 0.9 * (0.4 + drive) + o.i / 9) % 1);
          const px = o.x - 46 + ((o.i * 37) % 92);
          const py = o.y + 130 - ph * 150;
          set(o.c, { cx: px, cy: py, opacity: clamp(Math.min(ph * 5, (1 - ph) * 5)) * (0.35 + 0.65 * drive) });
        });
        self._eflow.forEach((o) => {
          const ph = ((t * 0.9 * (0.4 + drive) + o.i / 4) % 1);
          const px = o.x + 14 + ph * 130, py = o.y - 74 - 46 * smooth(ph) - ph * 24 * 0;
          set(o.c, { cx: px, cy: py - 20 * Math.sin(ph * 2.2), opacity: clamp(Math.min(ph * 6, (1 - ph) * 6)) * (0.35 + 0.65 * drive) });
        });
        // amplifier inset traces: scrolling window of 2.4 video seconds
        const A = self._amp, win = 2.4, npts = 70;
        const f = (tau, which) => {
          const ss = ECG.at(tau); const v = (tau >= ECG.T0 && ss.k < ECG.NBEAT) ? ECG.leads(ss.h).I : 0;
          const hum = 0.55 * Math.sin(2 * Math.PI * 3.2 * tau);
          return which === 'la' ? 0.5 * v + hum : which === 'ra' ? -0.5 * v + hum : v;
        };
        const mk = (which, x0, w, yc, sc) => { const p = []; for (let i = 0; i <= npts; i++) { const tau = t - win + (i / npts) * win; p.push([x0 + (i / npts) * w, yc - f(tau, which) * sc]); } return poly(p); };
        set(A.la, { d: mk('la', A.gx - 132, 80, A.y - 56, 26) });
        set(A.ra, { d: mk('ra', A.gx - 132, 80, A.y + 38, 26) });
        set(A.out, { d: mk('out', A.gx + 52, 92, A.y, 34) });
      },
    };
  },
};
