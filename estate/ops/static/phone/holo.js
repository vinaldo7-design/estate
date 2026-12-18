// The Estate hologram's renderer (decision 0161). Lifted from the approved mockup's holo.js
// (design B, 12 Dec): the same geometry and drawing calls, line for line. Only what had to change:
//  - the code is plain functions, not methods of the mockup's component, and the mockup's `this`
//    is the kit K below;
//  - every colour comes from pal, read from the --ph-est-* tokens, not from a literal;
//  - the draw is split into named steps (no function over 80 lines);
//  - the mockup's sample words and numbers are replaced by the live grounds (gr, from phEstGrounds);
//  - the agents' walk is stepped by estate.js (phEstTick), so this file only draws sim.agents;
//  - the camera is fitted so the whole base disc, ring and ticks included, is on the canvas,
//    and the ring is centred in it (decision 0231): the phone's canvas is only the visible box.
// o is {w, h, t, yaw, pal, gr, sim, still}; the context is already placed and clipped.
// The room table (PH_EST_R) and its lookups are estate.js's.

const PH_HOLO_BEAT = 0.7;                       // the watchtower beam, radians a second
const PH_HOLO_GLYPH = {
  alfred: "M-5.5-3.2L-.8 0L-5.5 3.2ZM5.5-3.2L.8 0L5.5 3.2ZM-1.2-1.2h2.4v2.4h-2.4Z",
  fox: "M0-5.2L4.5-2.6V2.6L0 5.2L-4.5 2.6V-2.6ZM0-2a2 2 0 1 0 0 4a2 2 0 1 0 0-4Z",
  donna: "M-4.8 3.2V-5L-1.8-2.2H1.8L4.8-5V3.2Q0 7-4.8 3.2Z",
  gordon: "M0-5.4L4.6-3.4V.8Q4.6 4 0 5.6Q-4.6 4-4.6 .8V-3.4Z",
};
const PH_HOLO_BODY = {alfred: "m", fox: "w", donna: "l", gordon: "p"};

