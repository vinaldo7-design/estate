// The Estate page's hologram (decision 0161): the house turning on its projector,
// its grounds read from /phone/api/estate and the four agents walking it.
// phone.js owns the canvas, the clock, the drag and the data; this file computes and draws.
// holo.js draws it. No colour lives in either file: every stroke comes from pal, read from the --ph-est-* tokens.

const PH_EST_SPIN = 0.14;                       // radians a second, the slow turn
const PH_EST_WALK = 1.05, PH_EST_RUN = 2.6;     // units a second; a run is a summons to work
const PH_EST_ZC = 0.3;                          // the projector's centre, on z
const PH_EST_AGENTS = ["alfred", "fox", "donna", "gordon"];
const PH_EST_NAME = {alfred: "Alfred", fox: "Fox", donna: "Donna", gordon: "Gordon"};
const PH_EST_START = {alfred: "Office", fox: "Workshop", donna: "Reading room", gordon: "Bench"};
const PH_EST_BEAT = {
  alfred: ["Office", "Briefing room", "Sorting room", "Strongroom", "Fountain", "Memory pool", "Calendar garden", "Post box"],
  fox: ["Workshop", "Drafting room", "Inspection bay", "Garage", "Orchard"],
  donna: ["Reading room", "Stacks", "Editor's desk", "Greenhouse"],
  gordon: ["Bench", "Evidence room", "Records", "Gate", "Watchtower"],
};

// The rooms and the grounds, in world units: x across, z towards you, y up.
function phEstRooms(){
  const R = [];
  const room = (id, own, x0, x1, z0, z1, h, dx, dz) =>
    R.push({id, own, x0, x1, z0, z1, h, door: [dx, dz], c: [(x0 + x1) / 2, (z0 + z1) / 2]});
  [["Strongroom", -2.2], ["Sorting room", -1.1], ["Briefing room", 0], ["Office", 1.1]]
    .forEach(([id, x]) => room(id, "alfred", x, x + 1.1, -3.5, -2.1, 1.1, x + 0.55, -1.8));
  [["Drafting room", -2.4], ["Workshop", -1.2], ["Inspection bay", 0]]
    .forEach(([id, z]) => room(id, "fox", 3, 4.3, z, z + 1.2, 0.85, 2.75, z + 0.6));
  [["Stacks", -1.1], ["Editor's desk", 0.1]]
    .forEach(([id, z]) => room(id, "donna", -4.3, -3, z, z + 1.1, 0.85, -2.75, z + 0.55));
  R.push({id: "Reading room", own: "donna", round: true, c: [-3.65, -2.1], r: 0.78, h: 1.5, door: [-2.75, -2.1]});
  room("Bench", "gordon", -1.25, -0.5, 3.75, 4.5, 1.5, -0.95, 3.3);
  room("Evidence room", "gordon", 0.5, 1.25, 3.75, 4.5, 1.5, 0.95, 3.3);
  R.push({id: "Records", own: "gordon", x0: -0.5, x1: 0.5, z0: 3.9, z1: 4.35, y0: 0.95, h: 0.4, door: [0.35, 3.3], c: [0.35, 3.55], lintel: true});
  const spot = (id, own, ax, az, ay, dx, dz, cx, cz) => R.push({id, own, spot: true, a: [ax, ay, az], door: [dx, dz], c: [cx, cz]});
  spot("Fountain", "alfred", 0, -0.6, 0.5, 0.95, -0.6, 0.62, -0.6);
  spot("Memory pool", "alfred", 0, 1.65, 0.05, 0.95, 1.6, 0.82, 1.6);
  spot("Calendar garden", "alfred", -1.85, 1.6, 0.3, -0.95, 1.6, -1.2, 1.6);
  spot("Post box", "alfred", 1.9, 3.85, 0.55, 1.9, 3.3, 1.9, 3.6);
  spot("Orchard", "fox", 1.85, 1.6, 0.55, 2.75, 1.2, 2.3, 1.2);
  spot("Garage", "fox", 3.65, 2.0, 0.6, 2.75, 2.0, 2.9, 2.0);
  spot("Greenhouse", "donna", -3.65, 2.15, 0.85, -2.75, 2.15, -3.3, 2.15);
  spot("Gate", "gordon", 0, 4.1, 0.5, -0.3, 3.3, -0.15, 3.7);
  spot("Watchtower", "gordon", 4.5, 4.45, 2.5, 4.1, 3.3, 4.2, 4.1);
  spot("Clock tower", "alfred", 0, -2.8, 2.95, 0.55, -1.8, 0.55, -1.8);
  return R;
}
const PH_EST_R = phEstRooms();
const PH_EST_RM = Object.fromEntries(PH_EST_R.map(r => [r.id, r]));

