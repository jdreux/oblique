// The light path page, live beside a running show.
// It draws what the server read from the patch and changes nothing in it.
// Names and messages come from the patch, so they are only ever set as text.

const $ = (id) => document.getElementById(id);
const state = {
  path: null, // the version shown: steps and nodes
  node: null, // the chosen node, and in a pile the chosen step
  step: null,
  chosen: null, // its name, to choose it again in the next version
  frame: null, // what came with the last one
  input: null, // the key of the chosen input, while the right side shows that and not the step
  wanted: null, // the key of the input to choose once it is there
};
const app = window.webkit?.messageHandlers?.oblique; // Oblique.app, which has more to go back to than this page

async function ask(address, body) {
  const answer = await fetch(address, body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await answer.json();
  if (!answer.ok) throw new Error(data.message);
  return data;
}

function make(tag, attributes = {}, ...children) {
  const svg = ["path", "polygon", "line", "linearGradient", "stop"].includes(tag);
  const element = svg ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "onclick") element.addEventListener("click", value);
    else if (value !== null && value !== false) element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...children);
  return element;
}

const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const clock = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;

// A picture: that of a node, or of a step in the chosen one. drawFrame fills it from the sheet it names.
function picture(kind, index, alt = "") {
  const { nodes } = state.path;
  const node = nodes[state.node];
  const [sheet, cell] = kind === "node" && !alt ? ["path", index]
    : alt ? ["chosen", 0] : ["members", node.steps.indexOf(index)];
  const canvas = make("canvas", { "data-sheet": sheet, "data-cell": cell, "aria-label": alt || null, role: alt ? "img" : null });
  canvas.style.aspectRatio = state.path.aspect;
  if (sheet === "chosen") paint(canvas, "path", kind === "node" ? index : state.node); // until its own has come
  return canvas;
}

function number(value) {
  if (value === null) return "";
  if (Number.isInteger(value)) return String(value);
  return Math.abs(value) >= 100 ? value.toFixed(0) : String(Number(value.toPrecision(3)));
}

// -- versions of the path --------------------------------------------------

// Draw another version, with the step that was chosen before if it is still there.
async function show(path) {
  state.path = path;
  const found = path.nodes.findIndex((node) => node.steps.some((step) => path.steps[step].name === state.chosen));
  state.node = found >= 0 ? found : path.nodes.length - 1;
  const { steps } = path.nodes[state.node];
  if (state.step !== null) state.step = steps.find((step) => path.steps[step].name === state.chosen) ?? null;
  await drawPath();
  if (inputs.has(state.input)) drawInput();
  else drawStep();
}

function stale(old) {
  $("field").classList.toggle("old", old);
  $("step").classList.toggle("old", old);
}

// -- the path --------------------------------------------------------------

async function drawPath() {
  const { path } = state;
  const pane = $("path");
  const style = getComputedStyle(pane);
  const room = pane.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  const layout = await ask(`path/${path.id}/layout?width=${Math.max(200, room)}`);
  if (path !== state.path) return;
  const field = $("field");
  const focused = field.contains(document.activeElement);
  field.style.width = `${layout.width}px`;
  field.style.height = `${layout.height}px`;

  $("lines").replaceChildren(...layout.lines.flatMap(({ points, main, source, target }) => {
    let d = `M${points[0]}`;
    for (let i = 1; i < points.length; i++) {
      const [[x, y], [X, Y]] = [points[i - 1], points[i]];
      const middle = (y + Y) / 2;
      d += `C${x} ${middle} ${X} ${middle} ${X} ${Y}`;
    }
    const [x, y] = points.at(-1);
    return [
      make("path", { d, class: main ? "main" : "side", "data-ends": `${source} ${target}` }),
      make("polygon", { points: `${x},${y} ${x - 4},${y - 7} ${x + 4},${y - 7}` }),
    ];
  }));
  field.querySelectorAll(".node").forEach((old) => old.remove());
  layout.boxes.forEach((box, index) => {
    const node = path.nodes[index];
    const button = nodeButton(node.title, node.kind, picture("node", index), node.words, () => choose(index));
    button.dataset.node = index;
    button.classList.toggle("pile", node.steps.length > 1 && node.title !== "finish");
    Object.assign(button.style, { left: `${box.x}px`, top: `${box.y}px`, width: `${box.width}px` });
    button.querySelector("canvas").style.height = `${box.height}px`;
    field.append(button);
  });
  mark();
  if (focused) nodeAt(state.node).focus();
}

function nodeButton(title, kind, still, words, onclick) {
  const name = make("span", { class: "name" }, title);
  if (kind) name.append(" ", make("i", {}, kind));
  return make("button", { type: "button", class: "node", onclick },
    still, name,
    ...words.map(({ text, heard }) => make("span", { class: heard ? "heard" : "quiet", title: text }, text)));
}