// The drawing kit: the camera and the shape helpers, as the mockup's draw() builds them.
function phHoloKit(g, o){
  const W = o.w, H = o.h, S = o.sim, pal = o.pal, reduce = !!o.still, ZC = PH_EST_ZC, t = reduce ? 0 : (o.t || 0);
  const cy = Math.cos(o.yaw || 0), sy = Math.sin(o.yaw || 0), sp = 0.74, cp = 0.67, dense = W > 560;
  const SC = Math.min(W / (dense ? 15.8 : 15.6), H / 13.9), OX = W / 2, OY = H / 2;
  const P = (x, y, z) => { z -= ZC; const X = x * cy - z * sy, Z = x * sy + z * cy; return [OX + X * SC, OY + (Z * sp - y * cp) * SC, Z]; };
  const items = [], COL = {alfred: pal.alfred, fox: pal.fox, donna: pal.donna, gordon: pal.gordon};
  const BC = {m: pal.bm, w: pal.fox, l: pal.bl, p: pal.gordon};
  const path = q => { g.beginPath(); q.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); };
  const face = (pts, col, fa, ea, lw, zb) => { const q = pts.map(p => P(p[0], p[1], p[2])); items.push({ z: q.reduce((s, p) => s + p[2], 0) / q.length + (zb || 0), f: () => { path(q); g.closePath(); if (fa) { g.globalAlpha = fa; g.fillStyle = col; g.fill(); } if (ea) { g.globalAlpha = ea; g.strokeStyle = col; g.lineWidth = lw || 1; g.stroke(); } g.globalAlpha = 1; } }); };
  const seg = (pts, col, a, lw, zb) => { const q = pts.map(p => P(p[0], p[1], p[2])); items.push({ z: q.reduce((s, p) => s + p[2], 0) / q.length + (zb || 0), f: () => { path(q); g.globalAlpha = a; g.strokeStyle = col; g.lineWidth = lw || 1; g.stroke(); g.globalAlpha = 1; } }); };
  const flat = (pts, col, fa, ea, lw) => { const q = pts.map(p => P(p[0], 0, p[1])); path(q); g.closePath(); if (fa) { g.globalAlpha = fa; g.fillStyle = col; g.fill(); } if (ea) { g.globalAlpha = ea; g.strokeStyle = col; g.lineWidth = lw || 1; g.stroke(); } g.globalAlpha = 1; };
  const rect = (x0, x1, z0, z1) => [[x0, z0], [x1, z0], [x1, z1], [x0, z1]];
  const circ = (cx, cz, rx, rz, y, n) => { const r = []; for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2; r.push([cx + rx * Math.cos(a), y, cz + rz * Math.sin(a)]); } return r; };
  const wallFace = (a, b, y0, h, col, lit, win) => {
    const nx = b[1] - a[1], nz = -(b[0] - a[0]), L = Math.hypot(nx, nz) || 1, rx = (nx * cy - nz * sy) / L, rz = (nx * sy + nz * cy) / L, sh = Math.max(0, rx * .55 + rz * .45 + .25);
    face([[a[0], y0, a[1]], [b[0], y0, b[1]], [b[0], y0 + h, b[1]], [a[0], y0 + h, a[1]]], col, (lit ? .2 : .07) + (lit ? .22 : .16) * sh, rz > 0 ? (lit ? 1 : .8) : .3, lit ? 1.4 : 1);
    if (win && rz > .12) for (let i = 1; i <= win; i++) { const u = i / (win + 1), w = .09, px = a[0] + (b[0] - a[0]) * u, pz = a[1] + (b[1] - a[1]) * u, ux = (b[0] - a[0]) / L * w, uz = (b[1] - a[1]) / L * w;
      face([[px - ux, y0 + h * .38, pz - uz], [px + ux, y0 + h * .38, pz + uz], [px + ux, y0 + h * .72, pz + uz], [px - ux, y0 + h * .72, pz - uz]], lit ? pal.white : col, lit ? .85 : .12, lit ? 0 : .45, 1, .02); }
  };
  const block = (pts, y0, h, col, lit, win) => { const n = pts.length; for (let i = 0; i < n; i++) wallFace(pts[i], pts[(i + 1) % n], y0, h, col, lit, win); face(pts.map(p => [p[0], y0 + h, p[1]]), col, lit ? .3 : .13, lit ? 1 : .7, lit ? 1.4 : 1); };
  const ngon = (cx, cz, r, n, rot) => { const r2 = []; for (let i = 0; i < n; i++) { const a = (rot || 0) + i / n * Math.PI * 2; r2.push([cx + r * Math.cos(a), cz - r * Math.sin(a)]); } return r2; };
  const roofX = (x0, x1, z0, z1, y, h, col) => { const zm = (z0 + z1) / 2; face([[x0, y, z0], [x1, y, z0], [x1, y + h, zm], [x0, y + h, zm]], col, .16, .8); face([[x0, y, z1], [x1, y, z1], [x1, y + h, zm], [x0, y + h, zm]], col, .22, .8); face([[x0, y, z0], [x0, y, z1], [x0, y + h, zm]], col, .14, .7); face([[x1, y, z0], [x1, y, z1], [x1, y + h, zm]], col, .14, .7); };
  const roofZ = (x0, x1, z0, z1, y, h, col, fa) => { const xm = (x0 + x1) / 2; face([[x0, y, z0], [x0, y, z1], [xm, y + h, z1], [xm, y + h, z0]], col, fa || .16, .8); face([[x1, y, z0], [x1, y, z1], [xm, y + h, z1], [xm, y + h, z0]], col, fa || .22, .8); face([[x0, y, z0], [x1, y, z0], [xm, y + h, z0]], col, .14, .7); face([[x0, y, z1], [x1, y, z1], [xm, y + h, z1]], col, .14, .7); };
  const spire = (pts, y, h, col) => { const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length, cz = pts.reduce((s, p) => s + p[1], 0) / pts.length; pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; face([[p[0], y, p[1]], [q[0], y, q[1]], [cx, y + h, cz]], col, .2, .8); }); };
  const tree = (x, z, h, col, round) => { const b = P(x, 0, z), m = P(x, h * .35, z), tp = P(x, h, z), w = SC * (round ? .17 : .1); items.push({ z: b[2], f: () => { g.globalAlpha = .7; g.strokeStyle = col; g.lineWidth = 1; g.beginPath(); g.moveTo(b[0], b[1]); g.lineTo(m[0], m[1]); g.stroke(); g.fillStyle = col; g.beginPath(); if (round) g.ellipse(tp[0], (tp[1] + m[1]) / 2, w, (m[1] - tp[1]) / 2 + 1, 0, 0, 7); else { g.moveTo(tp[0], tp[1]); g.lineTo(m[0] - w, m[1]); g.lineTo(m[0] + w, m[1]); g.closePath(); } g.globalAlpha = .3; g.fill(); g.globalAlpha = .85; g.stroke(); g.globalAlpha = 1; } }); };
  const occ = {}; for (const k in S.agents) { const ag = S.agents[k]; if (!ag.path) occ[ag.room] = k; }
  return { g, W, H, S, pal, reduce, t, ZC, SC, OX, OY, dense, P, items, COL, BC, HOLO: pal.holo, LAWN: pal.lawn, WATER: pal.water, WH: pal.white,
    path, face, seg, flat, rect, circ, wallFace, block, ngon, roofX, roofZ, spire, tree, occ, gr: o.gr, now: new Date(), heads: {}, fh: .25 };
}

