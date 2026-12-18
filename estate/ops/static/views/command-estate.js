// The Estate, live: the 3D wireframe house on the Command page.
//
// Two wings of four rooms each stand either side of a corridor, with your
// in-tray in the middle of it. This file only draws what it is given: the page
// script reads the server and passes the `estate` object to cmdEstSet(). It
// does four things:
//
//   1. turns the house, one turn about every 24 s, and lets a pointer drag it.
//      Under prefers-reduced-motion it stands still, and still drags.
//   2. puts each agent's red dot in his room, glides it when the room changes,
//      and draws his trail and each new spark between rooms.
//   3. lights a room only while an active agent is in it, with what he is
//      doing. Otherwise the room shows the server's idle text, or its name only.
//   4. places the labels so that no two overlap (cmdEstPlaceLabels).
//
// Every colour and face is an --estate-* token from design/estate.css.
//
// Classic script, shared global scope: every top-level name starts with cmdEst or CMD_EST.

const CMD_EST_W = 432;
const CMD_EST_H = 395;
const CMD_EST_TURN = .26;        // radians a second: a full turn in about 24 s
const CMD_EST_START = .5;        // the yaw of the first frame, and the still one
const CMD_EST_DRAG = .01;        // radians for each pixel dragged
const CMD_EST_GLIDE_MS = 550;
const CMD_EST_SPARK_MS = 1200;
const CMD_EST_PITCH = .56;       // how far we look down on the house
const CMD_EST_SCALE = 70;        // canvas pixels to one unit of the house
const CMD_EST_EYE = 11;          // the viewer's distance, for a little perspective
const CMD_EST_TRAY = "Your in-tray";
const CMD_EST_TRAY_MAX = 1.5;    // the tallest the in-tray grows, however much waits
const CMD_EST_LOW = .26;         // the height of a dark room
const CMD_EST_TALL = .78;        // the height of a lit one

// Each wing is a side of the corridor; its rooms run along it, back to front.
const CMD_EST_WINGS = {
  a: {side: -1, title: "The Manor", colour: "alfred"},
  f: {side: 1, title: "The Wing", colour: "fox"},
};
const CMD_EST_ROOMS = [
  {name: "Strongroom", wing: "a", z: -1.29},
  {name: "Sorting room", wing: "a", z: -.43},
  {name: "Briefing room", wing: "a", z: .43},
  {name: "Office", wing: "a", z: 1.29},
  {name: "Reference room", wing: "f", z: -1.29},
  {name: "Drafting room", wing: "f", z: -.43},
  {name: "Workshop", wing: "f", z: .43},
  {name: "Inspection bay", wing: "f", z: 1.29},
];
const CMD_EST_INNER = .42;       // from the middle of the corridor to a room's door
const CMD_EST_OUTER = 1.42;      // and to its outer wall
const CMD_EST_DEPTH = .4;        // half a room, along the corridor
const CMD_EST_END = 1.85;        // half the corridor

// The places in the corridor. A room name nobody drew lands at the front.
const CMD_EST_PLACES = {
  "Front door": {x: 0, z: CMD_EST_END},
  "Master switch": {x: 0, z: -CMD_EST_END},
  [CMD_EST_TRAY]: {x: 0, z: 0},
  "The Library": {x: .7, z: -2.3},
  "The Precinct": {x: -.7, z: 2.3},
};
// Donna's and Gordon's towers, three floors each: the floors are the wall
// between stages (her Reading room, Editor's desk and Shelf; his Evidence
// room, Bench and Records). Hers stands behind the Wing, away from the
// Strongroom; his at the front, by your in-tray.
const CMD_EST_TOWERS = [
  {name: "The Library", agent: "oracle", colour: "donna", floors: 3},
  {name: "The Precinct", agent: "gordon", colour: "gordon", floors: 3},
];
const CMD_EST_FLOOR = .3;        // one floor of a tower
const CMD_EST_TOWER = .26;       // half a tower's side
const CMD_EST_AGENTS = [
  {key: "alfred", name: "Alfred", icon: "bowtie", nudge: -.17},
  {key: "fox", name: "Fox", icon: "nut", nudge: .17},
  {key: "oracle", name: "Donna", icon: "cat", nudge: 0, look: "donna"},
  {key: "gordon", name: "Gordon", icon: "shield", nudge: 0, look: "gordon"},
];
const CMD_EST_TOKENS = {
  line: "--estate-line", ink: "--estate-ink", muted: "--estate-muted", dim: "--estate-dim",
  highlight: "--estate-highlight", alfred: "--estate-alfred", fox: "--estate-fox",
  donna: "--estate-donna", gordon: "--estate-gordon",
  dot: "--estate-dot", ring: "--estate-dot-ring", ground: "--estate-ground-colour",
  display: "--estate-face-display", text: "--estate-face-text",
};