const nodeAt = (index) => $("field").querySelector(`[data-node="${index}"]`);

function mark() {
  $("field").querySelectorAll(".node").forEach((button) => {
    const chosen = Number(button.dataset.node) === state.node;
    button.setAttribute("aria-pressed", chosen && !state.input);
    button.tabIndex = chosen ? 0 : -1; // Tab reaches the path once, the arrows move in it
  });
  $("lines").querySelectorAll("path").forEach((line) => {
    line.classList.toggle("near", !state.input && line.dataset.ends.split(" ").includes(String(state.node)));
  });
  markInputs();
}

function choose(index, step = null, walking = false) {
  place(index, step);
  remember(`${step === null ? "node" : "step"}=${encodeURIComponent(state.chosen)}`, walking);
}

function place(index, step = null) {
  state.input = state.wanted = null;
  state.node = index;
  state.step = step;
  const { nodes, steps } = state.path;
  state.chosen = steps[step ?? nodes[index].steps.at(-1)].name;
  mark();
  drawStep();
  tellChosen();
  nodeAt(index).scrollIntoView({ block: "nearest", inline: "nearest" });
}

// Follow the lines from the chosen step, or start from the last one.
function walk(key) {
  const { nodes } = state.path;
  const at = (index) => nodeAt(index).getBoundingClientRect();
  const here = at(state.node);
  let next;
  if (key === "ArrowUp") next = nodes[state.node].inputs[0];
  else if (key === "ArrowDown") next = nodes.findIndex((node) => node.inputs.includes(state.node));
  else if (key === "Home") next = 0;
  else if (key === "End") next = nodes.length - 1;
  else {
    const side = key === "ArrowLeft" ? -1 : 1;
    next = nodes.map((_, index) => index)
      .filter((index) => Math.abs(at(index).top - here.top) < 2 && side * (at(index).left - here.left) > 0)
      .sort((a, b) => side * (at(a).left - at(b).left))[0];
  }
  if (next === undefined || next < 0) return;
  choose(next, null, true);
  nodeAt(next).focus({ preventScroll: true });
}

// -- where you are ---------------------------------------------------------

// Every step or input that is chosen is a place to go back to. It is in the address, so that a browser's own
// Back works; the app is told, as it also goes back to the patch before. A walk along the path is one step.
let walked = false;
function remember(where, walking = false) {
  const again = walking && walked;
  walked = walking;
  const address = `#${where}`;
  if (address === location.hash) return;
  if (again) history.replaceState(null, "", address);
  else history.pushState(null, "", address);
  app?.postMessage({ place: address, walking: again });
}

