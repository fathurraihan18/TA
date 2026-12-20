window.CH = window.CH || {};
(() => {
  const K = 15, FLIPNEED = 6;
  const PURP = '#6a3d9a';
  // ---------------------------------------------------------- synthetic rhythm (real seconds). Normal, then frequent early beats.
  const ONSET = 37.5, BEATS = [];
  { let r = 0.6, j = 0, ji = 0;
    const patt = [0.78, 0.50, 1.10, 0.82, 0.48, 1.14, 0.80, 0.86, 0.52, 1.08];
    let prevRR = 0.8;
    while (r < 100) {
      BEATS.push({ r, pvc: prevRR < 0.6 });
      const rr = r < ONSET ? 0.80 + 0.018 * Math.sin(j * 1.7) + 0.01 * Math.sin(j * 0.6) : patt[ji++ % patt.length];
      prevRR = rr; r += rr; j++;
    } }
  const gs = (x, m, s) => Math.exp(-0.5 * ((x - m) / s) ** 2);
  function ecgAt(tau) {                               // mV
    let v = 0;
    for (const b of BEATS) {
      const d = tau - b.r; if (d < -0.5 || d > 0.9) continue;
      if (!b.pvc) v += 0.12 * gs(d, -0.2, 0.025) - 0.1 * gs(d, -0.026, 0.009) + 1.0 * gs(d, 0, 0.0105) - 0.25 * gs(d, 0.026, 0.01) + 0.30 * gs(d, 0.22, 0.046);
      else v += 1.25 * gs(d, 0.02, 0.034) - 0.45 * gs(d, 0.30, 0.06);
    }
    return v;
  }
  const fsh = (x) => Math.exp(-0.5 * ((x - 0.17) / 0.07) ** 2) + 0.38 * Math.exp(-0.5 * ((x - 0.42) / 0.12) ** 2);
  function ppgAt(tau) {
    let v = 0;
    for (const b of BEATS) { const d = tau - b.r - 0.22; if (d < -0.1 || d > 1.2) continue; v += (b.pvc ? 0.55 : 1) * fsh(Math.max(d, 0)) * (d < 0 ? gs(d, 0, 0.04) : 1) / 1.06; }
    return v;
  }
  // window features
  const FEAT = [];
  for (let k = 1; k <= K; k++) {
    const lo = 5 * k - 5, hi = 5 * k + 5;
    const bs = BEATS.filter((b) => b.r > lo && b.r <= hi);
    const rr = []; for (let i = 1; i < bs.length; i++) rr.push(bs[i].r - bs[i - 1].r);
    const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length, sd = (a) => { const m = mean(a); return Math.sqrt(mean(a.map((x) => (x - m) ** 2))); };
    const ramp = bs.map((b, i) => (b.pvc ? 1.36 : 1.0) + 0.02 * Math.sin(i * 2.3 + k));
    const qw = bs.map((b, i) => (b.pvc ? 142 : 92) + 1.5 * Math.sin(i * 1.7 + k));
    const st = bs.map((b, i) => (b.pvc ? -0.11 : 0.03) + 0.004 * Math.sin(i + k));
    const dd = []; for (let i = 1; i < rr.length; i++) dd.push((rr[i] - rr[i - 1]) * 1000);
    const cv = sd(rr) / mean(rr);
    const f = { k, meanRR: mean(rr), sdRR: sd(rr), cv, ramp: mean(ramp), qw: mean(qw), qws: sd(qw), st: mean(st), sts: sd(st), bpm: 60 / mean(rr), rmssd: Math.sqrt(mean(dd.map((x) => x * x))) };
    f.p = clamp(1 / (1 + Math.exp(-(cv - 0.10) / 0.03)) + 0.03 * Math.sin(k * 2.1), 0.02, 0.98);
    f.lab = f.p >= 0.45 ? 1 : 0;
    FEAT.push(f);
  }
  const VOTE = [];                                     // vote after window k
  FEAT.forEach((f, i) => { const from = Math.max(0, i - 10), cnt = i - from + 1; let s = 0; for (let j = from; j <= i; j++) s += FEAT[j].lab; VOTE.push({ sum: s, cnt, lab: s > cnt / 2 ? 1 : 0 }); });
  const FLIPK = VOTE.findIndex((v) => v.lab === 1) + 1;
  // illustrative tree: [feature index, threshold text, predicate]
  const NAMES = ['cv_rr', 'r_amp', 'qrs_w', 'qrs_w sd', 'st', 'st sd', 'bpm_ppg', 'rmssd_ppg'];
  const fv = (f) => [f.cv, f.ramp, f.qw, f.qws, f.st, f.sts, f.bpm, f.rmssd];
  const TREE = [
    { n: 'cv_rr', th: '0.10', ok: (f) => f.cv <= 0.10 },
    { n: 'rmssd_ppg', th: '40', ok: (f) => f.rmssd <= 40 }, { n: 'rmssd_ppg', th: '60', ok: (f) => f.rmssd <= 60 },
    { n: 'qrs_w sd', th: '8', ok: (f) => f.qws <= 8 }, { n: 'bpm_ppg', th: '105', ok: (f) => f.bpm <= 105 },
    { n: 'qrs_w', th: '105', ok: (f) => f.qw <= 105 }, { n: 'r_amp', th: '1.2', ok: (f) => f.ramp <= 1.2 },
  ];
  const LEAF = [-0.42, 0.10, -0.30, 0.25, 0.12, 0.38, 0.30, 0.55];
  function treePath(f) {                                 // indices: nodes 0..6, leaf 0..7
    const n0 = TREE[0].ok(f) ? 1 : 2; const n1 = TREE[n0].ok(f) ? n0 * 2 + 1 : n0 * 2 + 2;
    const leaf = (n1 - 3) * 2 + (TREE[n1].ok(f) ? 0 : 1);
    return { nodes: [0, n0, n1], leaf };
  }

  CH.ch3 = {
    title: ['Does the ESP32 look at the whole wave,', 'or only eight numbers from each window?'],
    sub: 'Typical: window 10 s, step 5 s; 60 trees of depth 3; threshold 0.45; vote of 11 windows',
    note: 'windows shown 5\u00d7 faster; rhythm and numbers drawn for illustration',
    events() {
      const ev = [];
      FEAT.forEach((f, i) => {
        ev.push({ t: f.k, type: 'window', k: f.k });
        ev.push({ t: f.k + 0.06, type: 'sweep', k: f.k });
        ev.push({ t: f.k + 0.42, type: 'prob', k: f.k, p: f.p });
        ev.push({ t: f.k + 0.70, type: 'vote', k: f.k, lab: f.lab, flip: f.k === FLIPK });
      });
      BEATS.forEach((b) => { const tt = (b.r - 5) / 5; if (tt > 0.05 && tt < 15.9) ev.push({ t: tt, type: 'rpeak5', pvc: b.pvc }); });
      return ev;
    },
    FEAT, VOTE, FLIPK,
    build(svg) {
      header(svg, this);
      const g = G(svg);
      // ------------------------------------------------------------- scrolling strips with the 10 s window
      const X0 = 60, X1 = 1020, PXS = 48;                       // 48 px per real second, strip = 20 s
      rect(g, 300, 440, 480, 196, { fill: 'none', stroke: '#b9c4dc', w: 1.6, dash: '6 5' });
      rect(g, 540, 440, 480, 196, { fill: '#eef3fd', stroke: '#6f8fd8', w: 2 });
      T(g, 'latest 10 s window', 1012, 629, { size: 18, f: 'i', anchor: 'end', fill: C.blueMid });
      T(g, '5 s earlier', 308, 629, { size: 18, f: 'i', anchor: 'start', fill: '#8f9bb8' });
      const ecgP = path(g, 'M0,0', { stroke: C.ink, w: 2 }), ppgP = path(g, 'M0,0', { stroke: PURP, w: 2.4 });
      T(g, 'ECG', 68, 494, { size: 19, f: 'bi', fill: C.ink, halo: true }); T(g, 'PPG', 68, 590, { size: 19, f: 'bi', fill: PURP, halo: true });
      line(g, X0, 648, X1, 648, { w: 1.5, cap: 'butt' });
      [[X1, 'now'], [540, '10 s ago'], [X0, '20 s ago']].forEach(([x, s2]) => { line(g, x, 648, x, 656, { w: 1.5, cap: 'butt' }); T(g, s2, x, 678, { size: 18, f: 'i', anchor: x === X0 ? 'start' : x === X1 ? 'end' : 'middle', fill: C.gray }); });
      // ------------------------------------------------------------- feature cards
      const cards = [];
      NAMES.forEach((nm, i) => {
        const x = 60 + i * 120, ppg = i >= 6;
        const r = rect(g, x, 716, 108, 66, { rx: 8, fill: ppg ? '#f3eefa' : '#f7f7fa', stroke: C.ink, w: 1.8 });
        T(g, nm, x + 54, 738, { size: 17.5, f: 'i', anchor: 'middle', fill: ppg ? PURP : C.gray });
        const v = T(g, '', x + 54, 771, { size: 28, f: 'b', anchor: 'middle', fill: C.ink });
        cards.push({ r, v, ppg, x });
      });
      line(g, 60, 706, 60 + 6 * 120 - 12, 706, { w: 1.6, cap: 'butt' }); line(g, 60 + 6 * 120, 706, 60 + 8 * 120 - 12, 706, { w: 1.6, cap: 'butt', stroke: PURP });
      T(g, '6 from the ECG', 60 + 3 * 120 - 6, 700, { size: 18, f: 'i', anchor: 'middle', fill: C.gray }); T(g, '2 from the PPG', 60 + 7 * 120 - 6, 700, { size: 18, f: 'i', anchor: 'middle', fill: PURP });
      for (let i = 0; i < 8; i++) line(g, 114 + i * 120, 782, 410, 822, { stroke: '#9fb2da', w: 1.3, cap: 'butt' });
      arrow(g, 410, 812, 410, 840, { stroke: C.blue, w: 3, head: 15 });
      // ------------------------------------------------------------- model panel with 60 trees
      rect(g, 60, 844, 700, 112, { rx: 10, fill: '#f3f5f9', stroke: C.ink, w: 2.2 });
      const trees = [];
      for (let i = 0; i < 60; i++) {
        const col = i % 20, row = Math.floor(i / 20), x = 86 + col * 33.4, y = 878 + row * 34;
        const tg = G(g, { transform: `translate(${x},${y})` });
        const p = path(tg, 'M0,-10 L-6,0 M0,-10 L6,0 M-6,0 L-9,9 M-6,0 L-3,9 M6,0 L3,9 M6,0 L9,9', { stroke: '#7f8794', w: 1.6 });
        const nodes = [[0, -10], [-6, 0], [6, 0], [-9, 9], [-3, 9], [3, 9], [9, 9]].map(([a, b]) => circle(tg, a, b, 2.3, { fill: '#7f8794', stroke: 'none' }));
        trees.push({ p, nodes, col });
      }
      T(g, 'ESP32', 748, 860, { size: 11, f: 'b', anchor: 'end', fill: '#fff' }).setAttribute('class', 'fsans');
      rect(g, 704, 848, 50, 16, { rx: 3, fill: '#1f2430', stroke: 'none' }); T(g, 'ESP32', 729, 860, { size: 11, f: 'b', anchor: 'middle', fill: '#fff' }).setAttribute('class', 'fsans');
      T(g, '60 small trees, 57 KB of code inside the ESP32', 60, 984, { size: 19, f: 'i', anchor: 'start', fill: C.gray });
      // gauge
      T(g, 'chance of arrhythmia', 905, 862, { size: 18, f: 'i', anchor: 'middle', fill: C.gray });
      rect(g, 800, 876, 210, 24, { fill: '#fff', stroke: C.ink, w: 1.8 });
      const gFill = rect(g, 801, 877, 0, 22, { fill: '#2e9b52', stroke: 'none' });
      line(g, 800 + 0.45 * 210, 868, 800 + 0.45 * 210, 908, { w: 1.8, dash: '4 3', cap: 'butt' });
      T(g, '0.45', 800 + 0.45 * 210, 928, { size: 18, f: 'i', anchor: 'middle', fill: C.gray });
      const gTxt = T(g, 'p = 0.00', 905, 960, { size: 26, f: 'b', anchor: 'middle', fill: C.ink });
      // ------------------------------------------------------------- vote boxes and the TFT mock
      T(g, 'last 11 windows, red means p at or above 0.45', 60, 1030, { size: 19, f: 'i', anchor: 'start', fill: C.gray });
      const boxes = [];
      for (let i = 0; i < 11; i++) boxes.push(rect(g, 60 + i * 33, 1044, 30, 30, { rx: 5, fill: '#fff', stroke: C.ink, w: 1.6 }));
      const voteT = T(g, '', 60, 1106, { size: 19, f: 'i', anchor: 'start', fill: C.gray });
      const tft = G(g, { transform: 'translate(470,1024)' });
      rect(tft, 0, 0, 220, 90, { rx: 8, fill: '#10151c', stroke: C.ink, w: 2.4 });
      const bpmT = T(tft, 'ECG 75 BPM   PPG 75 BPM', 110, 22, { size: 12.5, f: 'b', anchor: 'middle', fill: '#a9b4c2' }); bpmT.setAttribute('class', 'fsans');
      const statT = T(tft, 'NORMAL', 110, 64, { size: 30, f: 'b', anchor: 'middle', fill: '#2ee06a' }); statT.setAttribute('class', 'fsans');
      T(g, 'screen of the device', 580, 1140, { size: 19, f: 'i', anchor: 'middle', fill: C.gray });
      // ------------------------------------------------------------- tree inset (right)
      const c = [800, 1372, 190];
      zoomLines(g, 756, 954, ...c);
      const NODEPOS = [[0, -135], [-84, -68], [84, -68], [-126, -1], [-42, -1], [42, -1], [126, -1]];
      const LEAFX = [-147, -105, -63, -21, 21, 63, 105, 147];
      const tn = [], tl = [], te = [];
      inset(g, ...c, (ig, x, y, r) => {
        const edge = (x1, y1, x2, y2) => { const e = line(ig, x1, y1, x2, y2, { stroke: '#8b8b8b', w: 2, cap: 'butt' }); te.push({ e, x1, y1, x2, y2 }); return e; };
        // edges first
        const E = {};
        [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5], [2, 6]].forEach(([a, b]) => { E[a + '-' + b] = edge(x + NODEPOS[a][0], y + NODEPOS[a][1] + 17, x + NODEPOS[b][0], y + NODEPOS[b][1] - 17); });
        [3, 4, 5, 6].forEach((n, i) => [0, 1].forEach((s) => { const li = i * 2 + s; E[n + '-L' + li] = edge(x + NODEPOS[n][0], y + NODEPOS[n][1] + 17, x + LEAFX[li], y + 80 - 17); }));
        NODEPOS.forEach((p, i) => {
          const gg = G(ig, { transform: `translate(${x + p[0]},${y + p[1]})` });
          const w = i === 0 ? 108 : i < 3 ? 104 : 80;
          const rr = rect(gg, -w / 2, -17, w, 34, { rx: 6, fill: '#fff', stroke: C.ink, w: 1.8 });
          const t1 = T(gg, TREE[i].n, 0, -2, { size: 14, f: 'b', anchor: 'middle', fill: C.ink });
          const t2 = T(gg, '\u2264 ' + TREE[i].th, 0, 13, { size: 13.5, f: 'i', anchor: 'middle', fill: C.gray });
          tn.push({ rr, t1 });
        });
        LEAFX.forEach((lx, i) => {
          const gg = G(ig, { transform: `translate(${x + lx},${y + 80})` });
          const cc = circle(gg, 0, 0, 18, { fill: '#fff', stroke: C.ink, w: 1.8 });
          T(gg, (LEAF[i] > 0 ? '+' : '\u2212') + Math.abs(LEAF[i]).toFixed(2), 0, 4.5, { size: 12.5, f: 'b', anchor: 'middle', fill: LEAF[i] > 0 ? C.red : C.blue });
          tl.push({ cc });
        });
        this._E = E;
        T(ig, 'yes means go left', x, y + 124, { size: 16, f: 'i', anchor: 'middle', fill: C.gray });
        T(ig, 'leaves add up over 60 trees', x, y + 150, { size: 15, f: 'i', anchor: 'middle', fill: C.gray });
      });
      const Eref = this._E;
      T(g, 'one of the 60 trees, cut open (illustrative)', c[0], 1598, { size: 18.5, f: 'i', anchor: 'middle', fill: C.gray });
      // ------------------------------------------------------------- probability graph
      const gr = new Graph(g, { x: 100, y: 1250, w: 440, h: 270, tmax: 16, ymin: 0, ymax: 1 });
      gr.axes({ ylabel: 'p per window', tick: 4 });
      gr.band(FLIPK + 0.7, 16, '#fbe6e4', 1, 0);
      gr.hline(1, { label: '1', stroke: '#d4d4d4' }); gr.hline(0.45, { label: '0.45', stroke: '#c9908b', fill: C.redLabel });
      // stepped curve
      { const pts = []; FEAT.forEach((f, i) => { const xa = gr.X(f.k + 0.6), xb = gr.X(f.k + 1.6); const prev = i ? FEAT[i - 1].p : 0.0; pts.push([xa, gr.Y(prev)], [xa, gr.Y(f.p)], [Math.min(xb, gr.X(16)), gr.Y(f.p)]); });
        path(gr.mid, 'M' + [gr.X(0), gr.Y(0)].join(',') + 'L' + [gr.X(1.6), gr.Y(0)].join(',') + 'L' + pts.map((q) => q.join(',')).join('L'), { stroke: C.ink, w: 2.4 }); }
      T(g, 'ARITMIA', gr.X((FLIPK + 0.7 + 16) / 2), 1316, { size: 19, f: 'bi', anchor: 'middle', fill: C.redLabel });
      gr.cursor({ dots: [C.ink] });
      this._gr = gr;
      // ------------------------------------------------------------- equation + footer
      this._eq = RT2(g, [{ t: 'cv_rr = ' }, { t: '0.03', f: 'b' }, { t: ' s \u00f7 ' }, { t: '0.80', f: 'b' }, { t: ' s = ' }, { t: '0.04', f: 'b', fill: C.blue }], 540, 1706, { size: 35.83 });
      footer(g, 1748, [{ t: 'uneven gaps push ', f: 'i' }, { t: 'cv_rr', f: 'i', fill: C.blue }, { t: ' up; the trees weigh it against 7 other numbers, then 11 windows vote', f: 'i' }]);

      const self = this;
      const easeIn = (x) => smooth(x);
      return {
        update(t) {
          const tau = 5 * t + 5;
          // strips
          const pe = [], pp = [];
          for (let x = X0; x <= X1; x += 2) { const ta = tau - (X1 - x) / PXS; pe.push([x, 512 - ecgAt(ta) * 52]); pp.push([x, 604 - ppgAt(ta) * 40]); }
          set(ecgP, { d: poly(pe) }); set(ppgP, { d: poly(pp) });
          const k = clamp(Math.floor(t), 0, K), ph = t - Math.floor(t);
          const f = k >= 1 ? FEAT[k - 1] : null;
          // cards
          const flash = f ? 1 - smooth(seg(ph, 0.0, 0.5)) : 0;
          cards.forEach((cd, i) => {
            if (f) { const vals = [f.cv.toFixed(2), f.ramp.toFixed(2), Math.round(f.qw), f.qws.toFixed(1), fmt(f.st, 2), f.sts.toFixed(2), Math.round(f.bpm), Math.round(f.rmssd)]; cd.v.textContent = vals[i]; }
            set(cd.r, { fill: flash > 0.02 ? (cd.ppg ? `rgb(${243 - 80 * flash},${238 - 60 * flash},${250 - 20 * flash})` : `rgb(${247 - 90 * flash},${247 - 55 * flash},${250 - 8 * flash})`) : (cd.ppg ? '#f3eefa' : '#f7f7fa') });
          });
          // trees sweep
          const sw = seg(ph, 0.06, 0.40), col = sw * 20;
          trees.forEach((tr) => {
            const on = f && ph < 0.78 ? clamp(col - tr.col + 0.5) : 0;
            const base = f ? 1 : 0;
            const colr = on > 0.5 ? C.blue : '#7f8794';
            tr.p.setAttribute('stroke', colr); tr.nodes.forEach((n) => n.setAttribute('fill', colr));
            tr.p.setAttribute('stroke-width', on > 0.5 ? 2.2 : 1.6);
          });
          // gauge
          const pPrev = k >= 2 ? FEAT[k - 2].p : 0, pCur = f ? f.p : 0;
          const pShow = f ? lerp(pPrev, pCur, smooth(seg(ph, 0.40, 0.66))) : 0;
          set(gFill, { width: 208 * pShow, fill: pShow >= 0.45 ? C.red : '#2e9b52' });
          gTxt.textContent = 'p = ' + pShow.toFixed(2); gTxt.setAttribute('fill', pShow >= 0.45 ? C.red : C.ink);
          // votes
          const vk = ph >= 0.70 ? k : k - 1;                 // number of windows already voted
          const hist = FEAT.slice(Math.max(0, vk - 11), Math.max(0, vk)).map((x) => x.lab);
          boxes.forEach((b, i) => { const v = hist[i]; set(b, { fill: v === undefined ? '#fff' : v ? '#f08c84' : '#bfe3c9' }); });
          const vt = vk >= 1 ? VOTE[vk - 1] : null;
          voteT.textContent = vt ? `${vt.sum} of ${vt.cnt} are red; more than half decides` : 'waiting for the first window';
          const lab = vt ? vt.lab : 0;
          statT.textContent = lab ? 'ARITMIA' : 'NORMAL'; statT.setAttribute('fill', lab ? '#ff4d4d' : '#2ee06a');
          if (f) bpmT.textContent = `ECG ${Math.round(f.bpm)} BPM   PPG ${Math.round(f.bpm)} BPM`;
          // tree path
          if (f) {
            const tp = treePath(f);
            tn.forEach((n, i) => { const on = tp.nodes.includes(i); set(n.rr, { stroke: on ? C.blue : C.ink, 'stroke-width': on ? 3.4 : 1.8, fill: on ? '#eaf0fd' : '#fff' }); });
            tl.forEach((l, i) => set(l.cc, { stroke: i === tp.leaf ? C.blue : C.ink, 'stroke-width': i === tp.leaf ? 3.4 : 1.8, fill: i === tp.leaf ? '#eaf0fd' : '#fff' }));
            const keys = Object.keys(Eref);
            keys.forEach((kk) => set(Eref[kk], { stroke: '#8b8b8b', 'stroke-width': 2 }));
            const pn = tp.nodes; const seq = [[0, pn[1]], [pn[1], pn[2]]].map(([a, b]) => a + '-' + b); seq.push(pn[2] + '-L' + tp.leaf);
            seq.forEach((kk) => Eref[kk] && set(Eref[kk], { stroke: C.blue, 'stroke-width': 4 }));
          }
          // equation (live cv_rr)
          const sp = self._eq.spans;
          if (f) { sp[1].textContent = f.sdRR.toFixed(2); sp[3].textContent = f.meanRR.toFixed(2); sp[5].textContent = f.cv.toFixed(2); sp[5].setAttribute('fill', f.cv > 0.10 ? C.red : C.blue); }
          // graph cursor
          const curP = f ? (ph < 0.4 ? pPrev : lerp(pPrev, pCur, smooth(seg(ph, 0.4, 0.66)))) : 0;
          self._gr.setCursor(clamp(t, 0, 16), [curP]);
        },
      };
    },
  };
})();
