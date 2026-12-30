// The light path page: on stills of a patch that is not running, or live beside a running show.
// It draws what the server read from the patch and changes nothing in it.
// Names and messages come from the patch, so they are only ever set as text.

const $ = (id) => document.getElementById(id);
const state = {
  moment: null, // the one shown: steps and nodes
  asked: 0, // id of the one asked for last
  node: null, // the chosen node, and in a pile the chosen step
  step: null,
  chosen: null, // its name, to choose it again in the next moment
  live: false, // follows a running show; the moments are then versions of its path
  frame: null, // live: what came with the last one
  input: null, // live: the key of the chosen input, while the right side shows that and not the step
};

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
  const svg = ["path", "polygon", "line"].includes(tag);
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

// A picture of the moment: that of a node, or of a step in the chosen one. Live it is a canvas, which
// drawFrame fills from the sheet it names.
function picture(kind, index, alt = "") {
  if (!state.live) return make("img", { src: `moment/${state.moment.id}/${kind}/${index}`, alt });
  const { nodes } = state.moment;
  const node = nodes[state.node];
  const [sheet, cell] = kind === "node" && !alt ? ["path", index]
    : alt ? ["chosen", 0] : ["members", node.steps.indexOf(index)];
  const canvas = make("canvas", { "data-sheet": sheet, "data-cell": cell, "aria-label": alt || null, role: alt ? "img" : null });
  canvas.style.aspectRatio = state.moment.aspect;
  if (sheet === "chosen") paint(canvas, "path", kind === "node" ? index : state.node); // until its own has come
  return canvas;
}

function number(value) {
  if (value === null) return "";
  if (Number.isInteger(value)) return String(value);
  return Math.abs(value) >= 100 ? value.toFixed(0) : String(Number(value.toPrecision(3)));
}

// -- moments ---------------------------------------------------------------

async function go(again = false) {
  const t = Number($("moment").value);
  const scene = $("scene").value || null;
  let moment;
  try {
    moment = await ask("moment", { t, scene, again });
    state.asked = moment.id;
    while (moment.state === "waiting" || moment.state === "drawing") {
      stale(true);
      const share = moment.total ? ` ${Math.floor((100 * moment.done) / moment.total)}%` : "";
      $("state").textContent = `Drawing ${clock(t)}${share}`;
      await pause(150);
      if (state.asked !== moment.id) return;
      moment = await ask(`moment/${moment.id}`);
    }
  } catch (error) {
    $("state").textContent = error instanceof TypeError ? "Oblique has stopped. Run oblique path again." : error.message;
    return;
  }
  if (state.asked !== moment.id || moment.state === "dropped") return;
  if (moment.state === "failed") return failed(moment);
  await show(moment);
  stale(false);
  const count = moment.steps.length;
  $("state").textContent = `${clock(moment.t)}, ${count} ${count === 1 ? "module" : "modules"}`;
}

// Draw another moment, with the step that was chosen before if it is still there.
async function show(moment) {
  state.moment = moment;
  const found = moment.nodes.findIndex((node) => node.steps.some((step) => moment.steps[step].name === state.chosen));
  state.node = found >= 0 ? found : moment.nodes.length - 1;
  const { steps } = moment.nodes[state.node];
  if (state.step !== null) state.step = steps.find((step) => moment.steps[step].name === state.chosen) ?? null;
  await drawPath();
  if (state.input) drawInput();
  else drawStep();
}

function stale(old) {
  $("field").classList.toggle("old", old);
  $("step").classList.toggle("old", old);
}

function failed(moment) {
  const { message, hint, file, line } = moment.error;
  $("state").textContent = `${clock(moment.t)} could not be drawn`;
  $("step").classList.remove("old");
  $("step").replaceChildren(
    make("div", { class: "problem", role: "alert" },
      make("h2", {}, "The patch could not be drawn"),
      make("pre", {}, message),
      ...(file ? [make("p", { class: "quiet" }, line ? `${file}, line ${line}` : file)] : []),
      ...(hint ? [make("p", {}, hint)] : []),
      make("p", {}, "Correct the file, then press Draw again.")),
  );
}

// -- the path --------------------------------------------------------------