// Show the place in the address. One that is gone, as the patch was edited, is the finished picture.
function read() {
  const [, kind, name] = location.hash.match(/^#(node|step|input)=(.+)$/) ?? [];
  let chosen = null;
  try {
    chosen = name && decodeURIComponent(name);
  } catch { /* not one of ours */ }
  state.input = null;
  state.wanted = kind === "input" ? chosen : null;
  state.chosen = kind === "input" ? state.chosen : chosen;
  return kind;
}

function visit() {
  walked = false;
  const kind = read();
  if (!state.path) return;
  const { steps, nodes } = state.path;
  if (state.wanted && inputs.has(state.wanted)) {
    showInput(state.wanted);
    return;
  }
  const step = steps.findIndex(({ name }) => name === state.chosen);
  const index = nodes.findIndex((node) => node.steps.includes(step));
  const { wanted } = state;
  place(index < 0 ? nodes.length - 1 : index, kind === "step" && index >= 0 ? step : null);
  state.wanted = wanted;
}
addEventListener("popstate", visit);
addEventListener("hashchange", visit); // both may come, and the second changes nothing

// -- the chosen step -------------------------------------------------------

function drawStep() {
  const { path, node: index } = state;
  const node = path.nodes[index];
  const pile = node.steps.length > 1;
  rows.clear();
  const only = pile ? state.step : node.steps[0];
  $("step").replaceChildren(...(only === null ? aboutPile(node, index) : aboutStep(only, pile ? node : null, index)));
  $("step").scrollTop = 0;
}

function aboutPile(node, index) {
  const { steps } = state.path;
  const kinds = node.title === "finish" ? "Bloom and grade, which make the picture" : `${node.steps.length} modules drawn as one step`;
  return [
    picture("node", index, `Picture of ${node.title}`),
    heading(node.title),
    make("p", { class: "quiet" }, kinds),
    make("h3", {}, "In this step"),
    make("div", { class: "members" }, ...node.steps.map((step) => {
      const words = steps[step].sound.map(({ field, features }) => ({ text: soundWords(field, features), heard: true }));
      return nodeButton(steps[step].name, "", picture("step", step), words, () => {
        choose(index, step);
        $("step").querySelector("button").focus();
      });
    })),
  ];
}

function heading(title) {
  return make("div", { class: "heading" }, make("h2", {}, title),
    make("button", { type: "button", onclick: fill }, "Full screen", caps(byId.fill.show)));
}

const soundWords = (field, features) =>
  (field ? `${features.join(", ")}: ${field}` : `hears ${features.join(", ")}`).replaceAll("_", " ");

function aboutStep(number_, pile, index) {
  const { path } = state;
  const step = path.steps[number_];
  const parts = [picture("step", number_, `Picture of ${step.name}`)];
  if (pile) {
    parts.push(make("p", {}, link(`Back to ${pile.title}`, () => {
      choose(index);
      nodeAt(index).focus();
    })));
  }
  parts.push(
    heading(step.name),
    make("p", { class: "quiet" }, `${step.module.replace(/Module$/, "")}, module ${number_ + 1} of ${path.steps.length}`),
  );

  const left = make("div");
  if (step.sound.length || step.moves.length) {
    left.append(make("h3", {}, "What moves it"), make("ul", {},
      ...step.sound.map(({ field, features }) => make("li", { class: "heard" }, soundWords(field, features))),
      ...(step.moves.length ? [make("li", { class: "quiet" }, `moves: ${step.moves.join(", ")}`)] : [])));
  }
  if (step.inputs.length) {
    left.append(make("h3", {}, "Takes in"), make("ul", {}, ...step.inputs.map(({ source, field }) =>
      make("li", {}, link(source, () => chooseName(source)), ...(field ? [" ", make("span", { class: "quiet" }, `as ${field}`)] : [])))));
  }
  const users = path.steps.filter((other) => other.inputs.some(({ source }) => source === step.name));
  if (users.length) {
    left.append(make("h3", {}, "Goes into"), make("ul", {}, ...users.map(({ name }) =>
      make("li", {}, link(name, () => chooseName(name))))));
  }
  if (step.empty_inputs.length) {
    left.append(make("h3", {}, "Inputs with nothing in them"), make("p", { class: "quiet" }, step.empty_inputs.join(", ")));
  }

  const right = make("div");
  if (step.values.length) {
    const heard = new Set(step.sound.map(({ field }) => field));
    right.append(make("h3", {}, "Values"), make("dl", {}, ...step.values.map((value) => valueRow(value, heard))));
  }
  parts.push(make("div", { class: "columns" }, left, right));
  return parts;
}

function valueRow(about, heard) {
  const { name, value, min, max, kind, doc, bound } = about;
  const bar = make("div", { class: "bar" });
  if (!bound && kind !== "bool" && max > min) {
    const dot = make("b");
    dot.style.left = `${Math.min(100, Math.max(0, (100 * (value - min)) / (max - min)))}%`;
    bar.append(dot);
  }
  const moved = heard.has(name.replace(/\.[xy]$/, ""));
  const middle = bound && kind !== "bool" ? make("canvas", { class: "trace", width: 240, height: 48 })
    : bound || kind === "bool" ? make("span") : bar;
  const row = make("div", { class: moved ? "value heard" : "value", title: doc || null },
    make("dt", {}, name), middle, make("dd", {}, valueWords(about, value)));
  rows.set(name, { about, row, middle, past: [] });
  return row;
}

function valueWords({ kind, unit }, value) {
  if (value === null || value === undefined) return "not used";
  if (kind === "bool") return value ? "on" : "off";
  return `${number(value)}${unit ? ` ${unit}` : ""}`;
}

const link = (words, onclick) => make("button", { type: "button", class: "link", onclick }, words);

function chooseName(name) {
  const { steps, nodes } = state.path;
  const step = steps.findIndex((other) => other.name === name);
  const index = nodes.findIndex((node) => node.steps.includes(step));
  choose(index, nodes[index].steps.length > 1 ? step : null);
  nodeAt(index).focus();
}

// -- live ------------------------------------------------------------------

const rows = new Map(); // of the values of the chosen step, by name
const sheets = new Map(); // the last pictures, by the name of their sheet
const TRACE_S = 4;

const chosenNames = () => {
  const { steps, nodes } = state.path;
  return (state.step === null ? nodes[state.node].steps : [state.step]).map((step) => steps[step].name);
};

// Full screen, the show draws at its full size and sends no other picture.
let alone = false;

function tellChosen() {
  ask("choose", { steps: chosenNames(), alone }).catch(() => {}); // the frames say when the show is gone
}

async function fill() {
  await $("alone").requestFullscreen();
  paint($("alone-picture"), "chosen", 0);
}

document.addEventListener("fullscreenchange", () => {
  alone = document.fullscreenElement === $("alone");
  if (!alone) $("step").querySelector(".heading button")?.focus();
  tellChosen();
});
$("alone").addEventListener("click", () => document.exitFullscreen());

// -- keys ------------------------------------------------------------------

// Every key is defined here once: what it does, the caps beside a button and the list under ?. There are few,
// each a plain key; those with Command belong to the browser or the app.
const ACTIONS = [
  { id: "walk", group: "Look", label: "Follow the path", keys: ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"],
    show: ["\u2191", "\u2193", "\u2190", "\u2192"], repeat: true, can: () => state.path, run: walk },
  { id: "fill", group: "Look", label: "Full screen, and back", keys: ["f"], show: ["F"], can: () => state.path,
    run: () => (document.fullscreenElement ? document.exitFullscreen() : fill()) },
  { id: "toggle", group: "Hear", label: "Stop or play", keys: [" "], show: ["Space"], can: () => app,
    run: () => app.postMessage({ toggle: true }) },
  { id: "again", group: "Hear", label: "Play again from the start", keys: ["r"], show: ["R"], can: () => state.path,
    run: () => ($("moment").disabled ? say("Live sound has no start to go back to") : seek(0)) },
  { id: "scene", group: "Hear", label: "Go to a scene", keys: [..."123456789"], show: ["1\u20139"],
    can: () => $("scene").options.length, run: (key) => goScene(Number(key) - 1) },
  { id: "help", group: "Go", label: "This list", keys: ["?"], show: ["?"], can: () => true, run: () => toggleHelp() },
];
const byId = Object.fromEntries(ACTIONS.map((action) => [action.id, action]));
const ELSEWHERE = [ // the keys of the browser and the app
  { group: "Go", label: "Back", show: ["\u2318", "["], can: () => true },
  { group: "Go", label: "Patch above or below in the list", show: ["\u2318", "\u2191", "\u2193"], can: () => app },
];

const caps = (keys) => make("span", { class: "caps", "aria-hidden": "true" }, ...keys.map((key) => make("kbd", {}, key)));

document.addEventListener("keydown", (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
  const { target } = event;
  if ($("help").open && event.key !== "?") return; // its own keys, such as Escape
  if (target.closest("input, select, textarea")) return;
  // They press the button that Tab reached. In the path, Space does what it does everywhere.
  if (event.key === "Enter" || (event.key === " " && target.closest("button, a") && !target.closest("#field"))) return;
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  const action = ACTIONS.find(({ keys }) => keys.includes(key));
  if (!action?.can()) return;
  event.preventDefault();
  if (event.repeat && !action.repeat) return;
  action.run(key);
});

// Keys work after any click: a button or menu that the mouse used does not keep them.
document.addEventListener("click", (event) => {
  if (event.detail && event.target.closest("button, input")) release(event.target.closest("button, input"));
});
document.addEventListener("change", (event) => release(event.target));
const release = (control) => setTimeout(() => {
  if (document.activeElement === control && !control.closest("#field, dialog")) control.blur();
});

function toggleHelp() {
  const help = $("help");
  if (help.open) return help.close();
  const groups = Map.groupBy([...ACTIONS, ...ELSEWHERE].filter((action) => action.can()), ({ group }) => group);
  help.replaceChildren(...[...groups].flatMap(([group, actions]) => [
    make("h2", {}, group),
    make("dl", {}, ...actions.map(({ label, show }) => make("div", {}, make("dt", {}, label), make("dd", {}, caps(show))))),
  ]));
  help.showModal();
}
$("help").addEventListener("click", (event) => event.target === $("help") && $("help").close());
$("keys").append(caps(byId.help.show));
$("keys").addEventListener("click", toggleHelp);

const SCALES = [1, 1 / 2, 1 / 3, 1 / 4];
function drawSizes({ size, scale }) {
  const full = size.map((side) => side / scale);
  const words = SCALES.map((part) => full.map((side) => Math.round(side * part)).join(" \u00d7 "));
  $("size-label").hidden = false;
  if ([...$("size").options].map((option) => option.textContent).join() !== words.join()) {
    $("size").replaceChildren(...words.map((word, index) => make("option", { value: SCALES[index] }, word)));
  }
  const nearest = SCALES.reduce((a, b) => (Math.abs(b - scale) < Math.abs(a - scale) ? b : a));
  if (document.activeElement !== $("size")) $("size").value = nearest;
}

function paint(canvas, name, index) {
  const sheet = sheets.get(name);
  if (!sheet || index < 0) return;
  const [width, height] = sheet.cell;
  if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height });
  const [column, row] = [index % sheet.columns, Math.floor(index / sheet.columns)];
  canvas.getContext("2d").drawImage(sheet.image, column * width, row * height, width, height, 0, 0, width, height);
}