// What is on screen. It outlives a mount, so coming back to the page does not
// replay a spark that has already flown.
const cmdEstView = {
  canvas: null, ctx: null, frame: 0, still: null,
  estate: null, glides: {}, sparks: [], seen: new Set(),
  turned: 0, drag: null, began: 0,
  look: null, lookAt: 0, ratio: 0,
};

function cmdEstNow(){ return performance.now(); }

function cmdEstReduced(){ return !!(cmdEstView.still && cmdEstView.still.matches); }

// ---- places ----------------------------------------------------------------

function cmdEstRoom(name){ return CMD_EST_ROOMS.find(r => r.name === name) || null; }

// The middle of a room's floor, or a spot in the corridor.
function cmdEstSpot(name){
  const room = cmdEstRoom(name);
  if (room) return {x: CMD_EST_WINGS[room.wing].side * (CMD_EST_INNER + CMD_EST_OUTER) / 2, z: room.z};
  return CMD_EST_PLACES[name] || CMD_EST_PLACES["Front door"];
}

function cmdEstTrayHeight(waiting){
  const n = Math.max(0, Number(waiting) || 0);
  return Math.min(CMD_EST_TRAY_MAX, n ? .25 + n * .16 : .08);
}

// ---- the state -------------------------------------------------------------

// Where an agent's dot is now: part of the way along his last glide.
function cmdEstAt(glide, now){
  const p = cmdEstReduced() ? 1 : Math.min(1, Math.max(0, (now - glide.start) / CMD_EST_GLIDE_MS));
  const e = p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
  return {x: glide.from.x + (glide.to.x - glide.from.x) * e, z: glide.from.z + (glide.to.z - glide.from.z) * e};
}

function cmdEstSet(estate){
  const next = estate || {};
  const now = cmdEstNow();
  CMD_EST_AGENTS.forEach(({key}) => {
    const agent = next.agents && next.agents[key];
    if (!agent || !agent.room){ delete cmdEstView.glides[key]; return; }
    const glide = cmdEstView.glides[key];
    if (glide && glide.room === agent.room) return;
    const to = cmdEstSpot(agent.room);
    cmdEstView.glides[key] = {room: agent.room, from: glide ? cmdEstAt(glide, now) : to, to, start: now};
  });
  (next.sparks || []).forEach(spark => {
    const id = String(spark.ts);
    if (cmdEstView.seen.has(id)) return;
    cmdEstView.seen.add(id);
    if (cmdEstReduced()) return;
    const end = (who, room) => cmdEstSpot(who === CMD_EST_TRAY ? CMD_EST_TRAY : room || who);
    cmdEstView.sparks.push({
      from: end(spark.from, spark.from_room), to: end(spark.to, spark.to_room),
      colour: spark.from === "fox" ? "fox" : "highlight", start: null,
    });
  });
  cmdEstView.estate = next;
  cmdEstDescribe();
}

// The canvas in words, for a screen reader.
function cmdEstDescribe(){
  const canvas = cmdEstView.canvas;
  if (!canvas) return;
  const estate = cmdEstView.estate;
  const said = ["The Estate."];
  if (estate){
    CMD_EST_AGENTS.forEach(({key, name}) => {
      const agent = estate.agents && estate.agents[key];
      if (agent && agent.room) said.push(`${name}: ${agent.room}.`);
    });
    if (estate.waiting != null) said.push(`Waiting in your in-tray: ${estate.waiting}.`);
  }
  const label = said.join(" ");
  if (canvas.getAttribute("aria-label") !== label) canvas.setAttribute("aria-label", label);
}