// The projector base: the disc, the hour ticks and the outer ring.
function phHoloBase(K){
  const { g, P, SC, ZC, HOLO, pal, path, circ, now } = K;
  const base = circ(0, ZC, 7.05, 7.05, 0, 72).map(p => P(p[0], 0, p[2]));
  const c0 = P(0, 0, ZC), grd = g.createRadialGradient(c0[0], c0[1], 0, c0[0], c0[1], 7.05 * SC); grd.addColorStop(0, pal.g0); grd.addColorStop(.7, pal.g1); grd.addColorStop(1, pal.g2);
  path(base); g.closePath(); g.fillStyle = grd; g.fill(); g.globalAlpha = .6; g.strokeStyle = HOLO; g.lineWidth = 1.2; g.stroke(); g.globalAlpha = 1;
  const hr = now.getHours() + now.getMinutes() / 60;
  for (let i = 0; i < 24; i++) { const a = i / 24 * Math.PI * 2 - Math.PI / 2, on = i === Math.floor(hr), r2 = on ? 7.55 : (i % 6 ? 7.2 : 7.32), p1 = P(7.05 * Math.cos(a), 0, ZC + 7.05 * Math.sin(a)), p2 = P(r2 * Math.cos(a), 0, ZC + r2 * Math.sin(a)); path([p1, p2]); g.globalAlpha = on ? 1 : .45; g.strokeStyle = on ? K.WH : HOLO; g.lineWidth = on ? 2 : 1; g.stroke(); g.globalAlpha = 1; }
  // the outer ring: no per-agent spend is read yet, so it rests as a thin line
  const o = []; for (let i = 0; i <= 72; i++) { const a = i / 72 * Math.PI * 2; o.push(P(7.75 * Math.cos(a), 0, ZC + 7.75 * Math.sin(a))); }
  path(o); g.globalAlpha = .3; g.strokeStyle = HOLO; g.lineWidth = 2; g.stroke(); g.globalAlpha = 1;
}