// A walk from one room to another along the lanes: out of the door, round, in.
function phEstRoute(a, b){
  const A = PH_EST_RM[a], B = PH_EST_RM[b], V = [-2.75, -0.95, 0.95, 2.75], Hs = [-1.8, 3.3];
  const near = x => V.reduce((m, v) => Math.abs(v - x) < Math.abs(m - x) ? v : m, V[0]);
  const toH = (p, h) => p[1] === h ? [] : V.includes(p[0]) ? [[p[0], h]] : [[near(p[0]), p[1]], [near(p[0]), h]];
  const len = P => P.reduce((s, p, i) => i ? s + Math.hypot(p[0] - P[i - 1][0], p[1] - P[i - 1][1]) : 0, 0);
  const same = (A.door[0] === B.door[0] && V.includes(A.door[0])) || (A.door[1] === B.door[1] && Hs.includes(A.door[1]));
  const mid = same ? [A.door, B.door]
    : Hs.map(h => [A.door].concat(toH(A.door, h), toH(B.door, h).reverse(), [B.door])).sort((p, q) => len(p) - len(q))[0];
  return [A.c].concat(mid, [B.c]);
}

// Where real work puts an agent: by the room command.py names, then by what it is doing.
// Null means the work has no place on the grounds, and the agent roams.
const PH_EST_WORK = {
  alfred: [["strongroom", "Memory pool"], ["sorting", "Sorting room"], ["briefing", "Briefing room"],
           ["in-tray", "Fountain"], ["office", "Office"], ["front door", "Office"]],
  fox: [["drafting", "Drafting room"], ["workshop", "Workshop"], ["inspection", "Inspection bay"],
        ["reference", "Orchard"], ["master switch", "Garage"]],
  donna: [["library", "Reading room"]],
  gordon: [["precinct", "Bench"]],
};
const PH_EST_DOING = {
  alfred: {listening: "Office", working: "Office", sorting: "Sorting room", gathering: "Briefing room",
           remembering: "Memory pool", waiting: "Fountain"},
  fox: {listening: "Workshop", working: "Workshop", planning: "Drafting room", testing: "Inspection bay",
        reading: "Orchard", merging: "Garage"},
  donna: {listening: "Reading room", reading: "Reading room", "at work": "Reading room"},
  gordon: {listening: "Bench", "at work": "Bench"},
};
function phEstRoomFor(agent, room, doing){
  const r = String(room || "").toLowerCase();
  for (const [key, to] of PH_EST_WORK[agent] || []) if (r.includes(key)) return to;
  return (PH_EST_DOING[agent] || {})[String(doing || "").toLowerCase()] || null;
}

// Each ground against its source. on is false when there is no source: the resting state, no words.
// Words for a person: a raw key such as events_soon never reaches a label.
function phEstPlain(s){ return String(s == null ? "" : s).replace(/[_]+/g, " ").replace(/\s+/g, " ").trim(); }
// The scheduler gives "name HH:MM"; the label says only what a person needs: when.
function phEstNext(s){
  const m = typeof s === "string" ? s.match(/(\d{1,2}:\d{2})\s*$/) : null;
  return m ? "Next event at " + m[1] : null;
}
function phEstNum(v){ return typeof v === "number" && isFinite(v) ? v : null; }
function phEstCount(n, one, many){ return n.toLocaleString("en-GB") + " " + (n === 1 ? one : many); }
function phEstGrounds(g){
  g = g || {};
  const out = {}, put = (id, value, n) => { out[id] = {on: value != null, value: value == null ? null : phEstPlain(value), n: n == null ? null : n}; };
  const a = phEstNum(g.approvals), f = phEstNum(g.facts), cal = phEstNum(g.calendar), rec = phEstNum(g.recipes);
  const br = phEstNum(g.brief), bad = phEstNum(g.failing), tok = phEstNum(g.tokens), w = g.worktrees || {};
  const busy = phEstNum(w.busy), max = phEstNum(w.max);
  put("Fountain", a == null ? null : a ? a.toLocaleString("en-GB") + " waiting for you" : "in-tray clear", a);
  put("Memory pool", f == null ? null : phEstCount(f, "fact", "facts"), f);
  put("Calendar garden", cal == null ? null : cal.toLocaleString("en-GB") + " today", cal);
  put("Clock tower", phEstNext(g.schedule));
  put("Orchard", rec == null ? null : phEstCount(rec, "recipe", "recipes"), rec);
  put("Garage", busy == null || max == null ? null : "worktrees, " + busy + " of " + max, busy);
  put("Greenhouse", br == null ? null : br.toLocaleString("en-GB") + " in the brief", br);
  put("Gate", bad == null ? null : bad ? "shut, " + phEstCount(bad, "check", "checks") + " failing" : "open, checks passing", bad);
  put("Base", tok == null ? null : phEstCount(tok, "token", "tokens") + " today", tok);
  put("Post box", null);    // no mail source yet: it rests
  put("Watchtower", null);
  put("Dome", null);
  return out;
}