// The frame as an object, with an image in each of its sheets.
async function newest(after) {
  const answer = await fetch(`live?after=${after}`);
  if (!answer.ok) throw new Error((await answer.json()).message);
  const data = await answer.arrayBuffer();
  let at = 4 + new DataView(data).getUint32(0);
  const frame = JSON.parse(new TextDecoder().decode(new Uint8Array(data, 4, at - 4)));
  frame.sheets = await Promise.all((frame.sheets ?? []).map((sheet) => {
    const packed = new Blob([new Uint8Array(data, at, sheet.bytes)], { type: "image/jpeg" });
    at += sheet.bytes;
    return createImageBitmap(packed).then((image) => ({ ...sheet, image }));
  }));
  return frame;
}

async function follow() {
  for (let number_ = 0; ;) {
    let frame;
    try {
      frame = await newest(number_);
    } catch {
      return ended();
    }
    if (frame.ended) return ended();
    if (frame.number !== number_ && frame.version !== state.path?.id) {
      const path = await ask(`path/${frame.version}`).catch(() => null); // it may have changed again
      if (path) {
        await show(path);
        tellChosen();
        refresh(); // on its own: live sound is followed for as long as the show runs
      }
    }
    if (document.hidden) await pause(500); // nobody looks
    else await new Promise(requestAnimationFrame);
    if (frame.number !== number_ && frame.version === state.path?.id) drawFrame(frame);
    number_ = frame.number;
    drawState(frame);
  }
}