// Walls, lawns, lanes, the pool, calendar beds, orchard, avenue and the perimeter.
function phHoloGrounds(K){
  const { g, P, ZC, HOLO, LAWN, WATER, COL, flat, rect, circ, block, tree, wallFace, ngon, spire, path, occ, gr, now, reduce, t } = K;
  const WALL = [[-5, -4.4], [5, -4.4], [5, 5], [-5, 5]];
  flat(WALL, HOLO, .05, 0);
  flat(rect(-2.45, -1.3, .55, 2.65), LAWN, .16, .6); flat(rect(1.3, 2.45, .55, 2.65), LAWN, .16, .6);
  flat(rect(-4.6, -3.0, 3.0, 4.6), LAWN, .1, .35); flat(rect(2.2, 3.7, 3.7, 4.6), LAWN, .1, .35); flat(rect(-2.4, 2.4, -1.5, .2), LAWN, .07, 0);
  for (const x of [-2.75, -.95, .95, 2.75]) flat([[x, -1.8], [x, 3.3]], HOLO, 0, .32);
  flat([[-2.75, -1.8], [2.75, -1.8]], HOLO, 0, .32); flat([[-2.75, 3.3], [4.1, 3.3]], HOLO, 0, .32); flat([[0, 4.5], [0, 6.2]], HOLO, 0, .32, 2);
  /* memory pool: ripples */
  flat(rect(-.62, .62, .6, 2.7), WATER, occ['Memory pool'] ? .4 : .24, 1, 1.3);
  for (let i = 0; i < 3; i++) { const u = ((reduce ? .3 : t * .22) + i / 3) % 1; g.globalAlpha = (1 - u) * .8; path(circ(0, 1.65, .55 * u, .95 * u, 0, 28).map(p => P(p[0], 0, p[2]))); g.closePath(); g.strokeStyle = K.WH; g.lineWidth = 1; g.stroke(); g.globalAlpha = 1; }
  /* calendar garden: seven beds, today's bed raised */
  const dow = (now.getDay() + 6) % 7;
  for (let i = 0; i < 7; i++) { const z0 = .68 + i * .27, on = i === dow; block(rect(-2.3, -1.45, z0, z0 + .19), 0, on ? .3 : .08, on ? K.WH : LAWN, on && true, 0); }
  /* orchard: one tree per proven recipe */
  const trees = gr.Orchard && gr.Orchard.n != null ? Math.min(9, gr.Orchard.n) : 9;
  for (let i = 0; i < trees; i++) tree(1.55 + (i % 3) * .34, .95 + Math.floor(i / 3) * .62, .62, occ['Orchard'] ? COL.fox : LAWN, 1);
  for (const sx of [-1, 1]) for (let z = .7; z <= 2.7; z += .5) tree(sx * 1.08, z, .8, LAWN, 0);
  for (let i = 0; i < 5; i++) { tree(-4.3 + i * .32, 3.45 + (i % 2) * .5, .55, LAWN, 1); tree(-4.55 + i * .55, -4.0, .7, LAWN, 0); tree(4.55 - i * .55, -4.0, .7, LAWN, 0); }
  /* perimeter wall and corner turrets */
  const WP = [[-.5, 5], [-5, 5], [-5, -4.4], [5, -4.4], [5, 5], [.5, 5]];
  for (let i = 0; i < WP.length - 1; i++) wallFace(WP[i], WP[i + 1], 0, .3, HOLO, false, 0);
  for (const [x, z] of [[-5, 5], [-5, -4.4], [5, -4.4]]) { const q = ngon(x, z, .22, 6); block(q, 0, .6, HOLO, false, 0); spire(q, .6, .3, HOLO); }
}

// Every room as a glass block, lit in the colour of the agent inside it.
function phHoloRooms(K){
  const { COL, BC, occ, block, rect } = K;
  for (const r of PH_EST_R) {
    if (r.spot) continue;
    const k = occ[r.id], lit = !!k, b = PH_HOLO_BODY[r.own], col = lit ? COL[k] : BC[b];
    if (r.round) { block(K.ngon(r.c[0], r.c[1], r.r, 12), 0, r.h, col, lit, 1); r.a = [r.c[0], r.h + .95, r.c[1]]; }
    else { block(rect(r.x0, r.x1, r.z0, r.z1), r.y0 || 0, r.h, col, lit, r.lintel ? 0 : 2); r.a = [(r.x0 + r.x1) / 2, (r.y0 || 0) + r.h + (b === 'm' ? .5 : .35), (r.z0 + r.z1) / 2]; }
  }
}

