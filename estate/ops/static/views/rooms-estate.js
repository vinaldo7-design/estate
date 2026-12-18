// The Estate, step 5 of 7: the large 3D Estate on the Overview page (decision 0091).
//
// A sibling of views/command-estate.js, drawn larger and with the whole plan:
// Alfred's wing of four rooms and Fox's wing of five (the Winghop copy beside
// the Winghop) either side of a corridor that holds the Job board, the
// Logbook, the Master switch and your in-tray. This file only draws what it is
// given: views/rooms.js reads the server and passes the `estate` object (the
// one /api/command sends) to rmsEstSet(), and the picked room to rmsEstPick().
//
//   1. turns the house, one turn about every 24 s, and lets a pointer drag it,
//      or the left and right arrow keys turn it. Under prefers-reduced-motion
//      it stands still, and still drags.
//   2. puts each agent's location dot in his room, glides it when the room
//      changes, and draws his dotted trail and each new spark between rooms.
//   3. lights a room only while an active agent is in it, with what he is
//      doing; otherwise the room shows the server's idle text, or its name
//      only. The picked room is drawn lit and labelled as well.
//   4. places the labels through cmdEstPlaceLabels (views/command-estate.js,
//      a pure function) so that no two overlap.
//
// It keeps its own state, rmsEstView, and never touches the Command canvas's.
// Every colour and face is an --estate-* token from design/estate.css.
//
// Classic script, shared global scope: every top-level name starts with rmsEst or RMS_EST.

const RMS_EST_W = 694;
const RMS_EST_H = 636;
const RMS_EST_TURN = .26;        // radians a second: a full turn in about 24 s
const RMS_EST_START = .5;        // the yaw of the first frame, and the still one
const RMS_EST_DRAG = .01;        // radians for each pixel dragged
const RMS_EST_KEY_TURN = .2;     // radians for each press of an arrow key
const RMS_EST_GLIDE_MS = 550;
const RMS_EST_SPARK_MS = 1200;
const RMS_EST_PITCH = .56;       // how far we look down on the house
const RMS_EST_SCALE = 92;        // canvas pixels to one unit of the house
const RMS_EST_EYE = 11;          // the viewer's distance, for a little perspective
const RMS_EST_TRAY = "Your in-tray";
const RMS_EST_TRAY_MAX = 1.5;    // the tallest the in-tray grows, however much waits
const RMS_EST_LOW = .26;         // the height of a dark room
const RMS_EST_TALL = .78;        // the height of a lit one
const RMS_EST_BOX_LOW = .16;     // the height of a dark corridor box
const RMS_EST_BOX_TALL = .5;     // and of a lit one

const RMS_EST_WINGS = {
  a: {side: -1, title: "The Manor", colour: "alfred"},
  f: {side: 1, title: "The Wing", colour: "fox"},
};
// Each wing's rooms run along the corridor, back to front.
const RMS_EST_ROOMS = [
  {name: "Strongroom", wing: "a", z: -1.2},
  {name: "Sorting room", wing: "a", z: -.4},
  {name: "Briefing room", wing: "a", z: .4},
  {name: "Office", wing: "a", z: 1.2},
  {name: "Reference room", wing: "f", z: -1.6},
  {name: "Drafting room", wing: "f", z: -.8},
  {name: "Workshop", wing: "f", z: 0},
  {name: "Workshop copy", wing: "f", z: .8},
  {name: "Inspection bay", wing: "f", z: 1.6},
];
const RMS_EST_INNER = .42;       // from the middle of the corridor to a room's door
const RMS_EST_OUTER = 1.42;      // and to its outer wall
const RMS_EST_DEPTH = .35;       // half a room, along the corridor
const RMS_EST_END = 2.05;        // half the corridor

// The boxes standing in the corridor, and their half size.
const RMS_EST_BOXES = [
  {name: "Master switch", z: -1.75, half: .2},
  {name: "Job board", z: -.95, half: .2},
  {name: RMS_EST_TRAY, z: 0, half: .22},
  {name: "Logbook", z: .95, half: .2},
];
// A place with no box. A room name nobody drew lands at the front.
const RMS_EST_PLACES = {"Front door": {x: 0, z: RMS_EST_END}};
const RMS_EST_AGENTS = [
  {key: "alfred", name: "Alfred", letter: "A", nudge: -.17},
  {key: "fox", name: "Fox", letter: "F", nudge: .17},
];
const RMS_EST_TOKENS = {
  line: "--estate-line", ink: "--estate-ink", muted: "--estate-muted", dim: "--estate-dim",
  highlight: "--estate-highlight", alfred: "--estate-alfred", fox: "--estate-fox",
  dot: "--estate-dot", ring: "--estate-dot-ring", ground: "--estate-ground-colour",
  display: "--estate-face-display", text: "--estate-face-text",
};