function drawFrame(frame) {
  state.frame = frame;
  const names = chosenNames();
  const current = names.length === frame.chosen.length && names.every((name, index) => name === frame.chosen[index]);
  for (const sheet of frame.sheets) {
    if (sheet.name !== "path" && !current) {
      sheet.image.close();
      continue; // of the step chosen before
    }
    sheets.get(sheet.name)?.image.close();
    sheets.set(sheet.name, sheet);
    document.querySelectorAll(`canvas[data-sheet="${sheet.name}"]`)
      .forEach((canvas) => paint(canvas, sheet.name, Number(canvas.dataset.cell)));
  }
  drawInputs(frame);
  if (current) rows.forEach((row, name) => drawValue(row, frame.values[name], frame.t));
  if (!moving) {
    if (!$("moment").disabled) $("moment").value = frame.t;
    $("time").textContent = clock(frame.t);
    drawHead();
  }
}

function drawValue({ about, row, middle, past }, value, t) {
  row.lastChild.textContent = valueWords(about, value);
  if (!middle.getContext || value === null || value === undefined) return;
  if (past.length && t < past.at(-1)[0]) past.length = 0; // the show moved back
  past.push([t, value]);
  while (past[0][0] < t - TRACE_S) past.shift();
  trace(middle, past, t, about.min, about.max, row.classList.contains("heard"));
}

// Draw what a number did over the last seconds. The range grows to hold it.
function trace(canvas, past, t, min, max, heard) {
  const numbers = past.map(([, value]) => value);
  const [low, high] = [Math.min(min, ...numbers), Math.max(max, ...numbers)];
  const pen = canvas.getContext("2d");
  pen.clearRect(0, 0, canvas.width, canvas.height);
  pen.strokeStyle = getComputedStyle(canvas).getPropertyValue(heard ? "--sound" : "--text");
  pen.lineWidth = 2.5;
  pen.beginPath();
  for (const [when, value] of past) {
    const y = canvas.height - 3 - (canvas.height - 6) * ((value - low) / (high - low || 1));
    pen.lineTo(canvas.width * (1 - (t - when) / TRACE_S), y);
  }
  pen.stroke();
}

// -- the inputs ------------------------------------------

const inputs = new Map(); // by key: what it is, its button and its past
const CLOCK = "BeatClock"; // the feature by which a patch reads the gear, or its own tempo

const controlName = (control) => {
  const [word, kind] = [["CC", "cc"], ["Note", "note"], ["Program", "program"]].find(([, name]) => name in control);
  return `${word} ${control[kind]}`;
};