async function drawPath() {
  const { moment } = state;
  const pane = $("path");
  const style = getComputedStyle(pane);
  const room = pane.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  const layout = await ask(`moment/${moment.id}/layout?width=${Math.max(200, room)}`);
  if (moment !== state.moment) return;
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
    const node = moment.nodes[index];
    const button = nodeButton(node.title, node.kind, picture("node", index), node.words, () => choose(index));
    button.dataset.node = index;
    button.classList.toggle("pile", node.steps.length > 1 && node.title !== "finish");
    Object.assign(button.style, { left: `${box.x}px`, top: `${box.y}px`, width: `${box.width}px` });
    button.querySelector("img, canvas").style.height = `${box.height}px`;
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

function choose(index, step = null) {
  state.input = null;
  state.node = index;
  state.step = step;
  const { nodes, steps } = state.moment;
  state.chosen = steps[step ?? nodes[index].steps.at(-1)].name;
  mark();
  drawStep();
  tellChosen();
  nodeAt(index).scrollIntoView({ block: "nearest", inline: "nearest" });
}

$("field").addEventListener("keydown", (event) => {
  const { nodes } = state.moment ?? {};
  if (!nodes || event.altKey || event.ctrlKey || event.metaKey) return;
  const place = (index) => nodeAt(index).getBoundingClientRect();
  const here = place(state.node);
  let next;
  if (event.key === "ArrowUp") next = nodes[state.node].inputs[0];
  else if (event.key === "ArrowDown") next = nodes.findIndex((node) => node.inputs.includes(state.node));
  else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    const side = event.key === "ArrowLeft" ? -1 : 1;
    next = nodes.map((_, index) => index)
      .filter((index) => Math.abs(place(index).top - here.top) < 2 && side * (place(index).left - here.left) > 0)
      .sort((a, b) => side * (place(a).left - place(b).left))[0];
  } else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = nodes.length - 1;
  else return;
  event.preventDefault();
  if (next === undefined || next < 0) return;
  choose(next);
  nodeAt(next).focus({ preventScroll: true });
});

// -- the chosen step -------------------------------------------------------

function drawStep() {
  const { moment, node: index } = state;
  const node = moment.nodes[index];
  const pile = node.steps.length > 1;
  rows.clear();
  const only = pile ? state.step : node.steps[0];
  $("step").replaceChildren(...(only === null ? aboutPile(node, index) : aboutStep(only, pile ? node : null, index)));
  $("step").scrollTop = 0;
}

function aboutPile(node, index) {
  const { steps } = state.moment;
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
  const words = make("h2", {}, title);
  if (!state.live) return words;
  return make("div", { class: "heading" }, words, make("button", { type: "button", onclick: fill }, "Full screen"));
}

const soundWords = (field, features) =>
  (field ? `${features.join(", ")}: ${field}` : `hears ${features.join(", ")}`).replaceAll("_", " ");