// ---- labels ----------------------------------------------------------------

// Moves rectangles {x, y, w, h, priority} so that no two overlap. Higher
// priority is placed first and so moves least. A label is only nudged up or
// down (after being clamped inside the canvas); one with no free place near
// where it wanted to be comes back with hidden: true. Returns copies, in the
// order given.
function cmdEstPlaceLabels(labels, width, height){
  const gap = 2;
  const reach = 90;              // further than this and a label has lost its room
  const placed = [];
  const out = labels.map(label => Object.assign({}, label, {hidden: true}));
  const order = out.map((_, i) => i)
    .sort((i, j) => (out[j].priority || 0) - (out[i].priority || 0) || i - j);
  order.forEach(i => {
    const box = out[i];
    if (box.w > width || box.h > height) return;
    const x = Math.min(Math.max(box.x, 0), width - box.w);
    const wanted = Math.min(Math.max(box.y, 0), height - box.h);
    const beside = placed.filter(p => x < p.x + p.w && p.x < x + box.w);
    // The nearest free place is where it wanted to be, or against the top or
    // bottom edge of a label already there.
    const tries = [wanted];
    beside.forEach(p => tries.push(p.y - box.h - gap, p.y + p.h + gap));
    const free = tries
      .filter(y => y >= 0 && y <= height - box.h && Math.abs(y - wanted) <= reach)
      .filter(y => beside.every(p => y + box.h <= p.y || y >= p.y + p.h))
      .sort((a, b) => Math.abs(a - wanted) - Math.abs(b - wanted));
    if (!free.length) return;
    box.x = x;
    box.y = free[0];
    box.hidden = false;
    placed.push(box);
  });
  return out;
}

// ---- drawing ---------------------------------------------------------------

// The tokens, read from the page once a second and not once a stroke.
function cmdEstLook(now){
  if (cmdEstView.look && now - cmdEstView.lookAt < 1000) return cmdEstView.look;
  const css = getComputedStyle(cmdEstView.canvas);
  const look = {};
  Object.keys(CMD_EST_TOKENS).forEach(k => { look[k] = css.getPropertyValue(CMD_EST_TOKENS[k]).trim(); });
  cmdEstView.look = look;
  cmdEstView.lookAt = now;
  return look;
}

function cmdEstSize(){
  const ratio = window.devicePixelRatio || 1;
  if (ratio === cmdEstView.ratio) return;
  cmdEstView.ratio = ratio;
  cmdEstView.canvas.width = Math.round(CMD_EST_W * ratio);
  cmdEstView.canvas.height = Math.round(CMD_EST_H * ratio);
  cmdEstView.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}

// A point of the house (x across, y up, z along the corridor) on the canvas.
function cmdEstProject(yaw, x, y, z){
  const across = x * Math.cos(yaw) - z * Math.sin(yaw);
  const near = x * Math.sin(yaw) + z * Math.cos(yaw);
  const depth = near * Math.cos(CMD_EST_PITCH) + y * Math.sin(CMD_EST_PITCH);
  const k = CMD_EST_SCALE * CMD_EST_EYE / (CMD_EST_EYE - depth);
  return {
    x: CMD_EST_W / 2 + across * k,
    y: CMD_EST_H * .56 + (near * Math.sin(CMD_EST_PITCH) - y * Math.cos(CMD_EST_PITCH)) * k,
    depth,
  };
}

function cmdEstPath(points, close){
  const ctx = cmdEstView.ctx;
  ctx.beginPath();
  points.forEach((p, i) => i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y));
  if (close) ctx.closePath();
}