// What comes in, by key. A control that is mapped keeps its key while it is still.
function inputsOf({ sound, features, controls, gear }) {
  const found = new Map();
  if (sound) found.set("sound", { kind: "sound", title: "Sound" });
  const read = state.path.steps.flatMap((step) => step.sound.flatMap((one) => one.features));
  for (const name of new Set([...read, ...Object.keys(features)])) {
    if (name !== CLOCK) found.set(`feature ${name}`, { kind: "feature", name, title: name.replaceAll("_", " ") });
  }
  if (gear || read.includes(CLOCK) || CLOCK in features) found.set("clock", { kind: "clock", name: CLOCK, title: "Clock" });
  for (const control of controls) {
    const target = control.key ?? control.action;
    const title = controlName(control);
    const key = `control ${title} ${control.device} ${control.channel} ${target} ${JSON.stringify(control.args ?? "")}`;
    found.set(key, { kind: "control", title, control });
  }
  return found;
}

// The values that an input drives, as [step, field]. A step that listens itself has no field.
function drives({ kind, name, control }) {
  const { steps } = state.path;
  if (kind === "control") {
    if (!control.key) return [];
    const at = control.key.indexOf(".");
    const step = steps.findIndex((other) => other.name === control.key.slice(0, at));
    return step < 0 ? [] : [[step, control.key.slice(at + 1)]];
  }
  return steps.flatMap((step, index) => step.sound
    .filter(({ features }) => kind === "sound" ? features.some((feature) => feature !== CLOCK) : features.includes(name))
    .map(({ field }) => [index, field]));
}

function drawInputs({ inputs: now, t, status }) {
  const found = inputsOf(now);
  if ([...found.keys()].join("\n") !== [...inputs.keys()].join("\n")) {
    for (const key of inputs.keys()) if (!found.has(key)) inputs.delete(key);
    const known = new Map(inputs);
    inputs.clear();
    found.forEach((about, key) => inputs.set(key, known.get(key) ?? { past: [], button: inputButton(key, about) }));
    const focused = document.activeElement;
    $("inputs").replaceChildren(...[...inputs.values()].map(({ button }) => button));
    if ($("inputs").contains(focused)) focused.focus();
    $("inputs").hidden = !inputs.size;
    marked = false;
    if (state.input && !inputs.has(state.input)) {
      state.input = null;
      drawStep();
    }
    if (inputs.has(state.wanted)) showInput(state.wanted);
  }
  found.forEach((about, key) => {
    const input = Object.assign(inputs.get(key), about);
    const value = numberOf(about, now);
    if (value !== null && value !== undefined) {
      if (input.past.length && t < input.past.at(-1)[0]) input.past.length = 0;
      input.past.push([t, value]);
      while (input.past[0][0] < t - TRACE_S) input.past.shift();
    }
    drawInputPicture(input, input.button.querySelector("canvas"), now, t);
    const words = inputWords(input, now, status);
    const line = input.button.lastChild;
    if (line.textContent !== words) line.textContent = words;
  });
  const chosen = inputs.get(state.input);
  const long = $("step").querySelector(".long");
  if (chosen && long) {
    drawInputPicture(chosen, long, now, t);
    $("input-words").textContent = aboutInput(chosen, now, status);
  }
  if (!marked) markInputs();
}

function numberOf({ kind, name, control }, { sound, features, gear }) {
  if (kind === "sound") return sound.level;
  if (kind === "control") return control.value;
  if (kind === "clock") return gear ? gear.beat % 1 : features[name];
  return features[name];
}

function drawInputPicture({ kind, past }, canvas, { sound }, t) {
  const top = { control: 127, sound: 0.3 }[kind] ?? 0.001;
  if (kind !== "sound") return trace(canvas, past, t, 0, top, kind === "feature");
  const pen = canvas.getContext("2d");
  pen.clearRect(0, 0, canvas.width, canvas.height);
  pen.fillStyle = getComputedStyle(canvas).getPropertyValue("--sound");
  const step = canvas.width / sound.bands.length;
  sound.bands.forEach((band, index) => {
    const height = Math.max(1, band * canvas.height);
    pen.fillRect(index * step, canvas.height - height, step - 1.5, height);
  });
}

function inputWords(input, now, status) {
  if (input.kind === "sound") return status.audio === "lost" ? "lost" : now.sound.level < 0.0005 ? "silent" : "playing";
  if (input.kind === "control") return input.control.key ?? input.control.action ?? "not mapped";
  if (input.kind === "clock") return now.gear ? `${now.gear.bpm.toFixed(1)} bpm` : "own tempo";
  const count = drives(input).length;
  return count ? `${count} ${count === 1 ? "value" : "values"}` : "in the code";
}