// What is on screen. It outlives a mount, so coming back to the page does not
// replay a spark that has already flown.
const rmsEstView = {
  canvas: null, ctx: null, frame: 0, still: null,
  estate: null, pick: null, glides: {}, sparks: [], seen: new Set(),
  turned: 0, drag: null, began: 0,
  look: null, lookAt: 0, ratio: 0,
};

function rmsEstNow(){ return performance.now(); }

function rmsEstReduced(){ return !!(rmsEstView.still && rmsEstView.still.matches); }

// ---- places ----------------------------------------------------------------

function rmsEstRoom(name){ return RMS_EST_ROOMS.find(r => r.name === name) || null; }

function rmsEstBox(name){ return RMS_EST_BOXES.find(b => b.name === name) || null; }

// The middle of a room's floor, or a spot in the corridor.
function rmsEstSpot(name){
  const room = rmsEstRoom(name);
  if (room) return {x: RMS_EST_WINGS[room.wing].side * (RMS_EST_INNER + RMS_EST_OUTER) / 2, z: room.z};
  const box = rmsEstBox(name);
  if (box) return {x: 0, z: box.z};
  return RMS_EST_PLACES[name] || RMS_EST_PLACES["Front door"];
}

function rmsEstTrayHeight(waiting){
  const n = Math.max(0, Number(waiting) || 0);
  return Math.min(RMS_EST_TRAY_MAX, n ? .25 + n * .16 : .08);
}

// ---- the state -------------------------------------------------------------

// Where an agent's dot is now: part of the way along his last glide.
function rmsEstAt(glide, now){
  const p = rmsEstReduced() ? 1 : Math.min(1, Math.max(0, (now - glide.start) / RMS_EST_GLIDE_MS));
  const e = p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
  return {x: glide.from.x + (glide.to.x - glide.from.x) * e, z: glide.from.z + (glide.to.z - glide.from.z) * e};
}

function rmsEstSet(estate){
  const next = estate || {};
  const now = rmsEstNow();
  RMS_EST_AGENTS.forEach(({key}) => {
    const agent = next.agents && next.agents[key];
    if (!agent || !agent.room){ delete rmsEstView.glides[key]; return; }
    const glide = rmsEstView.glides[key];
    if (glide && glide.room === agent.room) return;
    const to = rmsEstSpot(agent.room);
    rmsEstView.glides[key] = {room: agent.room, from: glide ? rmsEstAt(glide, now) : to, to, start: now};
  });
  (next.sparks || []).forEach(spark => {
    const id = String(spark.ts);
    if (rmsEstView.seen.has(id)) return;
    rmsEstView.seen.add(id);
    if (rmsEstReduced()) return;
    const end = (who, room) => rmsEstSpot(who === RMS_EST_TRAY ? RMS_EST_TRAY : room || who);
    rmsEstView.sparks.push({
      from: end(spark.from, spark.from_room), to: end(spark.to, spark.to_room),
      colour: spark.from === "fox" ? "fox" : "highlight", start: null,
    });
  });
  rmsEstView.estate = estate || null;
  rmsEstDescribe();
}

// The room picked on the page: drawn lit and labelled.
function rmsEstPick(name){
  rmsEstView.pick = name == null || name === "" ? null : String(name);
}

// The canvas in words, for a screen reader.
function rmsEstDescribe(){
  const canvas = rmsEstView.canvas;
  if (!canvas) return;
  const estate = rmsEstView.estate;
  const said = ["The Estate, drawn in 3D. The left and right arrow keys turn it."];
  if (estate){
    RMS_EST_AGENTS.forEach(({key, name}) => {
      const agent = estate.agents && estate.agents[key];
      if (agent && agent.room) said.push(`${name} is in the ${agent.room}${agent.active && agent.doing ? `, ${agent.doing}` : ""}.`);
    });
    if (estate.waiting != null){
      const n = Number(estate.waiting) || 0;
      said.push(n === 1 ? "One thing waits in your in-tray." : `${n} things wait in your in-tray.`);
    }
  }
  const label = said.join(" ");
  if (canvas.getAttribute("aria-label") !== label) canvas.setAttribute("aria-label", label);
}