// A wireframe box on the floor. A lit one is filled and glows.
function cmdEstBox(yaw, x0, x1, z0, z1, h, colour, lit){
  const ctx = cmdEstView.ctx;
  const corners = [[x0, z0], [x1, z0], [x1, z1], [x0, z1]];
  const floor = corners.map(([x, z]) => cmdEstProject(yaw, x, 0, z));
  const top = corners.map(([x, z]) => cmdEstProject(yaw, x, h, z));
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.fillStyle = colour;
  ctx.lineWidth = 1;
  if (lit){
    ctx.globalAlpha = .1;
    floor.forEach((p, i) => {
      const j = (i + 1) % 4;
      cmdEstPath([p, floor[j], top[j], top[i]], true);
      ctx.fill();
    });
    cmdEstPath(top, true);
    ctx.fill();
    ctx.shadowColor = colour;
    ctx.shadowBlur = 12;
  }
  ctx.globalAlpha = lit ? .95 : .34;
  cmdEstPath(floor, true);
  ctx.stroke();
  cmdEstPath(top, true);
  ctx.stroke();
  floor.forEach((p, i) => { cmdEstPath([p, top[i]], false); ctx.stroke(); });
  ctx.restore();
}

// Who is working in this room right now.
function cmdEstWorking(name){
  const agents = (cmdEstView.estate && cmdEstView.estate.agents) || {};
  return CMD_EST_AGENTS.map(a => agents[a.key]).filter(a => a && a.active && a.room === name);
}

function cmdEstHouse(yaw, look){
  // the corridor's floor
  cmdEstBox(yaw, -CMD_EST_INNER + .08, CMD_EST_INNER - .08, -CMD_EST_END - .15, CMD_EST_END + .15,
    0, look.dim, false);
  const parts = CMD_EST_ROOMS.map(room => {
    const wing = CMD_EST_WINGS[room.wing];
    const lit = cmdEstWorking(room.name).length > 0;
    const xs = [wing.side * CMD_EST_INNER, wing.side * CMD_EST_OUTER].sort((a, b) => a - b);
    return {
      depth: cmdEstProject(yaw, (xs[0] + xs[1]) / 2, 0, room.z).depth,
      draw: () => cmdEstBox(yaw, xs[0], xs[1], room.z - CMD_EST_DEPTH, room.z + CMD_EST_DEPTH,
        lit ? CMD_EST_TALL : CMD_EST_LOW, lit ? look[wing.colour] : look.line, lit),
    };
  });
  const waiting = cmdEstView.estate ? Number(cmdEstView.estate.waiting) || 0 : 0;
  parts.push({
    depth: cmdEstProject(yaw, 0, 0, 0).depth,
    draw: () => cmdEstBox(yaw, -.22, .22, -.22, .22, cmdEstTrayHeight(waiting), look.highlight, waiting > 0),
  });
  CMD_EST_TOWERS.forEach(tower => {
    const at = CMD_EST_PLACES[tower.name];
    const lit = cmdEstWorking(tower.name).length > 0;
    parts.push({
      depth: cmdEstProject(yaw, at.x, 0, at.z).depth,
      draw: () => {
        for (let f = 0; f < tower.floors; f++){
          cmdEstBox(yaw, at.x - CMD_EST_TOWER, at.x + CMD_EST_TOWER, at.z - CMD_EST_TOWER, at.z + CMD_EST_TOWER,
            CMD_EST_FLOOR * (f + 1), lit ? look[tower.colour] : look[tower.colour], lit);
        }
      },
    });
  });
  parts.sort((a, b) => a.depth - b.depth).forEach(p => p.draw());
}