function aboutInput({ kind, control }, now, { gear, audio }) {
  if (kind === "sound") return `Low to high, now. ${audio === "lost" ? "The device or sound card is lost." : ""}`;
  if (kind === "feature") return "Heard in the sound, over the last 4 seconds.";
  if (kind === "clock") {
    if (!now.gear) return "No gear sends a clock, so the patch counts at its own tempo.";
    const pattern = gear?.pattern ? ` Pattern ${gear.pattern}.` : "";
    const lost = gear && !gear.synced ? " Its clock no longer comes in." : "";
    return `${gear?.device ?? "The gear"}, ${now.gear.bpm.toFixed(1)} bpm, beat ${Math.floor(now.gear.beat) + 1}.${pattern}${lost}`;
  }
  const from = `${control.device ?? "Any device"}${control.channel === null ? "" : `, channel ${control.channel + 1}`}`;
  return control.value === null ? `${from}. It has not moved yet.` : `${from}. Now at ${control.value} of 127.`;
}

function inputButton(key, { kind, title }) {
  return make("button", { type: "button", class: "input", onclick: () => chooseInput(key) },
    make("canvas", { width: 200, height: 52, "aria-hidden": true }),
    make("span", { class: kind === "feature" ? "heard" : null, title }, title), make("span", { class: "quiet" }));
}

function chooseInput(key) {
  if (state.input === key) return choose(state.node, state.step);
  showInput(key);
  remember(`input=${encodeURIComponent(key)}`);
}

function showInput(key) {
  state.input = key;
  state.wanted = null;
  mark();
  drawInput();
}

function drawInput() {
  const input = inputs.get(state.input);
  rows.clear();
  const by = new Map(); // fields, by step
  for (const [step, field] of drives(input)) by.set(step, [...(by.get(step) ?? []), field]);
  const { steps } = state.path;
  const list = [...by].map(([step, fields]) => make("li", {}, link(steps[step].name, () => chooseName(steps[step].name)), " ",
    make("span", { class: "quiet" }, fields.filter(Boolean).join(", ") || "listens itself")));
  const none = {
    control: input.control?.action ? `It runs ${input.control.action}.`
      : input.control?.key ? `${input.control.key} is not in the picture now.`
        : "Nothing is mapped to it. To map it, run: oblique ctl midi.learn key=<value>",
    clock: "No module reads it directly.",
  }[input.kind] ?? "The patch works with it in its own code, so the page cannot tell which values it moves.";
  $("step").replaceChildren(
    make("h2", {}, input.title),
    make("p", { class: "quiet", id: "input-words" }),
    make("canvas", { class: "long", width: 1280, height: 240, "aria-hidden": true }),
    make("h3", {}, "Drives"),
    list.length ? make("ul", {}, ...list) : make("p", { class: "quiet" }, none),
  );
  $("step").scrollTop = 0;
}

// Light up what the chosen input drives, or the inputs of the chosen step.
let marked = false;
function markInputs() {
  marked = inputs.size > 0;
  if (!state.path) return;
  const { nodes } = state.path;
  const input = inputs.get(state.input);
  const driven = new Set(input ? drives(input).map(([step]) => step) : []);
  $("field").querySelectorAll(".node").forEach((button) => {
    button.classList.toggle("driven", nodes[button.dataset.node].steps.some((step) => driven.has(step)));
    button.classList.toggle("by-sound", ["sound", "feature"].includes(input?.kind));
  });
  const own = new Set(state.step === null ? nodes[state.node].steps : [state.step]);
  inputs.forEach((other, key) => {
    const to = drives(other);
    other.button.setAttribute("aria-pressed", key === state.input);
    other.button.classList.toggle("feeds", !input && other.kind !== "sound" && to.some(([step]) => own.has(step)));
    other.button.classList.toggle("unused", other.kind === "control" && !other.control.key && !other.control.action);
  });
}

let told = 0;
function drawState({ status, trails, fps }) {
  const failure = status.error;
  $("problem").hidden = !failure;
  if (failure) {
    const where = failure.file ? ` ${failure.file}${failure.line ? `, line ${failure.line}` : ""}.` : "";
    const words = `The show keeps its last good picture. ${failure.message}${where}`;
    if ($("problem").textContent !== words) $("problem").textContent = words; // read out once
  }
  if (performance.now() - told < 500) return;
  told = performance.now();
  if (fps === undefined) {
    if (!state.path) $("state").textContent = "Waiting for the show";
    return;
  }
  const words = [`Live, ${fps.toFixed(0)} frames a second`];
  if (fps < 55 && trails.length) words.push("trails look shorter than at 60");
  if (status.audio === "lost") words.push("sound lost");
  if (status.frozen) words.push("output frozen");
  $("state").textContent = words.join(", ");
  if (status.drawing && !alone) drawSizes(status.drawing);
  if (status.scene && document.activeElement !== $("scene")) $("scene").value = status.scene.name;
}

