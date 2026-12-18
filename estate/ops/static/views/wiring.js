// The Estate, step 5 of 7: Graph, the wiring page (decision 0091).
//
// Two columns. On the left the wiring diagram: You, the Front door, Alfred's
// wing, the shared corridor and Fox's wing, with lines that move the way data
// moves and carry today's counts, and each store of the Strongroom and the
// Reference room with its count. On the right: flow today, the memory check split,
// the three walls and memory health.
//
// Data: GET /api/wiring, read through lgFetch about every 5 s while the page
// is open. Any panel of the answer may be null, and any count inside one: the
// page leaves out that number (or the whole line it makes) and never puts a
// stand-in in its place. The sentences on the boxes and the three walls are
// copy about how the Estate is built, not figures, so they stay.
//
// The page's skeleton is built once and kept, as views/buildboard.js does:
// the view returns an empty slot, the kept skeleton is put back into it, and
// each panel's innerHTML is written only when its HTML changed.
//
// Classic script, shared global scope: every top-level name starts with wir
// or WIR, and every class with wr-.

const WIR_URL = "/api/wiring";
const WIR_POLL_MS = 5000;
// No new answer for this long means the reads are failing: every answer
// carries the server's clock, so a working read always changes the text.
const WIR_STALE_MS = 4 * WIR_POLL_MS;

// The three walls: how the Estate is built, so copy.
const WIR_WALLS = [
  "Alfred and Fox keep separate memories: the Strongroom is Alfred's, the Reference room is Fox's.",
  "Fox reads the logbook with your names masked.",
  "Nothing is sent, changed or merged until you approve it.",
  "Donna reads the open web and never your private memory: what she files reaches Alfred only as data.",
  "Gordon certifies work he did not do, and changes nothing: a verdict is a record, never an action.",
];

// The two stores, four cells each: the key in the answer, the name and what it holds.
const WIR_STORES = {
  alfred: [["who", "Who you are", "your own words"], ["facts", "Facts", "what you have told him"],
    ["events", "Events", "your diary"], ["skills", "Skills", "what he knows how to do"]],
  fox: [["lessons", "Lessons", "what went wrong before"], ["recipes", "Recipes", "how jobs are built"],
    ["decisions", "Decisions", "why it is built this way"], ["journal", "Journal", "each night's notes"]],
};

const WIR_LABEL = "How the Estate is wired. Your messages go through the Front door: everyday asks to the Manor, Alfred's, "
  + "builds or asks by name to the Wing, Fox's. The Manor gathers what it needs from the Strongroom and saves the chat log. "
  + "The Wing reads the Reference room. In the shared corridor Alfred posts jobs to the Job board and Fox takes them, both "
  + "write the Logbook, and Fox reads it with names masked. Fox's merge asks come to your in-tray, and what you approve "
  + "goes through the Master switch. Below, Donna reads the web from the Library: her brief goes to Alfred as data and her "
  + "ideas to your in-tray. Gordon, at the Precinct, takes Fox's changes and test results, checks her brief, and sends his "
  + "verdicts to your in-tray.";

const WIR = {
  root: null, parts: {}, html: {},
  data: null, dataAt: 0, live: false, held: null, timer: 0,
};

// ---- small formatters --------------------------------------------------------

const wirKnown = n => n != null && n !== "" && !isNaN(Number(n));

// A count from the server, escaped, or "" when it is not known.
const wirNum = n => (wirKnown(n) ? esc(Number(n).toLocaleString("en-GB")) : "");

const wirPct = x => (Math.max(0, Math.min(1, Number(x) || 0)) * 100).toFixed(2) + "%";

function wirHead(title, side){
  return `<header class="wr-mh"><h2 class="wr-title">${title}</h2>${side ? `<span class="wr-side-note">${side}</span>` : ""}</header>`;
}

function wirStat(label, value){
  return `<div class="wr-stat"><span class="wr-cap">${label}</span><b class="wr-num">${value}</b></div>`;
}

// One label-and-value row.
function wirRo(label, value){
  return `<li class="wr-ro"><span class="wr-k">${label}</span><span class="wr-v">${value}</span></li>`;
}

// "a of b", or "" unless both are known.
const wirOf = (a, b) => (wirKnown(a) && wirKnown(b) ? `${wirNum(a)} of ${wirNum(b)}` : "");

// ---- the diagram ---------------------------------------------------------------

// One line of SVG text; nothing at all when its text is empty.
function wirTx(x, y, cls, text){
  return text ? `<text x="${x}" y="${y}" class="${cls}">${text}</text>` : "";
}