// The Manor: one roof, a portico and the clock tower (the scheduler), its hands the device time.
function phHoloManor(K){
  const { g, P, SC, BC, rect, roofX, seg, face, block, spire, items, now } = K;
  roofX(-2.2, 2.2, -3.5, -2.1, 1.1, .5, BC.m);
  for (let i = 0; i < 6; i++) { const x = -.9 + i * .36; seg([[x, 0, -1.95], [x, .85, -1.95]], BC.m, .8, 1.3); }
  face([[-1.05, .85, -1.95], [1.05, .85, -1.95], [0, 1.25, -1.95]], BC.m, .2, .9); face([[-1.05, .85, -1.95], [1.05, .85, -1.95], [1.05, .85, -2.1], [-1.05, .85, -2.1]], BC.m, .14, .6);
  const ct = rect(-.32, .32, -3.12, -2.48); block(ct, 1.35, 1.25, BC.m, false, 0); spire(ct, 2.6, .55, BC.m);
  const hr = now.getHours() + now.getMinutes() / 60;
  { const cc = P(0, 2.25, -2.8), ha = (hr % 12) / 12 * Math.PI * 2, ma = now.getMinutes() / 60 * Math.PI * 2, rr = SC * .22; items.push({ z: cc[2] + .5, f: () => { g.strokeStyle = K.WH; g.lineWidth = 1.2; g.beginPath(); g.arc(cc[0], cc[1], rr, 0, 7); g.stroke(); g.beginPath(); g.moveTo(cc[0], cc[1]); g.lineTo(cc[0] + Math.sin(ha) * rr * .55, cc[1] - Math.cos(ha) * rr * .55); g.moveTo(cc[0], cc[1]); g.lineTo(cc[0] + Math.sin(ma) * rr * .85, cc[1] - Math.cos(ma) * rr * .85); g.stroke(); } }); }
}

// The Wing: saw-tooth workshop roofs, and the garage with one lit bay per worktree in use.
function phHoloWing(K){
  const { BC, COL, occ, face, block, rect, gr } = K;
  for (let i = 0; i < 3; i++) { const z0 = -2.4 + i * 1.2; face([[3, .85, z0], [4.3, .85, z0], [4.3, 1.3, z0], [3, 1.3, z0]], BC.w, .2, .8); face([[3, 1.3, z0], [4.3, 1.3, z0], [4.3, .85, z0 + 1.2], [3, .85, z0 + 1.2]], BC.w, .12, .7); }
  block(rect(3, 4.3, 1.55, 2.45), 0, .55, occ['Garage'] ? COL.fox : BC.w, !!occ['Garage'], 0);
  const busy = gr.Garage && gr.Garage.n != null ? gr.Garage.n : 0;
  for (let i = 0; i < 3; i++) { const z0 = 1.63 + i * .28; face([[2.99, 0, z0], [2.99, 0, z0 + .2], [2.99, .4, z0 + .2], [2.99, .4, z0]], i < busy ? K.WH : BC.w, i < busy ? .7 : .1, .8, 1, .03); }
}

// The Library: gallery roof, the domed reading room with its observatory slit, and the greenhouse.
function phHoloLibrary(K){
  const { BC, COL, LAWN, occ, roofZ, roofX, seg, circ, block, rect, tree, pal } = K;
  roofZ(-4.3, -3, -1.1, 1.2, .85, .4, BC.l);
  for (const [yy, rr] of [[0, .78], [.3, .68], [.55, .48], [.72, .24]]) seg(circ(-3.65, -2.1, rr, rr, 1.5 + yy, 20).concat([[-3.65 + rr, 1.5 + yy, -2.1]]), BC.l, .85, 1, .3);
  for (let i = 0; i < 6; i++) { const a = i / 6 * Math.PI * 2, o = []; for (const [yy, rr] of [[0, .78], [.3, .68], [.55, .48], [.72, .24], [.78, 0]]) o.push([-3.65 + rr * Math.cos(a), 1.5 + yy, -2.1 + rr * Math.sin(a)]); seg(o, i ? BC.l : K.WH, i ? .6 : 1, i ? 1 : 2, .3); }
  const gl = occ['Greenhouse'] ? COL.donna : pal.gh;
  block(rect(-4.3, -3, 1.65, 2.65), 0, .35, gl, !!occ['Greenhouse'], 0); roofX(-4.3, -3, 1.65, 2.65, .35, .4, gl);
  for (let i = 1; i < 5; i++) { const x = -4.3 + i * .26; seg([[x, .35, 1.65], [x, .75, 2.15], [x, .35, 2.65]], gl, .6, 1, .05); }
  for (let i = 0; i < 5; i++) tree(-4.1 + i * .23, 2.15, .3, LAWN, 1);
}