function ended() {
  stale(true);
  $("state").textContent = "The show has ended";
}

// What the page shows around the path. The track takes a while to listen to.
let refreshing = 0;
async function refresh() {
  const turn = ++refreshing;
  for (;;) {
    const about = await ask("about").catch(() => null);
    if (!about || turn !== refreshing) return;
    drawScenes(about);
    if (about.track && !about.track.live) return drawTrack(about.track);
    if (about.track) drawHeard(about.track);
    await pause(about.track ? 200 : 500);
  }
}

function drawScenes({ scenes, initial_scene }) {
  $("scene-label").hidden = !scenes.length;
  const shown = [...$("scene").options].map((option) => option.value);
  if (shown.join("\n") === scenes.join("\n")) return;
  $("scene").replaceChildren(...scenes.map((name) => make("option", { value: name }, name)));
  if (initial_scene) $("scene").value = initial_scene;
}

async function steer(address, body) {
  try {
    await ask(address, body);
    return true;
  } catch (error) {
    say(error.message);
    return false;
  }
}

function say(words) {
  $("state").textContent = words;
  told = performance.now() + 3000; // long enough to be read
}

const seek = (t) => steer("seek", { t });

function goScene(index) {
  const name = $("scene").options[index]?.value;
  if (!name) return say(`There is no scene ${index + 1}`);
  $("scene").value = name;
  steer("scene", { name });
}

// -- the track -------------------------------------------------------------

// The sound so far is lighter than what is to come: both fills change at the head.
function wash(name, width) {
  const ends = { gradientUnits: "userSpaceOnUse", x1: 0, x2: width, y1: 0, y2: 0 };
  return make("linearGradient", { id: name, ...ends },
    make("stop", { class: `${name} past`, "data-head": true }), make("stop", { class: `${name} coming`, "data-head": true }));
}

function drawHead() {
  const { value, max, disabled } = $("moment");
  const part = disabled ? 1 : value / max;
  $("wave").querySelectorAll("[data-head]").forEach((stop) => stop.setAttribute("offset", part));
}

// Live sound has no end and nothing to come. The last two minutes run through, the newest at the right.
function drawHeard({ duration, levels, step }) {
  $("moment").disabled = true;
  $("end").textContent = "live";
  const wave = $("wave");
  wave.setAttribute("viewBox", `0 0 ${duration} 52`);
  if (!levels.length) return wave.replaceChildren();
  const start = duration - (levels.length - 1) * step;
  const top = levels.map((level, index) => `${start + index * step},${51 - 40 * level}`);
  wave.replaceChildren(wash("level", duration), make("polygon", { fill: "url(#level)", points: `${start},52 ${top.join(" ")} ${duration},52` }));
  drawHead();
}

function drawTrack({ duration, levels, kicks }) {
  $("moment").disabled = false;
  $("moment").max = Math.max(duration, Number($("moment").value));
  $("end").textContent = clock(Number($("moment").max));
  const wave = $("wave");
  wave.setAttribute("viewBox", `0 0 ${$("moment").max} 52`);
  wave.replaceChildren();
  if (!levels.length) return;
  const x = (index) => (index * duration) / levels.length;
  const top = levels.map((level, index) => `${x(index)},${51 - 40 * level}`);
  wave.replaceChildren(
    wash("level", $("moment").max),
    wash("kick", $("moment").max),
    make("polygon", { fill: "url(#level)", points: `0,52 ${top.join(" ")} ${duration},52` }),
    ...kicks.map((kick) => make("line", { stroke: "url(#kick)", x1: kick, x2: kick, y1: 2, y2: 10 })),
  );
  drawHead();
}

let moving = false; // the hand is on the track
$("moment").addEventListener("input", () => {
  moving = true;
  $("time").textContent = clock(Number($("moment").value));
  drawHead();
});
$("moment").addEventListener("change", async () => {
  await seek(Number($("moment").value));
  moving = false;
});
$("scene").addEventListener("change", () => steer("scene", { name: $("scene").value }));
$("size").addEventListener("change", async () => {
  const scale = Number($("size").value);
  if (await steer("scale", { scale })) app?.postMessage({ scale }); // for the patches after this one
});

let width = 0;
new ResizeObserver(() => {
  const now = $("path").clientWidth;
  if (now === width || !state.path) return;
  width = now;
  drawPath();
}).observe($("path"));

async function start() {
  const { patch } = await ask("about");
  document.title = `${patch}, light path`;
  $("patch").textContent = patch;
  if (read() === "step") state.step = 0; // show() finds which
  return follow();
}
start().catch(() => { $("state").textContent = "Oblique has stopped. Run oblique path again."; });
