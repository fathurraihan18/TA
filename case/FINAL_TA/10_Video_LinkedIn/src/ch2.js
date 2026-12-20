window.CH = window.CH || {};
(() => {
  const SLOW = 3, PER = 0.8 * SLOW, F0 = 0.5, NB = 6;                      // pulse foot times: F0 + k * 2.4 s
  const fshape = (x) => Math.exp(-0.5 * ((x - 0.17) / 0.07) ** 2) + 0.38 * Math.exp(-0.5 * ((x - 0.42) / 0.12) ** 2);
  const pw = (u) => { const m = ((u % 0.8) + 0.8) % 0.8; return (fshape(m) + fshape(m + 0.8)) / 1.06; };   // pulse waveform, 0..1, period 0.8 s
  const pulseAt = (t) => (t < F0 || t > F0 + NB * PER) ? 0 : pw((t - F0) / SLOW);
  const spo2At = (t) => 98 - 5 * smooth(seg(t, 3.2, 9.6)) + 5 * smooth(seg(t, 10.2, 14.8));
  const Rof = (sp) => 0.4 + (100 - sp) / 23.3;                              // inverse of SpO2 = 100 - 23.3 (R - 0.4)
  const PURP = '#6a3d9a';
  const ACIR = 0.040;                                                       // peak-to-peak AC / DC for infrared (drawn larger)
  // schematic absorption table: nm, Hb, HbO2
  const SPEC = [[600, 14677, 3200], [620, 6509, 942], [640, 3751, 442], [660, 3226, 320], [680, 1795, 280], [700, 1794, 290], [720, 1405, 316], [740, 1115, 458], [760, 1548, 586], [780, 1311, 710], [800, 816, 816], [820, 761, 942], [840, 693, 1058], [860, 726, 1160], [880, 762, 1198], [900, 761, 1214], [920, 725, 1240], [940, 693, 1214], [950, 690, 1200]];

  CH.ch2 = {
    title: ['Does the finger clip measure the blood itself,', 'or only the light that comes back?'],
    sub: 'Typical: red 660 nm, infrared 880 nm, pulse every 0.8 s; AC about 4 % of DC (assumed)',
    note: 'pulse shown 3\u00d7 slower; AC drawn 10\u00d7 larger; signal flipped so beats point up',
    events() {
      const ev = [];
      for (let k = 0; k < NB; k++) { const t = F0 + k * PER + 0.17 * SLOW; ev.push({ t, type: 'pulse', k, spo2: spo2At(t) }); }
      return ev;
    },
    build(svg) {
      header(svg, this);
      const g = G(svg);
      const FT = 770;                                       // fingertip x
      // ------------------------------------------------------------- finger (side cutaway, tip to the right, pad down)
      const outline = `M30,560 L650,560 C730,560 ${FT},625 ${FT},675 C${FT},735 725,790 650,790 L30,790 Z`;
      path(g, outline, { fill: C.skin, stroke: C.ink, w: 2.6 });
      const cpid = 'fingerClip'; const cp = $('clipPath', { id: cpid }, svg.querySelector('defs')); $('path', { d: outline }, cp);
      const fg = G(g, { 'clip-path': `url(#${cpid})` });
      path(fg, `M30,576 L648,576 C716,576 ${FT - 16},630 ${FT - 16},675 C${FT - 16},722 716,772 648,772 L30,772 Z`, { fill: C.muscle, stroke: '#c98f78', w: 1.3 });
      // pad ridges (fingerprint) along the bottom edge
      for (let x = 40; x < 700; x += 14) path(fg, `M${x},788 q7,-9 14,0`, { stroke: '#cf9a74', w: 1.4 });
      // fat pad
      path(fg, `M300,772 L648,772 C716,772 ${FT - 16},722 ${FT - 16},690 L300,736 Z`, { fill: C.fat, stroke: 'none' });
      for (let i = 0; i < 12; i++) circle(fg, 330 + i * 33, 756 + (i % 2) * 4, 9, { fill: C.fatPale, stroke: '#d9b98a', w: 1.1 });
      // bone: middle phalanx, joint gap, distal phalanx
      const bone = (d) => { path(g, d, { fill: C.bone, stroke: C.ink, w: 2.2 }); path(g, d, { fill: 'url(#hBone)', stroke: 'none' }); };
      bone('M30,612 L116,612 C130,614 134,626 134,656 C134,686 130,698 116,700 L30,700 Z');
      bone('M148,616 C300,606 480,602 560,606 C612,606 636,626 640,654 C644,684 620,706 584,706 C480,704 300,700 148,698 C140,682 140,632 148,616 Z');
      // nail
      path(g, 'M450,566 C540,556 650,556 722,590 L718,602 C650,578 540,578 452,584 Z', { fill: '#f6efe0', stroke: C.ink, w: 1.9 });
      // artery (tube along the palmar side), animated per frame
      this._art = G(g);
      // clip: lower jaw, upper jaw, hinge, spring
      const jaw = '#cfd4da';
      path(g, 'M236,520 L800,520 L800,556 Q800,560 790,560 L246,560 Q236,560 236,556 Z', { fill: jaw, stroke: C.ink, w: 2.4 });
      path(g, 'M236,796 L800,796 L800,876 Q800,884 790,884 L246,884 Q236,884 236,876 Z', { fill: jaw, stroke: C.ink, w: 2.4 });
      path(g, 'M792,520 Q858,520 858,700 Q858,884 792,884 L792,862 Q830,862 830,700 Q830,542 792,542 Z', { fill: jaw, stroke: C.ink, w: 2.4 });
      path(g, 'M806,566 L822,578 L790,594 L822,610 L790,626 L822,642 L790,658 L822,674 L790,690 L822,706 L790,722 L822,738 L790,754 L822,770 L806,782', { stroke: '#6b7480', w: 2.2 });
      // sensor board and parts
      rect(g, 400, 800, 240, 22, { fill: '#263a4f', stroke: C.ink, w: 1.8, rx: 2 });
      circle(g, 456, 797, 9, { fill: '#ff6a6a', stroke: C.ink, w: 1.6 }); circle(g, 496, 797, 9, { fill: PURP, stroke: C.ink, w: 1.6 });
      rect(g, 570, 790, 30, 14, { fill: '#aab2bb', stroke: C.ink, w: 1.6, rx: 1.5 }); rect(g, 570, 790, 30, 14, { fill: 'url(#hMetal)', stroke: 'none' });
      tag(g, 520, 846, 1.9);
      tag(g, 514, 534, 1.9);
      // light rays (animated dashes)
      this._rays = [];
      [[456, 'red', 1], [456, 'red', 2], [456, 'red', 3]].forEach(([x0, k, d]) => {
        const apex = 790 - [62, 84, 100][d - 1];
        const rp = path(g, `M${x0 + (d - 2) * 4},790 C${x0 - 14 - d * 4},${apex - 22} ${588 + d * 6},${apex - 22} 580,790`, { stroke: '#d02b2e', w: 2.4, dash: '9 8', extra: {} });
        this._rays.push({ el: rp, d, col: 'red' });
      });
      [[496, 'ir', 1], [496, 'ir', 2], [496, 'ir', 3]].forEach(([x0, k, d]) => {
        const apex = 790 - [58, 80, 96][d - 1];
        const rp = path(g, `M${x0 + (d - 2) * 4},790 C${x0 - 8 - d * 4},${apex - 22} ${606 + d * 6},${apex - 22} 590,790`, { stroke: PURP, w: 2.2, dash: '3 7' });
        this._rays.push({ el: rp, d, col: 'ir' });
      });
      // dashed cut at the left end of the finger
      line(g, 30, 540, 30, 810, { stroke: '#9a9a9a', w: 1.5, dash: '5 5', cap: 'butt' });
      // leaders (right column)
      leader(g, 700, 584, 880, 592, 'nail', { color: C.ink, size: 21 });
      leader(g, 600, 640, 880, 646, 'bone', { color: C.ink, size: 21 });
      leader(g, 690, 724, 880, 700, 'artery', { color: C.redLabel, size: 21 });
      leader(g, 590, 798, 880, 834, 'photodiode', { color: C.ink, size: 21 });
      leader(g, 496, 797, 880, 878, 'infrared LED', { color: C.ink, size: 21 });
      leader(g, 456, 797, 880, 922, 'red LED', { color: C.ink, size: 21 });
      leader(g, 700, 540, 880, 520, 'clip jaw', { color: C.ink, size: 21 });
      // ------------------------------------------------------------- AC / DC bars (bottom-left panel)
      const bx = 96, by = 1056, dcH = 66;
      T(g, 'light that comes back, divided by its own DC', 300, 936, { size: 19, f: 'i', anchor: 'middle', fill: C.gray, halo: true });
      [['infrared', bx, PURP], ['red', bx + 170, C.red]].forEach(([nm, x, col]) => {
        rect(g, x, by - dcH, 78, dcH, { fill: '#e2e2e4', stroke: C.ink, w: 1.8 });
        T(g, 'DC', x + 39, by - dcH / 2 + 6, { size: 19, f: 'i', anchor: 'middle', fill: C.gray });
        T(g, nm, x + 39, by + 26, { size: 21, anchor: 'middle', fill: col });
      });
      this._acIR = rect(g, bx, by - dcH - 20, 78, 20, { fill: PURP, stroke: C.ink, w: 1.6 });
      this._acRed = rect(g, bx + 170, by - dcH - 10, 78, 10, { fill: C.red, stroke: C.ink, w: 1.6 });
      T(g, 'AC', bx + 39, by - dcH - 28, { size: 19, f: 'i', anchor: 'middle', fill: PURP, });
      this._acRedLbl = T(g, 'AC', bx + 209, by - dcH - 18, { size: 19, f: 'i', anchor: 'middle', fill: C.red });
      this._acIRlbl = null;
      T(g, 'R = red AC \u00f7 infrared AC', 600, 1000, { size: 23, anchor: 'start', halo: true });
      T(g, 'a bigger R means less oxygen', 600, 1034, { size: 19, f: 'i', anchor: 'start', fill: C.gray, halo: true });
      line(g, bx - 20, by, bx + 300, by, { w: 1.8, cap: 'butt' });

      // ------------------------------------------------------------- insets
      const c1 = [270, 1252, 150], c2 = [792, 1252, 160];
      zoomLines(g, 640, 722, c1[0], c1[1], c1[2]);
      zoomLines(g, 520, 876, c2[0], c2[1], c2[2]);
      this._cells = []; this._insetA = null;
      inset(g, ...c1, (ig, x, y, r) => {
        rect(ig, x - 170, y - 170, 340, 340, { fill: C.muscle, stroke: 'none' });
        for (let i = 0; i < 40; i++) path(ig, `M${x - 170 + (i * 47) % 340},${y - 160 + (i * 61) % 320} l9,3`, { stroke: '#d98d7d', w: 1.2 });
        this._wall = path(ig, 'M0,0', { stroke: C.ink, w: 2.2, fill: '#efb3b0' });
        this._lumen = path(ig, 'M0,0', { stroke: '#c96b70', w: 1.4, fill: '#fbdcd8' });
        for (let i = 0; i < 24; i++) {
          const c = $('g', {}, ig);
          circle(c, 0, 0, 7.2, { fill: '#e53935', stroke: '#7e1620', w: 1.1 }); circle(c, 0, 0, 2.6, { fill: 'rgba(120,10,25,.35)', stroke: 'none' });
          this._cells.push({ el: c, id: i, u: ((i * 0.381966) % 1), row: (i % 4) - 1.5 });
        }
        this._lightIn = [0, 1, 2, 3].map((i) => arrow(ig, x - 66 + i * 44, y + 150, x - 66 + i * 44, y + 98, { stroke: '#d02b2e', w: 2.4, head: 11 }));
        this._lightOut = [0, 1, 2, 3].map((i) => arrow(ig, x - 66 + i * 44, y - 98, x - 66 + i * 44, y - 140, { stroke: '#d02b2e', w: 2.4, head: 11 }));
        this._cx = x; this._cy = y;
      });
      leader(g, c1[0] + 70, c1[1] - 44, 440, 1176, 'artery wall', { color: C.ink, size: 21, anchor: 'start' });
      leader(g, c1[0] + 28, c1[1] + 4, 440, 1262, 'red blood cell', { color: C.ink, size: 21, anchor: 'start' });
      leader(g, c1[0] + 66, c1[1] + 128, 440, 1344, 'light in', { color: C.redLabel, size: 21, anchor: 'start' });
      T(g, 'the artery swells with each beat, close up', c1[0], 1436, { size: 18.5, f: 'i', anchor: 'middle', fill: C.gray });
      // spectrum inset
      inset(g, ...c2, (ig, x, y, r) => {
        const ox = x - 118, oy = y + 66, wdt = 236, hgt = 150;
        const X = (nm) => ox + ((nm - 600) / 350) * wdt, Y = (e) => oy - ((Math.log10(e) - 2.4) / (4.3 - 2.4)) * hgt;
        line(ig, ox, oy - hgt - 6, ox, oy, { w: 2 }); line(ig, ox, oy, ox + wdt + 8, oy, { w: 2 });
        [[660, C.red, '660'], [880, PURP, '880']].forEach(([nm, col, lb]) => {
          line(ig, X(nm), oy - hgt - 6, X(nm), oy, { stroke: col, w: 2, dash: nm === 880 ? '5 4' : '', cap: 'butt' });
          T(ig, lb, X(nm), oy + 21, { size: 17, f: 'i', anchor: 'middle', fill: col });
        });
        T(ig, 'nm', ox + wdt + 8, oy + 21, { size: 16, f: 'i', anchor: 'end', fill: C.gray });
        const crv = (col, k) => path(ig, poly(SPEC.map((p) => [X(p[0]), Y(p[k])])), { stroke: col, w: 3 });
        crv('#27408b', 1); crv(C.red, 2);
        [660, 880].forEach((nm) => { const row = SPEC.find((p) => p[0] === nm); [[1, '#27408b'], [2, C.red]].forEach(([k, col]) => circle(ig, X(nm), Y(row[k]), 5.6, { fill: col, stroke: '#fff', w: 1.6 })); });
        // gap markers between the two curves at each LED wavelength
        this._gap = [[660, C.red], [880, PURP]].map(([nm, col]) => { const row = SPEC.find((p) => p[0] === nm); const ya = Y(row[1]), yb = Y(row[2]); return { l: line(ig, X(nm) + 9, ya, X(nm) + 9, yb, { stroke: col, w: 4, cap: 'butt' }), nm, ya, yb, col, x: X(nm) + 9 }; });
        this._spec = { X, Y, ox, oy, wdt, hgt };
        this._specLeaders = [X(950), Y(1200), X(640), Y(3751)];
      });
      { const [hx2, hy2, lx2, ly2] = this._specLeaders; }
      leader(g, 632 + 0, 0, 0, 0, '', {}).remove();
      leader(g, c2[0] - 118 + ((940 - 600) / 350) * 236, c2[1] + 66 - ((Math.log10(1206) - 2.4) / 1.9) * 150, 960, 1200, 'HbO\u2082', { color: C.redLabel, size: 21, anchor: 'start' });
      leader(g, c2[0] - 118 + ((640 - 600) / 350) * 236, c2[1] + 66 - ((Math.log10(3751) - 2.4) / 1.9) * 150, 630, 1170, 'Hb', { color: '#27408b', size: 21, anchor: 'end' });
      T(g, 'light absorbed by Hb (no oxygen) and HbO\u2082, schematic', c2[0], 1436, { size: 18.5, f: 'i', anchor: 'middle', fill: C.gray });

      // ------------------------------------------------------------- graph
      const gr = new Graph(g, { x: 130, y: 1490, w: 870, h: 150, tmax: 16, ymin: 0.965, ymax: 1.035 });
      gr.axes({ ylabel: 'signal \u00f7 DC' });
      gr.hline(1, { label: 'DC', stroke: '#c8c8c8' });
      gr.band(3.2, 14.8, '#eef0f6');
      const irf = (t) => 1 + ACIR * (pulseAt(t) - 0.38);
      const rdf = (t) => 1 + ACIR * Rof(spo2At(t)) * (pulseAt(t) - 0.38);
      gr.curve(irf, { stroke: PURP, w: 2.8, n: 1700 });
      gr.curve(rdf, { stroke: C.red, w: 2.8, n: 1700 });
      T(g, 'infrared', 150, 1512, { size: 19, f: 'i', fill: PURP }); T(g, 'red', 238, 1512, { size: 19, f: 'i', fill: C.red });
      T(g, 'oxygen dips', gr.X(9.3), 1476, { size: 18, f: 'i', anchor: 'start', fill: C.gray });
      // AC marker on one beat
      const kx = gr.X(F0 + 2 * PER + 0.17 * SLOW);
      line(g, kx + 16, gr.Y(1 + ACIR * (1 - 0.38)), kx + 16, gr.Y(1 + ACIR * (0 - 0.38)), { stroke: PURP, w: 1.6, cap: 'butt' });
      T(g, 'AC', kx + 22, gr.Y(1.002), { size: 17, f: 'i', fill: PURP });
      gr.cursor({ dots: [C.red, PURP] });
      this._gr = gr;
      this._eq = RT2(g, [
        { t: 'R = ' }, { t: '0.49', f: 'b' }, { t: '     SpO', dx: 0 }, { t: '2', fs: 25, dy: 7 }, { t: ' = 100 \u2212 23.3 \u00d7 (', dy: -7 }, { t: '0.49', f: 'b' }, { t: ' \u2212 0.4) \u2248 ' }, { t: '98 %', f: 'b', fill: C.blue },
      ], 540, 1706, { size: 35.83 });
      footer(g, 1748, [{ t: 'the ', f: 'i' }, { t: 'red', f: 'i', fill: C.red }, { t: ' pulse over the ', f: 'i' }, { t: 'infrared', f: 'i', fill: PURP }, { t: ' pulse gives R; a line fitted to a pulse oximeter turns R into SpO2', f: 'i' }]);

      const self = this;
      return {
        update(t) {
          const p = pulseAt(t), sp = spo2At(t), R = Rof(sp);
          // equation
          const spans = self._eq.spans;
          spans[1].textContent = fmt(R, 2); spans[5].textContent = fmt(R, 2); spans[7].textContent = Math.round(sp) + ' %';
          // artery tube along the finger
          const rad = 9 + 6 * p;
          self._art.innerHTML = '';
          const d = 'M32,722 C250,722 450,716 600,722 C650,724 690,738 716,752';
          path(self._art, d, { stroke: '#8b2a31', w: 2 * rad + 5 }).setAttribute('stroke-linecap', 'butt');
          path(self._art, d, { stroke: '#ee8c86', w: 2 * rad }).setAttribute('stroke-linecap', 'butt');
          const pathEl = self._art.lastChild, L = pathEl.getTotalLength();
          for (let i = 0; i < 30; i++) {
            const u = (((i * 0.6180339) % 1) + t * (0.05 + 0.04 * p)) % 1, pt = pathEl.getPointAtLength(u * L);
            const dark = ((i * 0.381966) % 1) < clamp((100 - sp) / 12);
            circle(self._art, pt.x, pt.y + ((i % 3) - 1) * rad * 0.45, 4.2, { fill: dark ? '#8b1a2b' : '#e53935', stroke: '#6e1620', w: 0.8 });
          }
          // rays: dashes travel, brightness drops when more blood is under the sensor
          self._rays.forEach((r, i) => {
            const absorb = r.d >= 2 ? 0.45 * p : 0.12 * p;
            set(r.el, { 'stroke-dashoffset': -(t * 46) * (r.col === 'ir' ? 0.8 : 1), opacity: 0.95 - absorb });
          });
          // AC bars: heights follow the pulse, red scaled by R
          const acIR = 14 + 22 * p, acRed = acIR * R;
          set(self._acIR, { y: 1056 - 66 - acIR, height: acIR }); set(self._acRed, { y: 1056 - 66 - acRed, height: acRed });
          set(self._acRedLbl, { y: 1056 - 66 - acRed - 8 });
          // inset 1: vessel wall + lumen + cells
          const cx = self._cx, cy = self._cy, hw = 220, rl = 30 + 15 * p, rw = rl + 14;
          set(self._wall, { d: `M${cx - hw},${cy - rw} L${cx + hw},${cy - rw} L${cx + hw},${cy + rw} L${cx - hw},${cy + rw} Z` });
          set(self._lumen, { d: `M${cx - hw},${cy - rl} L${cx + hw},${cy - rl} L${cx + hw},${cy + rl} L${cx - hw},${cy + rl} Z` });
          const dfrac = clamp((100 - sp) / 12);
          self._cells.forEach((c) => {
            const u = (c.u + t * (0.10 + 0.08 * p)) % 1;
            const px = cx - 130 + u * 260, py = cy + c.row * (rl - 9) * 0.5;
            set(c.el, { transform: `translate(${px.toFixed(1)},${py.toFixed(1)}) rotate(${(u * 220 + c.id * 40) % 360})` });
            const dark = ((c.id * 0.381966) % 1) < dfrac;
            c.el.firstChild.setAttribute('fill', dark ? '#7c1426' : '#e53935');
          });
          self._lightIn.forEach((a) => set(a, { opacity: 0.95 }));
          self._lightOut.forEach((a, i) => set(a, { opacity: clamp(0.95 - 0.55 * (rl - 30) / 15 * 0.9 - i * 0.02) }));
          // spectrum markers pulse with the beat
          self._gap.forEach((gp, i) => { const sh = (i === 0 ? 1 : -1) * (Rof(sp) - 0.49) * 0; set(gp.l, { 'stroke-width': 4 + 3 * p }); });
          // graph cursor
          const tt = clamp(t, 0, 16);
          self._gr.setCursor(tt, [rdf(tt), irf(tt)]);
        },
      };
    },
  };
})();