// The Precinct: twin gate towers, the gate (shut while checks fail), the watchtower and its beam, the post box.
function phHoloPrecinct(K){
  const { BC, occ, spire, rect, seg, block, ngon, flat, gr, reduce, t } = K;
  for (const sx of [-1, 1]) spire(rect(sx < 0 ? -1.25 : .5, sx < 0 ? -.5 : 1.25, 3.75, 4.5), 1.5, .45, BC.p);
  const open = gr.Gate && gr.Gate.n === 0;      // open only when the checks are known to pass
  for (let i = 0; i <= 8; i++) { if (open && i > 0 && i < 8) continue; const x = -.5 + i * .125; seg([[x, 0, 4.12], [x, .9, 4.12]], K.WH, .9, 1.1, .05); }
  if (!open) seg([[-.5, .45, 4.12], [.5, .45, 4.12]], K.WH, .9, 1.1, .05);
  const wt = ngon(4.5, 4.45, .24, 6); block(wt, 0, 2.0, BC.p, occ['Watchtower'], 0); block(ngon(4.5, 4.45, .42, 8), 2.0, .28, BC.p, occ['Watchtower'], 0); spire(ngon(4.5, 4.45, .42, 8), 2.28, .4, BC.p);
  { const ba = reduce ? 3.6 : t * PH_HOLO_BEAT, bl = 3.2, o = [[4.5, 4.45], [4.5 + bl * Math.cos(ba - .16), 4.45 + bl * Math.sin(ba - .16)], [4.5 + bl * Math.cos(ba + .16), 4.45 + bl * Math.sin(ba + .16)]]; flat(o, K.WH, occ['Watchtower'] ? .22 : .08, 0); }
  /* post box: the flag is up while mail is unread */
  block(rect(1.82, 1.98, 3.77, 3.93), 0, .45, BC.m, !!occ['Post box'], 0);
  if (gr['Post box'] && gr['Post box'].n > 0) seg([[1.98, .45, 3.85], [1.98, .75, 3.85], [2.16, .68, 3.85], [1.98, .6, 3.85]], K.WH, 1, 1.4, .05);
}

// The fountain: the in-tray, higher with each thing waiting for you.
function phHoloFountain(K){
  const { seg, block, ngon, gr } = K;
  const nW = gr.Fountain && gr.Fountain.n ? gr.Fountain.n : 0, fh = .25 + Math.min(4, nW) * .28;
  block(ngon(0, -.6, .48, 10), 0, .1, K.WH, nW > 0, 0);
  seg([[0, .1, -.6], [0, fh, -.6]], K.WH, 1, 1.6, .1);
  for (let i = 0; i < 6; i++) { const a = i / 6 * Math.PI * 2, o = []; for (let j = 0; j <= 6; j++) { const u = j / 6; o.push([Math.cos(a) * .4 * u, fh + .12 * Math.sin(u * Math.PI) - (fh - .1) * u * u, -.6 + Math.sin(a) * .4 * u]); } seg(o, K.WH, nW ? .75 : .3, 1, .1); }
  PH_EST_RM['Fountain'].a = [0, fh + .2, -.6]; K.fh = fh;
}