function aboutStep(number_, pile, index) {
  const { moment } = state;
  const step = moment.steps[number_];
  const parts = [picture("step", number_, `Picture of ${step.name}`)];
  if (pile) {
    parts.push(make("p", {}, link(`Back to ${pile.title}`, () => {
      choose(index);
      nodeAt(index).focus();
    })));
  }
  parts.push(
    heading(step.name),
    make("p", { class: "quiet" }, `${step.module.replace(/Module$/, "")}, module ${number_ + 1} of ${moment.steps.length}`),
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
  const users = moment.steps.filter((other) => other.inputs.some(({ source }) => source === step.name));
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
  const middle = bound && state.live && kind !== "bool" ? make("canvas", { class: "trace", width: 240, height: 48 })
    : bound || kind === "bool" ? make("span") : bar;
  const row = make("div", { class: moved ? "value heard" : "value", title: doc || null },
    make("dt", {}, name), middle, make("dd", {}, valueWords(about, value)));
  if (state.live) rows.set(name, { about, row, middle, past: [] });
  return row;
}

function valueWords({ kind, unit }, value) {
  if (value === null || value === undefined) return "not used";
  if (kind === "bool") return value ? "on" : "off";
  return `${number(value)}${unit ? ` ${unit}` : ""}`;
}

const link = (words, onclick) => make("button", { type: "button", class: "link", onclick }, words);

function chooseName(name) {
  const { steps, nodes } = state.moment;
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
  const { steps, nodes } = state.moment;
  return (state.step === null ? nodes[state.node].steps : [state.step]).map((step) => steps[step].name);
};

// Full screen, the show draws at its full size and sends no other picture.
let alone = false;

function tellChosen() {
  if (state.live) ask("choose", { steps: chosenNames(), alone }).catch(() => {}); // the frames say when the show is gone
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
document.addEventListener("keydown", (event) => {
  if (event.key !== "f" || !state.live || !state.moment || event.ctrlKey || event.metaKey || event.altKey) return;
  if (document.fullscreenElement) document.exitFullscreen();
  else fill();
});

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
    if (frame.number !== number_ && frame.version !== state.moment?.id) {
      const moment = await ask(`moment/${frame.version}`).catch(() => null); // it may have changed again
      if (moment) {
        await show(moment);
        tellChosen();
        await refresh();
      }
    }
    if (document.hidden) await pause(500); // nobody looks
    else await new Promise(requestAnimationFrame);
    if (frame.number !== number_ && frame.version === state.moment?.id) drawFrame(frame);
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
    $("moment").value = frame.t;
    $("time").textContent = clock(frame.t);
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

// -- the inputs of a running show ------------------------------------------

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
  const read = state.moment.steps.flatMap((step) => step.sound.flatMap((one) => one.features));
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
  const { steps } = state.moment;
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
  state.input = state.input === key ? null : key;
  mark();
  if (state.input) drawInput();
  else drawStep();
}

function drawInput() {
  const input = inputs.get(state.input);
  rows.clear();
  const by = new Map(); // fields, by step
  for (const [step, field] of drives(input)) by.set(step, [...(by.get(step) ?? []), field]);
  const { steps } = state.moment;
  const list = [...by].map(([step, fields]) => make("li", {}, link(steps[step].name, () => chooseName(steps[step].name)), " ",
    make("span", { class: "quiet" }, fields.filter(Boolean).join(", ") || "listens itself")));
  const none = {
    control: input.control?.action ? `It runs ${input.control.action}.`
      : input.control?.key ? `${input.control.key} is not in the picture now.`
        : "Nothing is mapped to it. Choose a slider in the panel and press M to map it.",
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
  if (!state.live || !state.moment) return;
  const { nodes } = state.moment;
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
    if (!state.moment) $("state").textContent = "Waiting for the show";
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

// What the page shows around the path of a running show. The track takes a while to listen to.
let refreshing = 0;
async function refresh() {
  const turn = ++refreshing;
  for (;;) {
    const about = await ask("about").catch(() => null);
    if (!about || turn !== refreshing) return;
    drawScenes(about);
    if (about.track) return drawTrack(about.track);
    await pause(500);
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
  } catch (error) {
    $("state").textContent = error.message;
    told = performance.now() + 3000; // long enough to be read
  }
}

// -- the track -------------------------------------------------------------

function drawTrack({ duration, levels, kicks }) {
  $("moment").max = Math.max(duration, Number($("moment").value));
  $("end").textContent = clock(Number($("moment").max));
  const wave = $("wave");
  wave.setAttribute("viewBox", `0 0 ${$("moment").max} 52`);
  wave.replaceChildren();
  if (!levels.length) return;
  const x = (index) => (index * duration) / levels.length;
  const top = levels.map((level, index) => `${x(index)},${51 - 40 * level}`);
  wave.replaceChildren(
    make("polygon", { class: "level", points: `0,52 ${top.join(" ")} ${duration},52` }),
    ...kicks.map((kick) => make("line", { class: "kick", x1: kick, x2: kick, y1: 2, y2: 10 })),
  );
}

let moving = false; // the hand is on the track
$("moment").addEventListener("input", () => {
  moving = true;
  $("time").textContent = clock(Number($("moment").value));
});
$("moment").addEventListener("change", async () => {
  if (state.live) await steer("seek", { t: Number($("moment").value) });
  else go();
  moving = false;
});
$("scene").addEventListener("change", () => (state.live ? steer("scene", { name: $("scene").value }) : go()));
$("size").addEventListener("change", () => steer("scale", { scale: Number($("size").value) }));
$("again").addEventListener("click", () => go(true));

let width = 0;
new ResizeObserver(() => {
  const now = $("path").clientWidth;
  if (now === width || !state.moment) return;
  width = now;
  drawPath();
}).observe($("path"));

async function start() {
  let about = await ask("about");
  document.title = `${about.patch}, light path`;
  $("patch").textContent = about.patch;
  state.live = about.live;
  if (state.live) {
    $("again").hidden = true;
    $("state").removeAttribute("role"); // it changes twice a second
    return follow();
  }
  $("moment").max = Math.max(60, about.t);
  $("moment").value = about.t;
  $("time").textContent = clock(about.t);
  const first = go();
  let scenes = false;
  while (!about.track || !scenes) {
    await pause(500);
    about = await ask("about");
    if (!scenes) drawScenes(about);
    scenes = scenes || about.scenes.length > 0 || Boolean(about.track);
  }
  drawTrack(about.track);
  await first;
}
start().catch(() => { $("state").textContent = "Oblique has stopped. Run oblique path again."; });