// Each agent's icon, drawn on his or her disc: Alfred a bow tie, Fox a hex
// nut, Donna a cat's head, Gordon a shield. Size is the disc's radius.
function cmdEstIcon(icon, x, y, r){
  const ctx = cmdEstView.ctx;
  const u = r * .55;
  ctx.beginPath();
  if (icon === "bowtie"){
    ctx.moveTo(x, y); ctx.lineTo(x - u, y - u * .7); ctx.lineTo(x - u, y + u * .7); ctx.closePath();
    ctx.moveTo(x, y); ctx.lineTo(x + u, y - u * .7); ctx.lineTo(x + u, y + u * .7); ctx.closePath();
    ctx.fill();
    ctx.beginPath(); ctx.arc(x, y, u * .25, 0, Math.PI * 2); ctx.fill();
  } else if (icon === "nut"){
    for (let i = 0; i < 6; i++){
      const a = Math.PI / 6 + i * Math.PI / 3;
      i ? ctx.lineTo(x + u * Math.cos(a), y + u * Math.sin(a)) : ctx.moveTo(x + u * Math.cos(a), y + u * Math.sin(a));
    }
    ctx.closePath();
    ctx.moveTo(x + u * .42, y);
    ctx.arc(x, y, u * .42, 0, Math.PI * 2, true);
    ctx.fill("evenodd");
  } else if (icon === "cat"){
    ctx.arc(x, y + u * .15, u * .7, 0, Math.PI * 2);
    ctx.moveTo(x - u * .7, y - u * .05); ctx.lineTo(x - u * .6, y - u); ctx.lineTo(x - u * .1, y - u * .5);
    ctx.moveTo(x + u * .7, y - u * .05); ctx.lineTo(x + u * .6, y - u); ctx.lineTo(x + u * .1, y - u * .5);
    ctx.fill();
  } else {
    ctx.moveTo(x, y - u); ctx.lineTo(x + u * .8, y - u * .6); ctx.lineTo(x + u * .7, y + u * .2);
    ctx.quadraticCurveTo(x + u * .4, y + u * .8, x, y + u);
    ctx.quadraticCurveTo(x - u * .4, y + u * .8, x - u * .7, y + u * .2);
    ctx.lineTo(x - u * .8, y - u * .6); ctx.closePath();
    ctx.fill();
  }
}

// The dotted line through the rooms an agent has been in, ending at his dot.
function cmdEstTrails(yaw, look, now){
  const ctx = cmdEstView.ctx;
  CMD_EST_AGENTS.forEach(({key, nudge}) => {
    const glide = cmdEstView.glides[key];
    if (!glide) return;
    const agent = cmdEstView.estate.agents[key];
    const been = (agent.trail || []).slice(-4);
    // the trail may or may not end with the room he is in now
    if (been[been.length - 1] === agent.room) been.pop();
    const points = been.map(cmdEstSpot).concat(cmdEstAt(glide, now))
      .map(s => cmdEstProject(yaw, s.x + nudge, .03, s.z));
    if (points.length < 2) return;
    ctx.save();
    ctx.strokeStyle = look[key];
    ctx.globalAlpha = .7;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([2, 4]);
    cmdEstPath(points, false);
    ctx.stroke();
    ctx.restore();
  });
}