// The four walking figures, their icon as the head, and the dashed lane each is walking.
function phHoloAgents(K){
  const { g, P, SC, S, COL, items, path, t, dense, heads, pal } = K;
  for (const k of PH_EST_AGENTS) {
    const ag = S.agents[k], col = COL[k], walking = !!ag.path;
    if (walking) { const pp = ag.path.map(p => [p[0], .02, p[1]]); items.push({ z: -99, f: () => { g.setLineDash([2, 5]); path(pp.map(p => P(p[0], p[1], p[2]))); g.globalAlpha = .7; g.strokeStyle = col; g.lineWidth = 1.2; g.stroke(); g.setLineDash([]); g.globalAlpha = 1; } }); }
    const ph = t * 7 + k.length, sw = walking ? Math.sin(ph) * .1 : 0, bob = walking ? Math.abs(Math.sin(ph)) * .03 : 0, x = ag.pos[0], z = ag.pos[1];
    const foot = P(x, 0, z), hip = P(x, .3 + bob, z), sh = P(x, .52 + bob, z), head = P(x, .78 + bob, z), l1 = P(x - sw, 0, z + sw * .4), l2 = P(x + sw, 0, z - sw * .4), h1 = P(x + sw * .8, .3 + bob, z), h2 = P(x - sw * .8, .3 + bob, z), hr2 = dense ? 10 : 9.5;
    heads[k] = head;
    items.push({ z: foot[2] + .05, f: () => {
      g.globalAlpha = .4; g.fillStyle = col; g.beginPath(); g.ellipse(foot[0], foot[1], hr2 * .8, hr2 * .3, 0, 0, 7); g.fill(); g.globalAlpha = 1;
      g.shadowColor = col; g.shadowBlur = 10; g.strokeStyle = col; g.lineWidth = 1.7; g.lineCap = 'round';
      path([l1, hip, l2]); g.stroke(); path([hip, sh]); g.stroke(); path([h1, sh, h2]); g.stroke();
      g.fillStyle = col; g.beginPath(); g.arc(head[0], head[1], hr2, 0, 7); g.fill(); g.shadowBlur = 0;
      g.save(); g.translate(head[0], head[1]); g.scale(hr2 / 9.5, hr2 / 9.5); g.fillStyle = pal.ink0; g.fill(new Path2D(PH_HOLO_GLYPH[k]), 'evenodd'); g.restore();
    } });
  }
  items.sort((p, q) => p.z - q.z); for (const it of items) it.f();
}

// A message flies from whoever spoke to the fountain (sim.ep holds {k, t0} from estate_chat.js).
function phHoloMessages(K){
  const { g, P, S, COL, heads, fh } = K;
  const nw = performance.now(); S.ep = (S.ep || []).filter(p => nw - p.t0 < 1100);
  const ft = P(0, fh, -.6);
  for (const p of S.ep) { const hd = heads[p.k]; if (!hd) continue; const u = (nw - p.t0) / 1100, mx = (hd[0] + ft[0]) / 2, my = Math.min(hd[1], ft[1]) - 50, q = 1 - u, x = q * q * hd[0] + 2 * q * u * mx + u * u * ft[0], y = q * q * hd[1] + 2 * q * u * my + u * u * ft[1];
    g.globalAlpha = .5; g.strokeStyle = COL[p.k]; g.lineWidth = 1; g.beginPath(); g.moveTo(hd[0], hd[1]); g.quadraticCurveTo(mx, my, ft[0], ft[1]); g.stroke(); g.globalAlpha = 1;
    g.fillStyle = K.WH; g.shadowColor = COL[p.k]; g.shadowBlur = 16; g.beginPath(); g.arc(x, y, 3.5, 0, 7); g.fill(); g.shadowBlur = 0; }
}