// A label whose number is left out when it is not known: "everyday asks, 7" or "everyday asks".
const wirLab = (words, n) => (wirKnown(n) ? `${words}, ${wirNum(n)}` : words);

// A box: a square, two corner ticks, and its lines of text.
function wirBox(x, y, w, h, wing, lines){
  const t = 8;
  return `<g class="wr-box wr-${wing}">`
    + `<rect class="wr-rect" x="${x}" y="${y}" width="${w}" height="${h}"/>`
    + `<polyline class="wr-tick" points="${x},${y + t} ${x},${y} ${x + t},${y}"/>`
    + `<polyline class="wr-tick" points="${x + w - t},${y + h} ${x + w},${y + h} ${x + w},${y + h - t}"/>`
    + lines.join("") + `</g>`;
}

// A wing or the corridor: a dashed frame and its name.
function wirFrame(x, y, w, h, wing, name){
  return `<g class="wr-frame wr-${wing}"><rect class="wr-rect" x="${x}" y="${y}" width="${w}" height="${h}"/>`
    + wirTx(x + 16, y + 20, "wr-wing", name) + `</g>`;
}

// A line that moves the way data moves, with its wing's arrow.
function wirLine(points, wing){
  return `<polyline class="wr-ln wr-${wing}" points="${points}" marker-end="url(#wr-ar-${wing})"/>`;
}

// A store: its name and four cells; a cell with no count keeps its name and description.
function wirStore(x, y, wing, name, cells, counts){
  const frame = wirBox(x, y, 610, 116, wing, [wirTx(x + 12, y + 20, "wr-h", name)]);
  const body = cells.map(([key, label, says], i) => {
    const cx = x + 12 + i * 150, cy = y + 30;
    const n = counts ? counts[key] : null;
    const shown = !wirKnown(n) ? "" : key === "who" ? `${wirNum(n)} ${Number(n) === 1 ? "file" : "files"}` : wirNum(n);
    return `<g class="wr-cell"><rect class="wr-rect" x="${cx}" y="${cy}" width="140" height="74"/>`
      + wirTx(cx + 10, cy + 20, "wr-h", label) + wirTx(cx + 10, cy + 38, "wr-d", says)
      + wirTx(cx + 10, cy + 62, "wr-n", shown) + `</g>`;
  }).join("");
  return `<g class="wr-${wing}">${frame}${body}</g>`;
}