// ---- drawing ---------------------------------------------------------------

// The tokens, read from the page once a second and not once a stroke.
function rmsEstLook(now){
  if (rmsEstView.look && now - rmsEstView.lookAt < 1000) return rmsEstView.look;
  const css = getComputedStyle(rmsEstView.canvas);
  const look = {};
  Object.keys(RMS_EST_TOKENS).forEach(k => { look[k] = css.getPropertyValue(RMS_EST_TOKENS[k]).trim(); });
  rmsEstView.look = look;
  rmsEstView.lookAt = now;
  return look;
}

function rmsEstSize(){
  const ratio = window.devicePixelRatio || 1;
  if (ratio === rmsEstView.ratio) return;
  rmsEstView.ratio = ratio;
  rmsEstView.canvas.width = Math.round(RMS_EST_W * ratio);
  rmsEstView.canvas.height = Math.round(RMS_EST_H * ratio);
  rmsEstView.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}

// A point of the house (x across, y up, z along the corridor) on the canvas.
function rmsEstProject(yaw, x, y, z){
  const across = x * Math.cos(yaw) - z * Math.sin(yaw);
  const near = x * Math.sin(yaw) + z * Math.cos(yaw);
  const depth = near * Math.cos(RMS_EST_PITCH) + y * Math.sin(RMS_EST_PITCH);
  const k = RMS_EST_SCALE * RMS_EST_EYE / (RMS_EST_EYE - depth);
  return {
    x: RMS_EST_W / 2 + across * k,
    y: RMS_EST_H * .54 + (near * Math.sin(RMS_EST_PITCH) - y * Math.cos(RMS_EST_PITCH)) * k,
    depth,
  };
}

function rmsEstPath(points, close){
  const ctx = rmsEstView.ctx;
  ctx.beginPath();
  points.forEach((p, i) => i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y));
  if (close) ctx.closePath();
}

// A wireframe box on the floor. A lit one is filled and glows.
function rmsEstCube(yaw, x0, x1, z0, z1, h, colour, lit){
  const ctx = rmsEstView.ctx;
  const corners = [[x0, z0], [x1, z0], [x1, z1], [x0, z1]];
  const floor = corners.map(([x, z]) => rmsEstProject(yaw, x, 0, z));
  const top = corners.map(([x, z]) => rmsEstProject(yaw, x, h, z));
  ctx.save();
  ctx.strokeStyle = colour;
  ctx.fillStyle = colour;
  ctx.lineWidth = 1;
  if (lit){
    ctx.globalAlpha = .1;
    floor.forEach((p, i) => {
      const j = (i + 1) % 4;
      rmsEstPath([p, floor[j], top[j], top[i]], true);
      ctx.fill();
    });
    rmsEstPath(top, true);
    ctx.fill();
    ctx.shadowColor = colour;
    ctx.shadowBlur = 12;
  }
  ctx.globalAlpha = lit ? .95 : .34;
  rmsEstPath(floor, true);
  ctx.stroke();
  rmsEstPath(top, true);
  ctx.stroke();
  floor.forEach((p, i) => { rmsEstPath([p, top[i]], false); ctx.stroke(); });
  ctx.restore();
}

// Who is working in this room or box right now.
function rmsEstWorking(name){
  const agents = (rmsEstView.estate && rmsEstView.estate.agents) || {};
  return RMS_EST_AGENTS.map(a => agents[a.key]).filter(a => a && a.active && a.room === name);
}

const rmsEstPicked = name => rmsEstView.pick === name;

function rmsEstWaiting(){
  return rmsEstView.estate ? Number(rmsEstView.estate.waiting) || 0 : 0;
}

