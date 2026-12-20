// Frontal-plane cardiac vector model. Each wave is a Gaussian pulse along a fixed axis (degrees, clockwise from
// the +x axis = towards LA; y points down = towards the feet). Lead axes: I = 0, II = 60, III = 120 degrees, so
// I + III = II holds exactly at every instant (Einthoven's law), not only at the R peak.
const ECG = (() => {
  const RR = 0.8;                       // real seconds per beat (75 BPM)
  const SLOW = 3;                       // video seconds per real second
  const waves = [
    { n: 'P', t: 0.140, s: 0.024, a: 0.14, ang: 55 },
    { n: 'Q', t: 0.352, s: 0.0085, a: -0.11, ang: 85 },
    { n: 'R', t: 0.376, s: 0.0105, a: 1.0, ang: 50 },
    { n: 'S', t: 0.402, s: 0.0100, a: -0.28, ang: 35 },
    { n: 'T', t: 0.600, s: 0.046, a: 0.34, ang: 40 },
  ];
  const rad = (d) => d * Math.PI / 180;
  // phase = real seconds since the start of the beat; k = beat index (small amplitude drift, like breathing)
  function vec(phase, k = 0) {
    const mod = 1 + 0.045 * Math.sin(k * 1.9 + 0.7);
    let x = 0, y = 0;
    for (const w of waves) {
      const g = Math.exp(-0.5 * ((phase - w.t) / w.s) ** 2) * w.a * (w.n === 'R' || w.n === 'S' || w.n === 'Q' ? mod : 1);
      x += g * Math.cos(rad(w.ang)); y += g * Math.sin(rad(w.ang));
    }
    return [x, y];
  }
  const leads = ([hx, hy]) => ({ I: hx, II: 0.5 * hx + 0.8660254 * hy, III: -0.5 * hx + 0.8660254 * hy });
  // video time -> beat index and phase
  const T0 = 0.45;                                   // video seconds when the first beat starts
  function at(t) {
    const u = (t - T0) / SLOW;                       // real seconds since first beat start
    if (u < 0) return { k: 0, phase: u + RR, h: [0, 0] };
    const k = Math.floor(u / RR), phase = u - k * RR;
    return { k, phase, h: vec(phase, k) };
  }
  const tR = (k) => T0 + (k * RR + 0.376) * SLOW;    // video time of the k-th R peak
  const NBEAT = 6;
  return { RR, SLOW, waves, vec, leads, at, tR, T0, NBEAT };
})();