// The agents' walks. The clock is the sim's own, in milliseconds.
function phEstSim(rand){
  rand = rand || Math.random;
  const agents = {};
  for (const k of PH_EST_AGENTS){
    const r = PH_EST_RM[PH_EST_START[k]];
    agents[k] = {room: r.id, path: null, d: 0, pos: r.c.slice(), next: 500 + rand() * 2500, fast: false, then: null, task: null};
  }
  return {clock: 0, agents, ep: []};
}
function phEstGo(ag, room){
  if (ag.room === room || ag.path) return;
  ag.path = phEstRoute(ag.room, room); ag.d = 0; ag.room = room;
}
// An idle agent strolls near home, among his own rooms only, and carries no work label (decision 0227).
function phEstWander(ag, k, rand){
  const opts = PH_EST_BEAT[k].filter(id => id !== ag.room);
  ag.task = null; ag.fast = false;
  phEstGo(ag, opts[Math.min(opts.length - 1, Math.floor(rand() * opts.length))]);
}
function phEstSummon(ag, room, task, clock){
  ag.fast = true; ag.task = task;
  if (ag.path){ if (ag.room !== room) ag.then = room; }
  else if (ag.room !== room) phEstGo(ag, room);
  else ag.next = clock + 9000;      // at work: stay put
}
function phEstStep(ag, dt, clock, rand){
  if (!ag.path) return;
  ag.d += (ag.fast ? PH_EST_RUN : PH_EST_WALK) * dt;
  let left = ag.d;
  for (let i = 1; i < ag.path.length; i++){
    const a = ag.path[i - 1], b = ag.path[i], L = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (left <= L){ const u = L ? left / L : 1; ag.pos = [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]; return; }
    left -= L;
  }
  ag.pos = ag.path[ag.path.length - 1].slice(); ag.path = null; ag.d = 0;
  ag.next = clock + 4000 + rand() * 6000;
  if (ag.then){ const t = ag.then; ag.then = null; phEstGo(ag, t); } else ag.fast = false;
}
// agents is {alfred: {room, active, doing}, ...} from /phone/api/estate; missing or idle means roam.
function phEstTick(sim, dt, agents, now, rand){
  if (!sim) return;
  rand = rand || Math.random;
  sim.clock += dt * 1000;
  for (const k of PH_EST_AGENTS){
    const ag = sim.agents[k], info = agents && agents[k];
    const room = info && info.active ? phEstRoomFor(k, info.room, info.doing) : null;
    if (room) phEstSummon(ag, room, info.doing || null, sim.clock);
    else {
      if (ag.task){ ag.task = null; ag.then = null; ag.fast = false; ag.next = sim.clock; }   // the work stopped
      if (!ag.path && sim.clock >= ag.next) phEstWander(ag, k, rand);
    }
    phEstStep(ag, dt, sim.clock, rand);
  }
}

// ---- drawing ----
// holo.js draws (the mockup's own renderer); this hands it the live grounds and the walkers.
// o is {w, h, t, yaw, pal, grounds, sim, still}.
function phDrawEstate(c, o){
  phHoloDraw(c, {w: o.w, h: o.h, t: o.t, yaw: o.yaw, pal: o.pal || {}, gr: phEstGrounds(o.grounds), sim: o.sim, still: o.still});
}