function wirMap(d){
  if (!d) return "";
  const flow = d.flow || {}, counts = d.counts || {}, gate = d.gate;
  const stores = d.stores || {};
  let looked = "";
  if (gate){
    const all = (Number(gate.looked) || 0) + (Number(gate.skipped) || 0);
    if (all > 0) looked = `looks in memory on ${esc(Math.round((Number(gate.looked) || 0) / all * 100))}% of turns`;
  }
  const board = [wirKnown(counts.jobs_today) ? `${wirNum(counts.jobs_today)} jobs today` : "",
    wirKnown(counts.queued) ? `${wirNum(counts.queued)} queued` : ""].filter(Boolean).join(", ");
  const tray = [wirKnown(counts.waiting) ? `${wirNum(counts.waiting)} waiting` : "",
    wirKnown(counts.asked) ? `${wirNum(counts.asked)} asked today` : ""];
  const marker = wing => `<marker id="wr-ar-${wing}" class="wr-mk wr-${wing}" viewBox="0 0 10 10" refX="9" refY="5"`
    + ` markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z"/></marker>`;
  const svg = [
    `<svg class="wr-svg" viewBox="0 0 1100 930" role="img" aria-label="${esc(WIR_LABEL)}" preserveAspectRatio="xMidYMid meet">`,
    `<defs>${marker("alfred")}${marker("fox")}${marker("ice")}${marker("donna")}${marker("gordon")}</defs>`,
    // the frames
    wirFrame(430, 20, 650, 270, "alfred", "The Manor"),
    wirFrame(430, 300, 650, 100, "ice", "Shared corridor"),
    wirFrame(430, 410, 650, 270, "fox", "The Wing"),
    // the lines, under the boxes
    wirLine("160,292 220,292", "ice"),
    wirLine("295,250 295,98 450,98", "alfred"),
    wirLine("295,334 295,488 450,488", "fox"),
    wirLine("600,140 600,166", "alfred"),
    wirLine("750,98 780,98", "alfred"),
    wirLine("545,290 545,326", "alfred"),
    wirLine("545,388 545,446", "fox"),
    wirLine("700,290 700,326", "alfred"),
    wirLine("700,446 700,388", "fox"),
    wirLine("820,388 820,446", "fox"),
    wirLine("600,530 600,548", "fox"),
    wirLine("450,516 240,516 240,478 160,478", "fox"),
    wirLine("90,420 90,334", "ice"),
    wirLine("90,250 90,10 1090,10 1090,357 1060,357", "ice"),
    wirTx(305, 170, "wr-lab wr-alfred", wirLab("everyday asks", flow.to_alfred)),
    wirTx(305, 420, "wr-lab wr-fox", wirLab("builds, or by name", flow.to_fox)),
    wirTx(250, 538, "wr-lab wr-fox", wirLab("merge asks", counts.merge_asks)),
    wirTx(100, 150, "wr-lab wr-ice", "your ship"),
    // You, the Front door and the in-tray
    wirBox(20, 250, 140, 84, "ice", [wirTx(36, 276, "wr-h", "You"),
      wirTx(36, 300, "wr-d", wirKnown(flow.messages) ? `${wirNum(flow.messages)} messages today` : "")]),
    wirBox(220, 250, 150, 84, "ice", [wirTx(236, 276, "wr-h", "Front door"), wirTx(236, 300, "wr-d", "sends each message on")]),
    wirBox(20, 420, 140, 90, "ice", [wirTx(36, 446, "wr-h", "Your in-tray"),
      wirTx(36, 470, "wr-d", tray[0]), wirTx(36, 490, "wr-d", tray[1])]),
    // Alfred's wing
    wirBox(450, 56, 300, 84, "alfred", [wirTx(466, 78, "wr-h", "Context builder"),
      wirTx(466, 98, "wr-d", "gathers who you are, your diary, skills, memory"), wirTx(466, 120, "wr-d", looked)]),
    wirBox(780, 56, 280, 84, "alfred", [wirTx(796, 78, "wr-h", "Chat log"),
      wirTx(796, 98, "wr-d", "every chat line, kept"),
      wirTx(796, 120, "wr-d", wirKnown(counts.chats_saved) ? `${wirNum(counts.chats_saved)} chats saved` : "")]),
    wirStore(450, 166, "alfred", "Strongroom", WIR_STORES.alfred, stores.alfred),
    // the shared corridor
    wirBox(450, 326, 190, 62, "ice", [wirTx(466, 350, "wr-h", "Job board"), wirTx(466, 372, "wr-d", board)]),
    wirBox(660, 326, 190, 62, "ice", [wirTx(676, 350, "wr-h", "Logbook"),
      wirTx(676, 372, "wr-d", wirKnown(flow.turns) ? `${wirNum(flow.turns)} turns, both write it` : "both write it")]),
    wirBox(870, 326, 190, 62, "ice", [wirTx(886, 350, "wr-h", "Master switch"), wirTx(886, 372, "wr-d", "merges, then restarts when idle")]),
    // Fox's wing
    wirBox(450, 446, 300, 84, "fox", [wirTx(466, 468, "wr-h", "Fox at work"),
      wirTx(466, 488, "wr-d", "builds in a worktree, tests, asks to merge"),
      wirTx(466, 510, "wr-d", wirKnown(counts.fox_tools) ? `${wirNum(counts.fox_tools)} tool calls` : "")]),
    wirBox(780, 446, 280, 84, "fox", [wirTx(796, 468, "wr-h", "Trace reader"), wirTx(796, 488, "wr-d", "Fox reads it with names masked")]),
    wirStore(450, 548, "fox", "Reference room", WIR_STORES.fox, stores.fox),
    // Donna's lookout and Gordon's watch: three floors each, the floors the wall between stages
    wirFrame(20, 712, 500, 170, "donna", "The Library"),
    wirFrame(560, 712, 520, 170, "gordon", "The Precinct"),
    wirLine("410,760 410,124 450,124", "donna"),
    wirLine("110,760 110,512", "donna"),
    wirLine("650,680 650,760", "fox"),
    wirLine("500,860 576,860", "donna"),
    wirLine("620,760 620,696 190,696 190,500 162,500", "gordon"),
    wirTx(418, 600, "wr-lab wr-donna", "her brief, as data"),
    wirTx(118, 600, "wr-lab wr-donna", "build ideas"),
    wirTx(658, 700, "wr-lab wr-fox", "changes and test results"),
    wirTx(198, 688, "wr-lab wr-gordon", "verdicts"),
    wirBox(36, 760, 150, 106, "donna", [wirTx(48, 782, "wr-h", "Reading room"),
      wirTx(48, 802, "wr-d", "web pages are opened"), wirTx(48, 820, "wr-d", "only here")]),
    wirBox(196, 760, 150, 106, "donna", [wirTx(208, 782, "wr-h", "Editor's desk"),
      wirTx(208, 802, "wr-d", "only findings pass"), wirTx(208, 820, "wr-d", "down to here")]),
    wirBox(356, 760, 148, 106, "donna", [wirTx(368, 782, "wr-h", "Shelf"),
      wirTx(368, 802, "wr-d", "her brief, kept"), wirTx(368, 820, "wr-d", "walled off from you")]),
    wirBox(576, 760, 156, 106, "gordon", [wirTx(588, 782, "wr-h", "Evidence room"),
      wirTx(588, 802, "wr-d", "diffs, tests, receipts"), wirTx(588, 820, "wr-d", "three brief items")]),
    wirBox(742, 760, 156, 106, "gordon", [wirTx(754, 782, "wr-h", "Bench"),
      wirTx(754, 802, "wr-d", "a verdict on work"), wirTx(754, 820, "wr-d", "he did not do")]),
    wirBox(908, 760, 156, 106, "gordon", [wirTx(920, 782, "wr-h", "Records"),
      wirTx(920, 802, "wr-d", "every verdict kept"), wirTx(920, 820, "wr-d", "he changes nothing")]),
    // the two notes
    wirTx(20, 906, "wr-d", "white is Alfred, blue is Fox, ruby is Donna, silver is Gordon, ice is shared"),
    wirTx(20, 926, "wr-d", "every number is today's, or it is not drawn"),
    `</svg>`,
  ];
  return wirHead("How the Estate is wired", "lines move the way data moves") + svg.join("");
}