// The mockup's labels: agents first, then buildings, grounds, rooms; a label that would overlap is dropped.
function phHoloLabels(K){
  const { g, W, H, P, S, pal, COL, BC, heads, dense, gr } = K;
  const FT = pal.sans, FD = pal.display, used = K.used = [];
  const free = (x, y, w, h) => { if (x < 2 || x + w > W - 2 || y < 2 || y + h > H - 2) return false; for (const u of used) if (x < u[0] + u[2] && x + w > u[0] && y < u[1] + u[3] && y + h > u[1]) return false; return true; };
  g.textBaseline = 'middle';
  for (const k of PH_EST_AGENTS) { const ag = S.agents[k], hd = heads[k], l1 = PH_EST_NAME[k], l2 = phEstPlain(ag.task || 'idle');
    if (hd[0] < 8 || hd[0] > W - 8 || hd[1] < 8 || hd[1] > H - 8) continue;
    g.font = '500 12px ' + FT; const w2 = g.measureText(l2).width; g.font = '600 12.5px ' + FT; const w = Math.max(g.measureText(l1).width, w2) + 12;
    let lx = hd[0] + 13, ly = hd[1] - 15; if (lx + w > W - 2) lx = hd[0] - 13 - w; if (!free(lx, ly, w, 30)) ly -= 24;
    lx = Math.max(2, Math.min(lx, W - 2 - w)); ly = Math.max(2, Math.min(ly, H - 32));
    used.push([lx, ly, w, 30]); used.push([hd[0] - 11, hd[1] - 11, 22, 22]);
    g.globalAlpha = .72; g.fillStyle = pal.plate; g.fillRect(lx, ly, w, 30); g.globalAlpha = 1; g.fillStyle = COL[k]; g.fillRect(lx, ly, 2, 30);
    g.textAlign = 'left'; g.fillStyle = pal.text; g.fillText(l1, lx + 7, ly + 9); g.font = '500 12px ' + FT; g.fillStyle = COL[k]; g.fillText(l2, lx + 7, ly + 22); }
  g.textAlign = 'center';
  for (const [nm, x, y, z, b] of [['THE MANOR', -1.3, 2.05, -2.8, 'm'], ['THE WING', 3.65, 1.75, -.6, 'w'], ['THE LIBRARY', -3.65, 2.75, -2.1, 'l'], ['THE PRECINCT', 0, 2.3, 4.12, 'p']]) {
    const p = P(x, y, z); g.font = '400 ' + (dense ? 11 : 9.5) + 'px ' + FD; const w = g.measureText(nm).width + 8; if (!free(p[0] - w / 2, p[1] - 8, w, 16)) continue; used.push([p[0] - w / 2, p[1] - 8, w, 16]);
    g.globalAlpha = .7; g.fillStyle = pal.plate; g.fillRect(p[0] - w / 2, p[1] - 9, w, 18); g.globalAlpha = 1; g.fillStyle = BC[b]; g.fillRect(p[0] - w / 2, p[1] + 8, w, 1.5);
    g.fillStyle = b === 'p' ? K.WH : BC[b]; g.fillText(nm, p[0], p[1]); }
  phHoloPlaces(K, free);
}

// Grounds and rooms: the name, and under it the live reading when the ground has a source.
function phHoloPlaces(K, free){
  const { g, P, pal, COL, occ, dense, gr, used } = K;
  const L = PH_EST_R.filter(r => r.a && !occ[r.id]).map(r => ({ r, p: P(r.a[0], r.a[1], r.a[2]) })).sort((u, v) => (v.r.spot ? 10 : 0) + v.p[2] - (u.r.spot ? 10 : 0) - u.p[2]);
  let left = dense ? 99 : 7;
  for (const { r, p } of L) {
    if (left < 1) break;
    const val = gr[r.id] && gr[r.id].value, two = !!val, col = r.own ? COL[r.own] : K.HOLO;
    g.font = '500 12px ' + pal.sans; const w2 = two ? g.measureText(val).width : 0; g.font = '600 12px ' + pal.sans; const w = Math.max(g.measureText(r.id).width, w2) + 10, h = two ? 30 : 17, x = p[0] - w / 2, y = p[1] - h - 4;
    if (!dense && !r.spot && p[2] < 0) continue;
    if (!free(x, y, w, h)) continue; used.push([x, y, w, h]); left--;
    g.globalAlpha = .6; g.strokeStyle = col; g.lineWidth = 1; g.beginPath(); g.moveTo(p[0], p[1] - 4); g.lineTo(p[0], p[1] + 3); g.stroke();
    g.globalAlpha = .6; g.fillStyle = pal.plate; g.fillRect(x, y, w, h); g.globalAlpha = 1;
    g.fillStyle = pal.text; g.fillText(r.id, p[0], y + 9); if (two) { g.font = '500 12px ' + pal.sans; g.fillStyle = col; g.fillText(val, p[0], y + 22); }
  }
  const tk = gr.Base && gr.Base.value;
  if (tk) { const p = P(0, 0, K.ZC + 7.05); g.font = '500 12px ' + pal.sans; const w = g.measureText(tk).width + 10, x = p[0] - w / 2, y = p[1] + 6; if (free(x, y, w, 17)) { g.fillStyle = K.HOLO; g.fillText(tk, p[0], y + 9); } }
}

// One frame, back to front: base, grounds, buildings, walkers, then the words.
function phHoloDraw(g, o){
  const K = phHoloKit(g, o);
  phHoloBase(K); phHoloGrounds(K); phHoloRooms(K);
  phHoloManor(K); phHoloWing(K); phHoloLibrary(K); phHoloPrecinct(K); phHoloFountain(K);
  phHoloAgents(K); phHoloMessages(K); phHoloLabels(K);
}