function rmsEstHouse(yaw, look){
  // the corridor's floor
  rmsEstCube(yaw, -RMS_EST_INNER + .08, RMS_EST_INNER - .08, -RMS_EST_END - .15, RMS_EST_END + .15,
    0, look.dim, false);
  const parts = RMS_EST_ROOMS.map(room => {
    const wing = RMS_EST_WINGS[room.wing];
    const working = rmsEstWorking(room.name).length > 0;
    const lit = working || rmsEstPicked(room.name);
    const xs = [wing.side * RMS_EST_INNER, wing.side * RMS_EST_OUTER].sort((a, b) => a - b);
    return {
      depth: rmsEstProject(yaw, (xs[0] + xs[1]) / 2, 0, room.z).depth,
      draw: () => rmsEstCube(yaw, xs[0], xs[1], room.z - RMS_EST_DEPTH, room.z + RMS_EST_DEPTH,
        working ? RMS_EST_TALL : RMS_EST_LOW, lit ? look[wing.colour] : look.line, lit),
    };
  });
  RMS_EST_BOXES.forEach(box => {
    const tray = box.name === RMS_EST_TRAY;
    const working = rmsEstWorking(box.name).length > 0;
    const lit = working || rmsEstPicked(box.name) || (tray && rmsEstWaiting() > 0);
    const h = tray ? rmsEstTrayHeight(rmsEstWaiting()) : working ? RMS_EST_BOX_TALL : RMS_EST_BOX_LOW;
    parts.push({
      depth: rmsEstProject(yaw, 0, 0, box.z).depth,
      draw: () => rmsEstCube(yaw, -box.half, box.half, box.z - box.half, box.z + box.half, h,
        lit ? look.highlight : look.line, lit),
    });
  });
  parts.sort((a, b) => a.depth - b.depth).forEach(p => p.draw());
}

// The dotted line through the rooms an agent has been in, ending at his dot.
function rmsEstTrails(yaw, look, now){
  const ctx = rmsEstView.ctx;
  RMS_EST_AGENTS.forEach(({key, nudge}) => {
    const glide = rmsEstView.glides[key];
    if (!glide) return;
    const agent = rmsEstView.estate.agents[key];
    const been = (agent.trail || []).slice(-4);
    // the trail may or may not end with the room he is in now
    if (been[been.length - 1] === agent.room) been.pop();
    const points = been.map(rmsEstSpot).concat(rmsEstAt(glide, now))
      .map(s => rmsEstProject(yaw, s.x + nudge, .03, s.z));
    if (points.length < 2) return;
    ctx.save();
    ctx.strokeStyle = look[key];
    ctx.globalAlpha = .7;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([2, 4]);
    rmsEstPath(points, false);
    ctx.stroke();
    ctx.restore();
  });
}