// ---- the right column ------------------------------------------------------

function wirFlow(d){
  if (!d || (!d.flow && !d.counts)) return "";
  const flow = d.flow || {}, counts = d.counts || {};
  const stats = [];
  if (wirKnown(flow.messages)) stats.push(wirStat("messages in", wirNum(flow.messages)));
  if (wirKnown(flow.turns)) stats.push(wirStat("turns", wirNum(flow.turns)));
  if (wirKnown(counts.asked)) stats.push(wirStat("asked of you", wirNum(counts.asked)));
  const trio = stats.length ? `<div class="wr-trio">${stats.join("")}</div>` : "";
  const rows = [];
  if (wirKnown(flow.to_alfred)) rows.push(wirRo("Went to Alfred", wirNum(flow.to_alfred)));
  if (wirKnown(flow.to_fox)) rows.push(wirRo("Went to Fox", wirNum(flow.to_fox)));
  if (wirKnown(flow.alfred_asked_fox)) rows.push(wirRo("Alfred asked Fox", wirNum(flow.alfred_asked_fox)));
  if (wirKnown(counts.merges)) rows.push(wirRo("Merges through the switch", wirNum(counts.merges)));
  const list = rows.length ? `<ul class="wr-list">${rows.join("")}</ul>` : "";
  if (!trio && !list) return "";
  return wirHead("Flow today") + trio + list;
}

function wirGate(gate){
  if (!gate || (Number(gate.looked) || 0) + (Number(gate.skipped) || 0) <= 0) return "";
  const looked = Number(gate.looked) || 0, skipped = Number(gate.skipped) || 0, all = looked + skipped;
  const pLooked = Math.round(looked / all * 100), pSkipped = 100 - pLooked;
  const label = `Looked ${pLooked}%, skipped ${pSkipped}%`;
  return wirHead("Memory check")
    + `<div class="wr-split" role="img" aria-label="${esc(label)}" title="${esc(label)}">`
    + `<i class="wr-looked" style="--w:${wirPct(looked / all)}"></i></div>`
    + `<div class="wr-split-key"><span class="wr-sub">Looked ${esc(pLooked)}%</span>`
    + `<span class="wr-sub">Skipped ${esc(pSkipped)}%</span></div>`;
}

function wirWalls(d){
  if (!d) return "";
  return wirHead("Five walls") + `<ol class="wr-list wr-walls">${WIR_WALLS.map(w => `<li class="wr-wall">${esc(w)}</li>`).join("")}</ol>`;
}