// A point of light that crosses from one place to another, once.
function cmdEstSparks(yaw, look, now){
  const ctx = cmdEstView.ctx;
  cmdEstView.sparks = cmdEstView.sparks.filter(s => s.start === null || now - s.start < CMD_EST_SPARK_MS);
  if (cmdEstReduced()){ cmdEstView.sparks = []; return; }
  cmdEstView.sparks.forEach(s => {
    if (s.start === null) s.start = now;      // it starts when it is first drawn
    const p = (now - s.start) / CMD_EST_SPARK_MS;
    const at = cmdEstProject(yaw, s.from.x + (s.to.x - s.from.x) * p,
      .4 + Math.sin(Math.PI * p) * .8, s.from.z + (s.to.z - s.from.z) * p);
    ctx.save();
    ctx.fillStyle = look[s.colour];
    ctx.shadowColor = look[s.colour];
    ctx.shadowBlur = 14;
    ctx.beginPath();
    ctx.arc(at.x, at.y, 3, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  });
}

// Each agent's icon on a disc in his or her own colour.
function cmdEstDots(yaw, look, now, t){
  const ctx = cmdEstView.ctx;
  CMD_EST_AGENTS.forEach(({key, icon, nudge, look: colour}, i) => {
    const glide = cmdEstView.glides[key];
    if (!glide) return;
    const agent = cmdEstView.estate.agents[key];
    const spot = cmdEstAt(glide, now);
    const moving = !cmdEstReduced() && agent.active;
    const bob = moving ? Math.sin(t * 3 + i * 2) * .05 : 0;
    // above the in-tray when he is standing at it
    const tower = CMD_EST_TOWERS.find(w => w.name === glide.room);
    const base = glide.room === CMD_EST_TRAY
      ? cmdEstTrayHeight(cmdEstView.estate.waiting) + .22
      : tower ? CMD_EST_FLOOR * tower.floors + .25 : .4;
    const disc = look[colour || key];
    const at = cmdEstProject(yaw, spot.x + nudge, base + bob, spot.z);
    ctx.save();
    if (moving){
      const pulse = (t * .8 + i * .5) % 1;
      ctx.globalAlpha = 1 - pulse;
      ctx.strokeStyle = disc;
      ctx.beginPath();
      ctx.arc(at.x, at.y, 8 + pulse * 9, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
    ctx.beginPath();
    ctx.arc(at.x, at.y, 10, 0, Math.PI * 2);
    ctx.fillStyle = disc;
    ctx.shadowColor = disc;
    ctx.shadowBlur = 10;
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = look.ground;
    cmdEstIcon(icon, at.x, at.y, 10);
    ctx.restore();
  });
}

// Text cut to a width, with an ellipsis when it does not fit.
function cmdEstFit(text, max){
  const ctx = cmdEstView.ctx;
  if (ctx.measureText(text).width <= max) return text;
  let cut = text;
  while (cut && ctx.measureText(cut + "…").width > max) cut = cut.slice(0, -1);
  return cut + "…";
}

// One label: its lines measured, and where it would like to sit. `align` is
// which edge of the text meets (ax, ay): left, right or center.
function cmdEstLabel(lines, ax, ay, align, priority, alpha){
  const ctx = cmdEstView.ctx;
  let w = 0;
  let h = 0;
  const set = lines.map(line => {
    ctx.font = line.font;
    const text = cmdEstFit(line.text, 128);
    w = Math.max(w, Math.ceil(ctx.measureText(text).width));
    h += line.size + 3;
    return Object.assign({}, line, {text});
  });
  const x = align === "left" ? ax : align === "right" ? ax - w : ax - w / 2;
  return {x, y: ay - h / 2, w, h, priority, lines: set, align, alpha, ax, ay};
}

function cmdEstLabels(yaw, look){
  const estate = cmdEstView.estate || {};
  const rooms = estate.rooms || [];
  // 0 when we look down the corridor and the wings hide each other, 1 when
  // they stand clear to left and right.
  const la = Math.min(1, Math.max(0, (Math.abs(Math.cos(yaw)) - .2) / .35));
  const sideOf = wing => CMD_EST_WINGS[wing].side * Math.cos(yaw) < 0 ? -1 : 1;
  const labels = [];
  CMD_EST_ROOMS.forEach(room => {
    const working = cmdEstWorking(room.name);
    const lit = working.length > 0;
    const given = rooms.find(r => r.name === room.name);
    const said = lit ? working.map(a => a.doing) : [given && given.idle];
    const lines = [{text: room.name, size: 12, font: `600 12px ${look.text}`, colour: lit ? look.alfred : look.muted}];
    said.filter(Boolean).forEach(text => lines.push(
      {text: String(text), size: 11, font: `500 11px ${look.text}`, colour: lit ? look.highlight : look.dim}));
    const wing = CMD_EST_WINGS[room.wing];
    const at = cmdEstProject(yaw, wing.side * CMD_EST_OUTER, lit ? CMD_EST_TALL : CMD_EST_LOW, room.z);
    const side = sideOf(room.wing);
    labels.push(cmdEstLabel(lines, at.x + side * 10, at.y, side < 0 ? "right" : "left",
      lit ? 3 : 0, lit ? Math.max(la, .6) : la));
  });
  Object.keys(CMD_EST_WINGS).forEach(key => {
    const wing = CMD_EST_WINGS[key];
    const at = cmdEstProject(yaw, wing.side * CMD_EST_OUTER, 0, 0);
    const side = sideOf(key);
    labels.push(cmdEstLabel(
      [{text: wing.title, size: 11, font: `600 11px ${look.display}`, colour: look[wing.colour]}],
      side < 0 ? 8 : CMD_EST_W - 8, at.y - 105, side < 0 ? "left" : "right", 1, la));
  });
  CMD_EST_TOWERS.forEach(tower => {
    const spot = CMD_EST_PLACES[tower.name];
    const top = cmdEstProject(yaw, spot.x, CMD_EST_FLOOR * tower.floors, spot.z);
    labels.push(cmdEstLabel(
      [{text: tower.name, size: 11, font: `600 11px ${look.display}`, colour: look[tower.colour]}],
      top.x, top.y - 24, "center", 1, la));
  });
  const lines = [{text: CMD_EST_TRAY, size: 12, font: `600 12px ${look.text}`, colour: look.ink}];
  if (estate.waiting != null) lines.push(
    {text: `${estate.waiting} waiting`, size: 11, font: `500 11px ${look.text}`, colour: look.highlight});
  const tray = cmdEstProject(yaw, 0, cmdEstTrayHeight(estate.waiting), 0);
  labels.push(cmdEstLabel(lines, tray.x, tray.y - 36, "center", 2, 1));
  return labels;
}

function cmdEstDrawLabels(yaw, look){
  const ctx = cmdEstView.ctx;
  // a faded-out label takes no space from the others
  const shown = cmdEstLabels(yaw, look).filter(l => l.alpha > .05);
  cmdEstPlaceLabels(shown, CMD_EST_W, CMD_EST_H).forEach(label => {
    if (label.hidden) return;
    const x = label.align === "left" ? label.x : label.align === "right" ? label.x + label.w : label.x + label.w / 2;
    ctx.save();
    ctx.globalAlpha = label.alpha;
    ctx.textAlign = label.align;
    ctx.textBaseline = "top";
    // a halo of the ground keeps the words readable over the wireframe
    ctx.shadowColor = look.ground;
    ctx.shadowBlur = 4;
    let y = label.y;
    label.lines.forEach(line => {
      ctx.font = line.font;
      ctx.fillStyle = line.colour;
      ctx.fillText(line.text, x, y + 1);
      y += line.size + 3;
    });
    ctx.restore();
  });
}

function cmdEstDraw(now){
  const t = cmdEstReduced() ? 0 : (now - cmdEstView.began) / 1000;
  const yaw = CMD_EST_START + t * CMD_EST_TURN + cmdEstView.turned;
  const look = cmdEstLook(now);
  cmdEstSize();
  cmdEstView.ctx.clearRect(0, 0, CMD_EST_W, CMD_EST_H);
  cmdEstHouse(yaw, look);
  if (cmdEstView.estate){
    cmdEstTrails(yaw, look, now);
    cmdEstSparks(yaw, look, now);
    cmdEstDots(yaw, look, now, t);
  }
  cmdEstDrawLabels(yaw, look);
}

// ---- the canvas ------------------------------------------------------------

// Turn the house by hand.
function cmdEstDragging(canvas){
  const end = () => { cmdEstView.drag = null; canvas.style.cursor = "grab"; };
  canvas.style.cursor = "grab";
  canvas.style.touchAction = "none";
  canvas.addEventListener("pointerdown", e => {
    cmdEstView.drag = {x: e.clientX, turned: cmdEstView.turned};
    canvas.setPointerCapture(e.pointerId);
    canvas.style.cursor = "grabbing";
  });
  canvas.addEventListener("pointermove", e => {
    if (cmdEstView.drag) cmdEstView.turned = cmdEstView.drag.turned + (e.clientX - cmdEstView.drag.x) * CMD_EST_DRAG;
  });
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
}

function cmdEstMount(canvas){
  if (!canvas) return;
  cancelAnimationFrame(cmdEstView.frame);
  // the same canvas keeps its handlers
  if (cmdEstView.canvas !== canvas) cmdEstDragging(canvas);
  cmdEstView.canvas = canvas;
  cmdEstView.ctx = canvas.getContext("2d");
  cmdEstView.still = window.matchMedia("(prefers-reduced-motion: reduce)");
  cmdEstView.began = cmdEstNow();
  cmdEstView.drag = null;
  cmdEstView.look = null;
  cmdEstView.ratio = 0;
  canvas.style.width = `${CMD_EST_W}px`;
  canvas.style.maxWidth = "100%";
  canvas.style.height = "auto";
  canvas.setAttribute("role", "img");
  cmdEstDescribe();
  const tick = () => {
    // the page has moved on: stop, so a house nobody sees costs nothing
    if (!canvas.isConnected) return;
    cmdEstDraw(cmdEstNow());
    cmdEstView.frame = requestAnimationFrame(tick);
  };
  cmdEstView.frame = requestAnimationFrame(tick);
}