// A point of light that crosses from one place to another, once.
function rmsEstSparks(yaw, look, now){
  const ctx = rmsEstView.ctx;
  rmsEstView.sparks = rmsEstView.sparks.filter(s => s.start === null || now - s.start < RMS_EST_SPARK_MS);
  if (rmsEstReduced()){ rmsEstView.sparks = []; return; }
  rmsEstView.sparks.forEach(s => {
    if (s.start === null) s.start = now;      // it starts when it is first drawn
    const p = (now - s.start) / RMS_EST_SPARK_MS;
    const at = rmsEstProject(yaw, s.from.x + (s.to.x - s.from.x) * p,
      .4 + Math.sin(Math.PI * p) * .8, s.from.z + (s.to.z - s.from.z) * p);
    ctx.save();
    ctx.fillStyle = look[s.colour];
    ctx.shadowColor = look[s.colour];
    ctx.shadowBlur = 14;
    ctx.beginPath();
    ctx.arc(at.x, at.y, 3.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  });
}

// The two location dots: the only use of the dot colour in the Estate.
function rmsEstDots(yaw, look, now, t){
  const ctx = rmsEstView.ctx;
  RMS_EST_AGENTS.forEach(({key, letter, nudge}, i) => {
    const glide = rmsEstView.glides[key];
    if (!glide) return;
    const agent = rmsEstView.estate.agents[key];
    const spot = rmsEstAt(glide, now);
    const moving = !rmsEstReduced() && agent.active;
    const bob = moving ? Math.sin(t * 3 + i * 2) * .05 : 0;
    // above the in-tray when he is standing at it
    const base = glide.room === RMS_EST_TRAY ? rmsEstTrayHeight(rmsEstView.estate.waiting) + .22 : .4;
    const at = rmsEstProject(yaw, spot.x + nudge, base + bob, spot.z);
    ctx.save();
    if (moving){
      const pulse = (t * .8 + i * .5) % 1;
      ctx.globalAlpha = 1 - pulse;
      ctx.strokeStyle = look[key];
      ctx.beginPath();
      ctx.arc(at.x, at.y, 10 + pulse * 10, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = 1;
    }
    ctx.beginPath();
    ctx.arc(at.x, at.y, 10, 0, Math.PI * 2);
    ctx.fillStyle = look.dot;
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = look.ring;
    ctx.stroke();
    ctx.fillStyle = look.ring;
    ctx.font = `700 11px ${look.display}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(letter, at.x, at.y + .5);
    ctx.restore();
  });
}

// Text cut to a width, with an ellipsis when it does not fit.
function rmsEstFit(text, max){
  const ctx = rmsEstView.ctx;
  if (ctx.measureText(text).width <= max) return text;
  let cut = text;
  while (cut && ctx.measureText(cut + "…").width > max) cut = cut.slice(0, -1);
  return cut + "…";
}

// One label: its lines measured, and where it would like to sit. `align` is
// which edge of the text meets (ax, ay): left, right or center.
function rmsEstLabel(lines, ax, ay, align, priority, alpha){
  const ctx = rmsEstView.ctx;
  let w = 0;
  let h = 0;
  const set = lines.map(line => {
    ctx.font = line.font;
    const text = rmsEstFit(line.text, 150);
    w = Math.max(w, Math.ceil(ctx.measureText(text).width));
    h += line.size + 3;
    return Object.assign({}, line, {text});
  });
  const x = align === "left" ? ax : align === "right" ? ax - w : ax - w / 2;
  return {x, y: ay - h / 2, w, h, priority, lines: set, align, alpha, ax, ay};
}

// A room's or a box's lines: its name, then what is happening in it.
function rmsEstLines(name, look, lit){
  const estate = rmsEstView.estate || {};
  const given = (estate.rooms || []).find(r => r.name === name);
  const working = rmsEstWorking(name);
  const said = working.length ? working.map(a => a.doing) : [given && given.idle];
  const lines = [{text: name, size: 13, font: `600 13px ${look.text}`, colour: lit ? look.alfred : look.muted}];
  said.filter(Boolean).forEach(text => lines.push(
    {text: String(text), size: 12, font: `500 12px ${look.text}`, colour: lit ? look.highlight : look.dim}));
  return lines;
}

function rmsEstLabels(yaw, look){
  const estate = rmsEstView.estate || {};
  // 0 when we look down the corridor and the wings hide each other, 1 when
  // they stand clear to left and right.
  const la = Math.min(1, Math.max(0, (Math.abs(Math.cos(yaw)) - .2) / .35));
  // the outer side of whichever wing is nearer that side of the canvas
  const sideOf = wing => RMS_EST_WINGS[wing].side * Math.cos(yaw) < 0 ? -1 : 1;
  const labels = [];
  RMS_EST_ROOMS.forEach(room => {
    const working = rmsEstWorking(room.name).length > 0;
    const picked = rmsEstPicked(room.name);
    const lit = working || picked;
    const wing = RMS_EST_WINGS[room.wing];
    const at = rmsEstProject(yaw, wing.side * RMS_EST_OUTER, working ? RMS_EST_TALL : RMS_EST_LOW, room.z);
    const side = sideOf(room.wing);
    labels.push(rmsEstLabel(rmsEstLines(room.name, look, lit), at.x + side * 12, at.y,
      side < 0 ? "right" : "left", picked ? 4 : working ? 3 : 0, lit ? Math.max(la, .6) : la));
  });
  Object.keys(RMS_EST_WINGS).forEach(key => {
    const wing = RMS_EST_WINGS[key];
    const at = rmsEstProject(yaw, wing.side * RMS_EST_OUTER, 0, 0);
    const side = sideOf(key);
    labels.push(rmsEstLabel(
      [{text: wing.title, size: 12, font: `600 12px ${look.display}`, colour: look[wing.colour]}],
      side < 0 ? 10 : RMS_EST_W - 10, at.y - 160, side < 0 ? "left" : "right", 1, la));
  });
  RMS_EST_BOXES.forEach(box => {
    const tray = box.name === RMS_EST_TRAY;
    const working = rmsEstWorking(box.name).length > 0;
    const picked = rmsEstPicked(box.name);
    // a dark corridor box is named only when it is picked, or seen side on
    if (!tray && !working && !picked && la < .05) return;
    const lit = working || picked;
    const lines = tray
      ? [{text: RMS_EST_TRAY, size: 13, font: `600 13px ${look.text}`, colour: look.ink}]
      : rmsEstLines(box.name, look, lit);
    if (tray && estate.waiting != null) lines.push(
      {text: `${estate.waiting} waiting`, size: 12, font: `500 12px ${look.text}`, colour: look.highlight});
    const h = tray ? rmsEstTrayHeight(estate.waiting) : working ? RMS_EST_BOX_TALL : RMS_EST_BOX_LOW;
    const top = rmsEstProject(yaw, 0, h, box.z);
    labels.push(rmsEstLabel(lines, top.x, top.y - 28, "center",
      picked ? 4 : tray ? 2 : working ? 3 : 0, tray || lit ? 1 : la * .8));
  });
  return labels;
}

// Without the shared placer the labels are only kept inside the canvas.
function rmsEstPlace(labels){
  if (typeof cmdEstPlaceLabels === "function") return cmdEstPlaceLabels(labels, RMS_EST_W, RMS_EST_H);
  return labels.map(l => Object.assign({}, l, {
    x: Math.min(Math.max(l.x, 0), RMS_EST_W - l.w),
    y: Math.min(Math.max(l.y, 0), RMS_EST_H - l.h),
    hidden: l.w > RMS_EST_W || l.h > RMS_EST_H,
  }));
}

function rmsEstDrawLabels(yaw, look){
  const ctx = rmsEstView.ctx;
  // a faded-out label takes no space from the others
  const shown = rmsEstLabels(yaw, look).filter(l => l.alpha > .05);
  rmsEstPlace(shown).forEach(label => {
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

function rmsEstDraw(now){
  const t = rmsEstReduced() ? 0 : (now - rmsEstView.began) / 1000;
  const yaw = RMS_EST_START + t * RMS_EST_TURN + rmsEstView.turned;
  const look = rmsEstLook(now);
  rmsEstSize();
  rmsEstView.ctx.clearRect(0, 0, RMS_EST_W, RMS_EST_H);
  rmsEstHouse(yaw, look);
  if (rmsEstView.estate){
    rmsEstTrails(yaw, look, now);
    rmsEstSparks(yaw, look, now);
    rmsEstDots(yaw, look, now, t);
  }
  rmsEstDrawLabels(yaw, look);
}

// ---- the canvas ------------------------------------------------------------

// Turn the house by hand: a pointer drags it, the arrow keys step it.
function rmsEstHandles(canvas){
  const end = () => { rmsEstView.drag = null; canvas.style.cursor = "grab"; };
  canvas.style.cursor = "grab";
  canvas.style.touchAction = "none";
  canvas.addEventListener("pointerdown", e => {
    rmsEstView.drag = {x: e.clientX, turned: rmsEstView.turned};
    canvas.setPointerCapture(e.pointerId);
    canvas.style.cursor = "grabbing";
  });
  canvas.addEventListener("pointermove", e => {
    if (rmsEstView.drag) rmsEstView.turned = rmsEstView.drag.turned + (e.clientX - rmsEstView.drag.x) * RMS_EST_DRAG;
  });
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
  canvas.addEventListener("keydown", e => {
    if (e.key === "ArrowLeft") rmsEstView.turned -= RMS_EST_KEY_TURN;
    else if (e.key === "ArrowRight") rmsEstView.turned += RMS_EST_KEY_TURN;
    else return;
    e.preventDefault();
  });
}

function rmsEstMount(canvas){
  if (!canvas) return;
  cancelAnimationFrame(rmsEstView.frame);
  // the same canvas keeps its handlers
  if (rmsEstView.canvas !== canvas) rmsEstHandles(canvas);
  rmsEstView.canvas = canvas;
  rmsEstView.ctx = canvas.getContext("2d");
  rmsEstView.still = window.matchMedia("(prefers-reduced-motion: reduce)");
  rmsEstView.began = rmsEstNow();
  rmsEstView.drag = null;
  rmsEstView.look = null;
  rmsEstView.ratio = 0;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("tabindex", "0");
  rmsEstDescribe();
  const tick = () => {
    // the page has moved on: stop, so a house nobody sees costs nothing
    if (!canvas.isConnected) return;
    rmsEstDraw(rmsEstNow());
    rmsEstView.frame = requestAnimationFrame(tick);
  };
  rmsEstView.frame = requestAnimationFrame(tick);
}