function wirHealth(health){
  if (!health) return "";
  const facts = health.facts || {}, lessons = health.lessons || {}, recipes = health.recipes || {}, waiting = health.waiting || {};
  const rows = [];
  const of = wirOf(facts.sourced, facts.total);
  if (of) rows.push(wirRo("Kept with your own words and date", of));
  if (wirKnown(health.replaced)) rows.push(wirRo("Replaced by a newer fact, history kept", wirNum(health.replaced)));
  if (wirKnown(health.unused_30d)) rows.push(wirRo("Not used in 30 days", wirNum(health.unused_30d)));
  const ls = wirOf(lessons.with_job, lessons.total);
  if (ls) rows.push(wirRo("Lessons that point to the job behind them", ls));
  const rs = wirOf(recipes.with_job, recipes.total);
  if (rs) rows.push(wirRo("Recipes that point to the job behind them", rs));
  if (wirKnown(waiting.total)) rows.push(wirRo("Waiting for your word", wirNum(waiting.total)));
  if (!rows.length) return "";
  return wirHead("Memory health") + `<ul class="wr-list">${rows.join("")}</ul>`;
}

// ---- the skeleton, built once -------------------------------------------------

function wirBuild(){
  const root = document.createElement("div");
  root.className = "wr-page";
  root.innerHTML = `
    <p class="wr-fail" data-part="fail" role="status" hidden></p>
    <div class="wr-col wr-left">
      <section class="wr-mod wr-map" data-part="map" hidden></section>
    </div>
    <div class="wr-col wr-right">
      <section class="wr-mod" data-part="flow" hidden></section>
      <section class="wr-mod" data-part="gate" hidden></section>
      <section class="wr-mod" data-part="walls" hidden></section>
      <section class="wr-mod" data-part="health" hidden></section>
    </div>`;
  root.querySelectorAll("[data-part]").forEach(el => { WIR.parts[el.dataset.part] = el; });
  WIR.root = root;
}

// ---- drawing ---------------------------------------------------------------

function wirSet(part, html){
  const el = WIR.parts[part];
  if (!el) return;
  el.hidden = !html;
  if (WIR.html[part] !== html){ WIR.html[part] = html; el.innerHTML = html; }
}

const wirStale = () => !!WIR.dataAt && Date.now() - WIR.dataAt > WIR_STALE_MS;

function wirPaint(data){
  if (!WIR.root) return;
  if (!data && WIR.data) data = WIR.data;
  if (data !== WIR.data){ WIR.data = data; WIR.dataAt = Date.now(); }
  const fail = !data ? "Reading how the Estate is wired."
    : data.error ? data.error
    : wirStale() ? "The server has stopped answering, so nothing is shown." : "";
  const d = fail ? {} : data;
  wirSet("fail", fail ? esc(fail) : "");
  wirSet("map", fail ? "" : wirMap(d));
  wirSet("flow", fail ? "" : wirFlow(d));
  wirSet("gate", wirGate(d.gate));
  wirSet("walls", fail ? "" : wirWalls(d));
  wirSet("health", wirHealth(d.health));
}

// ---- keeping the skeleton across main.js's redraws ------------------------------

// Called as the view draws, before main.js replaces #view: note where focus
// and each scroll stood, and whether the page was already on screen.
function wirHold(){
  const root = WIR.root;
  WIR.live = !!(root && root.isConnected);
  if (!WIR.live){ WIR.held = null; return; }
  const active = document.activeElement;
  WIR.held = {
    focus: root.contains(active) ? active : null,
    scrolls: [...root.querySelectorAll(".wr-col")].map(el => [el, el.scrollTop]),
  };
}

function wirAttach(data){
  const slot = document.getElementById("wr-slot");
  if (!slot) return;                  // the page moved on before this ran
  if (!WIR.root) wirBuild();
  slot.replaceWith(WIR.root);
  const held = WIR.held;
  // Its last answer is not judged stale for the time he spent on another page.
  if (!WIR.live) WIR.dataAt = Date.now();
  if (!WIR.timer) WIR.timer = setInterval(wirWatch, WIR_POLL_MS);
  wirPaint(data);
  if (held){
    held.scrolls.forEach(([el, top]) => { if (el.isConnected) el.scrollTop = top; });
    if (held.focus && WIR.root.contains(held.focus)) held.focus.focus({preventScroll: true});
  }
}

// While the page is open: notice failing reads (lgFetch keeps the last answer
// when the server stops answering).
function wirWatch(){
  if (!WIR.root || !WIR.root.isConnected) return;
  if (document.hidden){ WIR.dataAt = Date.now(); return; }   // no judgement while unseen
  wirPaint(WIR.data);
}

VIEWS.graph = lgView(() => {
  const data = lgFetch("wiring", WIR_URL, WIR_POLL_MS);
  wirHold();
  queueMicrotask(() => wirAttach(data));
  return `<div class="wr-slot" id="wr-slot"></div>`;
});
