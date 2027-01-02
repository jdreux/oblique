// The light path page, live beside a running show.
// It draws what the server read from the patch. A dial sets a value of the running show, never of the patch's files.
// Names and messages come from the patch, so they are only ever set as text.

const $ = (id) => document.getElementById(id);
const rows = new Map(); // of the values in the panel, by name
const state = {
  path: null, // the version shown: steps and nodes
  node: null, // the chosen node, or null for the whole patch
  step: null, // in a pile, the chosen step
  chosen: null, // its name, to choose it again in the next version
  frame: null, // what came with the last one
  input: null, // the key of the chosen input, while the panel shows that and not the module
  wanted: null, // the key of the input to choose once it is there
  values: {}, // those that can be set, by key
  everything: false, // the panel shows every dial
  swapping: null, // the name of the module that the panel shows others for, and those in choices
  choices: null,
  teaching: null, // while MIDI controls are mapped: what was clicked, or an empty object
  preset: null, // the one that was loaded or saved last
  sounds: 0, // that the show has had: another has another track
  edits: { changes: [], undo: 0, redo: 0, waiting: 0, handed: false, unsaved: null, state: false }, // what the show has that the code does not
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
  const svg = ["path", "polygon", "line", "circle", "linearGradient", "stop"].includes(tag);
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

const FINISH = "finish"; // bloom and grade, which are drawn as one
const isPile = (index) => {
  const { steps, title } = state.path.nodes[index];
  return steps.length > 1 && title !== FINISH;
};
const nodeOf = (step) => state.path.nodes.findIndex((node) => node.steps.includes(step));
// The step that the panel is about, or null while it is closed.
const shownStep = () => (state.node === null ? null : state.step ?? (isPile(state.node) ? null : state.path.nodes[state.node].steps.at(-1)));

// A canvas that drawFrame fills from the sheet it names.
function picture(sheet, cell, alt = "") {
  const canvas = make("canvas", { "data-sheet": sheet, "data-cell": cell, "aria-label": alt || null, role: alt ? "img" : null });
  canvas.style.aspectRatio = state.path.aspect;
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
  const layout = await ask(`path/${path.id}/layout${wide() ? "" : "?width=360"}`);
  state.path = path;
  const step = path.steps.findIndex(({ name }) => name === state.chosen);
  state.node = step < 0 ? null : nodeOf(step);
  if (state.step !== null) state.step = step < 0 ? null : step;
  drawMap(layout);
  if (inputs.has(state.input)) drawInput();
  else { // the same module as before, if one is chosen: stay at the dial that was used
    const { scrollTop } = $("step");
    const dial_ = document.activeElement?.closest(".dial")?.getAttribute("aria-label");
    drawStep();
    $("step").scrollTop = scrollTop;
    if (dial_) [...rows.values()].find(({ words }) => words === dial_)?.face?.focus({ preventScroll: true });
  }
}

function stale(old) {
  $("map").classList.toggle("old", old);
  $("step").classList.toggle("old", old);
}

// -- the map ---------------------------------------------------------------

const PANEL = { own: 400, least: 320, map: 280, step: 40 }; // as in page.css; "map" is what it leaves of the map
const NAMED = 62; // the least width of a picture that has its name under it
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const wide = () => $("map").clientWidth >= 760; // else the light runs down
const map = {
  layout: null, // boxes and lines on the plane
  across: true,
  inside: new Map(), // the boxes of the steps of the open pile
  lines: [], // each with its path, its light and points along it
  cam: { x: 0, y: 0, z: 0, left: 0, top: 0 }, // the point of the plane that is seen at left, top, and how large
  goal: null, // where the camera is going
  size: "", // of the plane, to look at it afresh when it changes
};

function drawMap(layout) {
  const { path } = state;
  const field = $("field");
  const focused = field.contains(document.activeElement);
  map.layout = layout;
  map.across = wide();
  const known = new Map([...field.querySelectorAll("[data-node]")].map((button) => [button.dataset.title, button]));
  field.replaceChildren(...path.nodes.map((node, index) => {
    const title = node.steps.map((step) => path.steps[step].name).join("\n");
    const before = known.get(title); // keeps its picture until the next one comes
    const button = nodeButton(node.title, node.kind,
      before?.querySelector("canvas") ?? picture("path", index), featuresOf(node.steps), () => choose(index));
    button.querySelector("canvas").dataset.cell = index;
    button.dataset.node = index;
    button.dataset.title = title;
    button.classList.toggle("pile", isPile(index));
    return button;
  }));
  map.inside.clear(); // the steps of an open pile went with the rest
  const lines = layout.lines.map(({ points, source, target }) => {
    let d = `M${points[0]}`;
    for (let i = 1; i < points.length; i++) {
      const [[x, y], [X, Y]] = [points[i - 1], points[i]];
      d += map.across ? `C${(x + X) / 2} ${y} ${(x + X) / 2} ${Y} ${X} ${Y}` : `C${x} ${(y + Y) / 2} ${X} ${(y + Y) / 2} ${X} ${Y}`;
    }
    return { source, target, line: make("path", { d }), light: make("circle", { r: 1.7 }) };
  });
  map.lines = lines;
  $("plane").replaceChildren(...lines.map(({ line }) => line));
  $("lines").replaceChildren($("plane"), ...lines.map(({ light }) => light));
  for (const each of lines) { // where its light passes
    const length = each.line.getTotalLength();
    each.points = Array.from({ length: 33 }, (_, i) => each.line.getPointAtLength((length * i) / 32));
  }
  openPile();
  mark();
  const size = `${layout.width} ${layout.height} ${path.nodes.length}`;
  if (size !== map.size) look();
  map.size = size;
  putAll();
  if (focused) nodeAt(state.node ?? path.nodes.length - 1).focus({ preventScroll: true });
}

const featuresOf = (steps) => [...new Set(steps.flatMap((step) => state.path.steps[step].sound.flatMap(({ features }) => features)))];

// Whether the name says already which module it is.
const says = (title, kind) => kind.toLowerCase() === title.replace(/_\d+$/, "").replaceAll("_", "").toLowerCase();

// A picture with its name under it, and a violet dot if the sound moves it.
function nodeButton(title, kind, still, features, onclick) {
  const name = make("span", { class: "name" }, make("span", {}, title));
  const same = says(title, kind);
  if (kind && !same) name.append(make("span", { class: "quiet" }, kind));
  if (features.length) name.append(make("b", { "data-hears": features.join(" ") }));
  const about = [title, same ? "" : kind, features.length ? `hears ${features.join(", ").replaceAll("_", " ")}` : ""];
  return make("button", { type: "button", class: "node", title: about.filter(Boolean).join(", "), onclick }, still, name);
}

const nodeAt = (index) => $("field").querySelector(`[data-node="${index}"]`);
const memberAt = (step) => $("field").querySelector(`[data-step="${step}"]`);

// An open pile shows its steps in its own place, side by side.
function openPile() {
  const field = $("field");
  const { nodes, steps } = state.path;
  const open = state.node !== null && isPile(state.node) ? state.node : null;
  const now = field.querySelector("[data-step]")?.dataset.pile ?? null;
  field.querySelectorAll("[data-node]").forEach((button) => button.classList.toggle("open", Number(button.dataset.node) === open));
  if (String(now) === String(open)) return;
  field.querySelectorAll("[data-step]").forEach((old) => old.remove());
  map.inside.clear();
  if (open === null) return;
  const inside = nodes[open].steps;
  const { x, y, width, height } = map.layout.boxes[open];
  const across = columnsOf(inside.length);
  const [cell, tall] = [width / across, height / across];
  const above = (across - Math.ceil(inside.length / across)) / 2;
  inside.forEach((step, index) => {
    const button = nodeButton(steps[step].name, "", picture("members", index), featuresOf([step]), () => choose(open, step));
    Object.assign(button.dataset, { step, pile: open });
    map.inside.set(step, {
      x: x + (index % across) * cell + cell * 0.06, y: y + (Math.floor(index / across) + above) * tall,
      width: cell * 0.88, height: tall * 0.88 * 0.9,
    });
    field.append(button);
  });
  marked = false;
}
const columnsOf = (count) => Math.ceil(Math.sqrt(count));

// The part of the map that the panel leaves free.
function room() {
  const { clientWidth: width, clientHeight: height } = $("map");
  if (!panelShown()) return { width, height };
  return wide() ? { width: width - $("step").offsetWidth, height } : { width, height: height * 0.34 };
}

// Send the camera to what is chosen, or to the whole patch.
function look(at_once = false) {
  if (!map.layout) return;
  const { width, height } = room();
  if (!width || !height) return;
  const goal = { left: width / 2, top: height / 2 };
  const { boxes } = map.layout;
  const chosen = state.input || state.node === null ? null : map.inside.get(state.step) ?? boxes[state.node];
  if (!chosen) {
    const all = { width: map.layout.width, height: map.layout.height };
    goal.z = Math.min((width * 0.92) / all.width, (height - 76) / all.height, 1.4);
    if (!map.across) goal.z = Math.max(goal.z, Math.min((width * 0.92) / all.width, 1));
    goal.x = all.width / 2;
    goal.y = Math.max(all.height / 2, all.height - (height / 2 - 40) / goal.z); // the end of a long path
  } else {
    const pile = !panelShown();
    const across = pile ? width * 0.94 : Math.min(460, Math.max(120, width * 0.4));
    goal.z = Math.min(across / chosen.width, (height * (pile ? 0.94 : 0.6)) / chosen.height);
    goal.x = chosen.x + chosen.width / 2;
    goal.y = chosen.y + chosen.height / 2 + 10 / goal.z;
  }
  map.goal = goal;
  if (at_once || calm.matches || !map.cam.z) {
    map.cam = { ...goal };
    putAll();
  }
}

const seen = ({ x, y }) => ({ x: (x - map.cam.x) * map.cam.z + map.cam.left, y: (y - map.cam.y) * map.cam.z + map.cam.top });

function putAll() {
  if (!map.layout) return;
  const { cam } = map;
  const put = (button, box) => {
    const { x, y } = seen(box);
    const across = box.width * cam.z;
    button.style.transform = `translate(${x}px, ${y}px)`;
    button.style.width = `${across}px`;
    button.firstChild.style.height = `${box.height * cam.z}px`;
    button.classList.toggle("small", across < NAMED);
  };
  $("field").querySelectorAll("[data-node]").forEach((button) => put(button, map.layout.boxes[button.dataset.node]));
  map.inside.forEach((box, step) => put(memberAt(step), box));
  $("plane").setAttribute("transform", `translate(${cam.left - cam.x * cam.z} ${cam.top - cam.y * cam.z}) scale(${cam.z})`);
}

// Between the frames of the show: move the camera, and the light along the lines.
let ticked = 0;
function tick(now) {
  requestAnimationFrame(tick);
  const past = Math.min(0.1, (now - ticked) / 1000);
  ticked = now;
  const { cam, goal } = map;
  if (goal) {
    const part = 1 - Math.exp(-past * 8);
    let far = 0;
    for (const name of Object.keys(cam)) {
      const left = name === "z" ? Math.log(goal.z / cam.z) : goal[name] - cam[name];
      far = Math.max(far, Math.abs(left) * (name === "z" ? 1000 : name === "x" || name === "y" ? goal.z : 1));
      cam[name] = name === "z" ? cam.z * Math.exp(left * part) : cam[name] + left * part;
    }
    if (far < 0.3) {
      map.cam = { ...goal };
      map.goal = null;
    }
    putAll();
  }
  const { frame } = state;
  if (!frame || calm.matches) return;
  const kick = Math.min(1, Math.max(0, frame.inputs.features.kick ?? 0.4));
  map.lines.forEach(({ line, light, points }, index) => {
    const at = (frame.t + index * 0.25) % 1;
    const { x, y } = seen(points[Math.floor(at * 32)]);
    light.setAttribute("cx", x);
    light.setAttribute("cy", y);
    light.setAttribute("opacity", Math.sin(Math.PI * at) * (0.45 + 0.55 * kick) * (line.classList.contains("far") ? 0.15 : 1));
  });
}
requestAnimationFrame(tick);

function mark() {
  const { nodes } = state.path;
  const { node: chosen, input } = state;
  const near = new Set(chosen === null ? [] : [...nodes[chosen].inputs, ...[...nodes.keys()].filter((index) => nodes[index].inputs.includes(chosen))]);
  const inPile = chosen !== null && isPile(chosen);
  const focus = chosen ?? nodes.length - 1;
  $("field").querySelectorAll(".node").forEach((button) => {
    const step = button.dataset.step && Number(button.dataset.step);
    const index = Number(button.dataset.node);
    const me = step === undefined ? index === chosen && !inPile : step === state.step;
    button.setAttribute("aria-pressed", me && !input);
    const other = !input && chosen !== null && !me && (step === undefined || state.step !== null);
    button.classList.toggle("next", other && (step !== undefined || near.has(index)));
    button.classList.toggle("far", other && step === undefined && !near.has(index));
    // Tab reaches the map once, the arrows move in it
    button.tabIndex = (step === undefined ? index === focus && !inPile : step === (state.step ?? nodes[chosen].steps[0])) ? 0 : -1;
  });
  map.lines.forEach(({ line, source, target }) => {
    const mine = source === chosen || target === chosen;
    line.classList.toggle("near", !input && mine);
    line.classList.toggle("far", !input && chosen !== null && !mine);
  });
  drawCrumbs();
  markInputs();
}

// The way to what is chosen, in the bar at the top.
function drawCrumbs() {
  const { node, step, input } = state;
  const { nodes, steps } = state.path;
  const parts = input ? [inputs.get(input)?.title ?? ""]
    : node === null ? []
      : step === null ? [nodes[node].title]
        : [make("button", { type: "button", onclick: () => choose(node) }, nodes[node].title), steps[step].name];
  $("crumbs").replaceChildren(...parts.flatMap((part) => ["/ ", part, " "]));
  drawBack();
}

function choose(index, step = null, walking = false) {
  place(index, step);
  remember(index === null ? "" : `${step === null ? "node" : "step"}=${encodeURIComponent(state.chosen)}`, walking);
}

function place(index, step = null) {
  stopSwapping();
  state.input = state.wanted = null;
  state.node = index;
  state.step = step;
  const { nodes, steps } = state.path;
  state.chosen = index === null ? null : steps[step ?? nodes[index].steps.at(-1)].name;
  openPile();
  mark();
  drawStep();
  tellChosen();
  look();
  putAll();
}

const whole = () => {
  choose(null);
  nodeAt(state.path.nodes.length - 1).focus({ preventScroll: true });
};

// One step out: from a module in a pile to the pile, and from there to the whole patch.
function out() {
  const { node, step, input } = state;
  if ($("presets").open) return showPresets(false);
  if (state.teaching) return stopTeaching();
  if (state.swapping) {
    stopSwapping();
    return drawStep();
  }
  if (node === null && !input) return;
  if (input || step === null) return whole();
  choose(node);
  (isPile(node) ? memberAt(step) : nodeAt(node)).focus({ preventScroll: true });
}

// Follow the lines from the chosen module, or start from the finished picture.
function walk(key) {
  const { nodes } = state.path;
  const { boxes } = map.layout;
  const go = (index, step = null) => {
    choose(index, step, true);
    (step !== null && isPile(index) ? memberAt(step) : nodeAt(index)).focus({ preventScroll: true });
  };
  if (state.node === null || state.input) return go(key === "Home" ? 0 : state.node ?? nodes.length - 1);
  if (isPile(state.node)) return walkInside(key, go);
  const turned = { ArrowLeft: "ArrowUp", ArrowRight: "ArrowDown", ArrowUp: "ArrowLeft", ArrowDown: "ArrowRight" };
  const way = map.across ? turned[key] ?? key : key;
  let next;
  if (way === "ArrowUp") next = nodes[state.node].inputs[0];
  else if (way === "ArrowDown") next = nodes.findIndex((node) => node.inputs.includes(state.node));
  else if (way === "Home") next = 0;
  else if (way === "End") next = nodes.length - 1;
  else {
    const side = way === "ArrowLeft" ? -1 : 1;
    const [along, beside, size] = map.across ? ["x", "y", "width"] : ["y", "x", "height"];
    const here = boxes[state.node];
    const end = (box) => (map.across ? box[along] + box[size] : box[along]);
    next = [...nodes.keys()]
      .filter((index) => Math.abs(end(boxes[index]) - end(here)) < 2 && side * (boxes[index][beside] - here[beside]) > 0)
      .sort((a, b) => side * (boxes[a][beside] - boxes[b][beside]))[0];
  }
  if (next === undefined || next < 0) return;
  go(next);
}

function walkInside(key, go) {
  const { steps } = state.path.nodes[state.node];
  const across = columnsOf(steps.length);
  const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -across, ArrowDown: across }[key];
  const here = steps.indexOf(state.step);
  const next = key === "Home" || here < 0 ? 0 : key === "End" ? steps.length - 1 : here + by;
  if (steps[next] !== undefined) go(state.node, steps[next]);
}

// A drag moves the map, and a scroll or a pinch goes closer. A click beside the pictures shows the whole patch.
let held = null;
let dragged = false;
$("map").addEventListener("pointerdown", (event) => {
  if (event.button) return;
  held = { x: event.clientX, y: event.clientY };
  dragged = false;
});
$("map").addEventListener("pointermove", (event) => {
  if (!held) return;
  const [x, y] = [event.clientX - held.x, event.clientY - held.y];
  if (!dragged && Math.hypot(x, y) < 6) return;
  if (!dragged) $("map").setPointerCapture(event.pointerId);
  dragged = true;
  $("map").classList.add("held");
  held = { x: event.clientX, y: event.clientY };
  shift(x, y);
});
for (const end of ["pointerup", "pointercancel"]) {
  $("map").addEventListener(end, () => {
    held = null;
    $("map").classList.remove("held");
  });
}
$("map").addEventListener("click", (event) => {
  if (dragged) event.stopPropagation(); // the end of a drag
  else if (!event.target.closest(".node") && state.path && (state.node !== null || state.input)) choose(null);
  dragged = false;
}, true);

function shift(x, y) {
  map.goal = null;
  map.cam.x -= x / map.cam.z;
  map.cam.y -= y / map.cam.z;
  putAll();
}

function zoom(by, event) {
  if (!map.layout) return;
  const { cam } = map;
  const edge = $("map").getBoundingClientRect();
  const [left, top] = [event.clientX - edge.left, event.clientY - edge.top];
  const z = Math.min(12, Math.max(0.05, cam.z * by));
  map.goal = null;
  map.cam = { x: cam.x + (left - cam.left) / cam.z, y: cam.y + (top - cam.top) / cam.z, z, left, top };
  putAll();
}
$("map").addEventListener("wheel", (event) => {
  event.preventDefault();
  if (event.ctrlKey || Math.abs(event.deltaY) >= Math.abs(event.deltaX)) {
    zoom(Math.exp(-event.deltaY * (event.ctrlKey ? 0.01 : event.deltaMode ? 0.05 : 0.002)), event);
  } else shift(-event.deltaX, 0);
}, { passive: false });
let pinched = 1; // Safari and the app tell a pinch in their own way
for (const kind of ["gesturestart", "gesturechange"]) {
  $("map").addEventListener(kind, (event) => {
    event.preventDefault();
    if (kind === "gesturechange") zoom(event.scale / pinched, event);
    pinched = event.scale;
  });
}

// -- where you are ---------------------------------------------------------

// Every step or input that is chosen is a place to go back to. It is in the address, so that a browser's own
// Back works; the app is told, as it also goes back to the patch before. A walk along the path is one step.
let walked = false;
function remember(where, walking = false) {
  const again = walking && walked;
  walked = walking;
  const address = `#${where}`;
  if (address === (location.hash || "#")) return;
  const depth = history.state?.depth ?? 0;
  if (again) history.replaceState({ depth }, "", address);
  else history.pushState({ depth: depth + 1 }, "", address);
  app?.postMessage({ place: where && address, walking: again });
  drawCrumbs();
}
const goBack = () => (app ? app.postMessage({ back: true }) : history.back());
const drawBack = () => { $("back").disabled = app ? !fromApp.back : !(history.state?.depth > 0); };

// -- Oblique.app -----------------------------------------------------------

// What only the app knows: whether there is a patch to go back to, and the name of the sound that was chosen.
let fromApp = { back: false, sound: "" };
const SOUND_OF_ITS_OWN = "The patch\u2019s own sound";
window.oblique = { // what the app calls
  tell(about) {
    fromApp = about;
    drawBack();
    drawSound();
    document.body.classList.toggle("inset", !about.fullScreen);
  },
  settings: () => byId.settings.run(),
  toggle: () => byId.toggle.run(),
  // The home screen covers the page, and the show stands still meanwhile.
  away() {
    playsOnReturn = !paused;
    if (playsOnReturn) stopOrPlay();
  },
  returned() {
    if (playsOnReturn && paused) stopOrPlay();
    playsOnReturn = false;
  },
  keep: (name, value) => (name === "scale" ? steer("scale", { scale: value }) : steer("listen", { wanted: value })),
};

// -- stop and play ---------------------------------------------------------

let paused = false;
let playsOnReturn = false;
let pausing = 0; // requests on their way: what the show says until then is from before
let asking = Promise.resolve(); // one after the other, so that the last one counts

function stopOrPlay() {
  const wanted = !paused;
  drawPaused(wanted);
  pausing++;
  asking = asking.then(() => steer("pause", { on: wanted })).then(() => pausing--);
}

function drawPaused(now) {
  paused = now;
  app?.postMessage({ paused });
  $("toggle").firstChild.data = paused ? "Play" : "Stop";
  $("toggle").title = paused ? "Go on from here" : "Stop here";
  $("state").textContent = paused ? "Stopped" : "";
}

// The app shows its own menus, which know the patches and the sounds, under the button that asks.
function openMenu(menu, button) {
  const { left, bottom } = button.getBoundingClientRect();
  app.postMessage({ menu, x: left, y: bottom + 4 });
}

// The bar is the title bar of the app's window: it moves the window, and a double click makes that large.
if (app) {
  document.body.classList.add("inset");
  document.querySelector("header").addEventListener("mousedown", (event) => {
    if (event.button === 0 && !event.target.closest("button, select, label")) app.postMessage({ drag: event.detail });
  });
}

// A machine that is used is heard instead of what was chosen.
const usedMachine = () => state.frame?.status.plugged_in?.machines.find(({ name }) => name === state.frame.status.plugged_in.used)?.label;
function drawSound() {
  if (!app) return;
  const words = usedMachine() ?? fromApp.sound;
  for (const button of document.querySelectorAll("#sound, #setting-sound")) if (button.firstChild?.textContent !== words) button.replaceChildren(words);
}

// Show the place in the address. One that is gone, as the patch was edited, is the whole patch.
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
  const { steps } = state.path;
  if (state.wanted && inputs.has(state.wanted)) {
    showInput(state.wanted);
    return;
  }
  const step = steps.findIndex(({ name }) => name === state.chosen);
  const { wanted } = state;
  place(step < 0 ? null : nodeOf(step), kind === "step" && step >= 0 ? step : null);
  state.wanted = wanted;
}
addEventListener("popstate", visit);
addEventListener("hashchange", visit); // both may come, and the second changes nothing

// -- the panel -------------------------------------------------------------

const panelShown = () => Boolean(state.input) || shownStep() !== null;

function drawPanel(...parts) {
  const panel = $("step");
  panel.classList.toggle("shown", panelShown());
  panel.inert = !panelShown();
  if (!parts.length) return; // what it showed goes with it
  panel.replaceChildren(...parts);
  panel.scrollTop = 0;
}

// The edge of the panel is dragged, or moved with the arrows, and the width is kept for every patch.
let panelWidth = PANEL.own; // that was asked for, which a small window may have no room for
function widenPanel(width, keep = false) {
  panelWidth = Math.round(Math.max(PANEL.least, width));
  const most = Math.max(PANEL.least, $("map").clientWidth - PANEL.map);
  const now = Math.min(panelWidth, most);
  document.documentElement.style.setProperty("--panel", `${now}px`);
  const grip = $("grip");
  for (const [name, value] of [["valuemin", PANEL.least], ["valuemax", most], ["valuenow", now]]) grip.setAttribute(`aria-${name}`, value);
  rows.forEach((row) => row.canvas && drawValue(row, row.value));
  if (!keep) return;
  panelWidth = now;
  steer("panel", { width: now === PANEL.own ? null : now });
}

{
  const grip = $("grip");
  let from = null;
  grip.addEventListener("pointerdown", (event) => {
    if (event.button) return;
    event.preventDefault();
    grip.setPointerCapture(event.pointerId);
    from = { x: event.clientX, width: $("step").offsetWidth, moved: false };
    grip.classList.add("held");
  });
  grip.addEventListener("pointermove", (event) => {
    if (!from || (!from.moved && Math.abs(event.clientX - from.x) < 3)) return;
    from.moved = true;
    widenPanel(from.width + from.x - event.clientX);
    look();
  });
  for (const end of ["pointerup", "pointercancel"]) grip.addEventListener(end, () => {
    if (from?.moved) widenPanel(panelWidth, true);
    from = null;
    grip.classList.remove("held");
  });
  grip.addEventListener("dblclick", () => { widenPanel(PANEL.own, true); look(); });
  grip.addEventListener("keydown", (event) => {
    const way = { ArrowLeft: 1, ArrowRight: -1 }[event.key];
    if (!way) return;
    event.preventDefault();
    event.stopPropagation(); // the arrows walk the map elsewhere
    widenPanel($("step").offsetWidth + way * PANEL.step, true);
    look();
  });
}

function drawStep() {
  rows.clear();
  const step = shownStep();
  if (step === null) drawPanel();
  else if (state.swapping === state.path.steps[step].name) drawPanel(...aboutSwap(state.path.steps[step]));
  else drawPanel(...aboutStep(step));
}

const soundWords = (field, features) =>
  (field ? `${features.join(", ")}: ${field}` : `hears ${features.join(", ")}`).replaceAll("_", " ");

const DIALS = 8; // that are shown at first

// A button for an action, with its key.
const keyed = (id) => make("button", { type: "button", title: byId[id].label, onclick: byId[id].run }, byId[id].word, caps(byId[id].show));

function aboutStep(number_) {
  const { path } = state;
  const step = path.steps[number_];
  const node = path.nodes[state.node];
  const both = node.title === FINISH && state.step === null; // bloom and grade, shown as one
  const kind = step.module.replace(/Module$/, "");
  const face = picture("chosen", 0, `Picture of ${step.name}`);
  if (!isPile(state.node)) paint(face, "path", state.node); // until its own has come
  const parts = [
    make("button", { type: "button", class: "face", "aria-label": "Full screen", onclick: fill }, face),
    make("div", { class: "heading" }, make("h2", {}, both ? FINISH : step.name),
      keyed(both ? "fill" : "copy")),
    ...(both ? [] : [make("div", { class: "actions" }, ...["fill", "swap", "drop"].map(keyed))]),
    ...aboutKind(step, kind),
  ];

  const shown = new Set(step.values.map(({ name }) => name.replace(/\.[xy]$/, "")));
  const alone = step.sound.filter(({ field }) => !shown.has(field)); // no dial says so
  if (alone.length) parts.push(...alone.map(({ field, features }) => make("p", { class: "heard" }, soundWords(field, features))));
  parts.push(...aboutValues(step));

  const beside = (words, others) => others.length && parts.push(make("h3", {}, words), make("div", { class: "members" }, ...others));
  const mini = (other) => {
    const at = nodeOf(other);
    return nodeButton(path.steps[other].name, "", copyOf(at), featuresOf([other]), () => chooseStep(other));
  };
  if (both) beside("Made of", node.steps.map((other) => nodeButton(path.steps[other].name, "", picture("members", node.steps.indexOf(other)), [], () => choose(state.node, other))));
  const sources = new Set((both ? node.steps.map((other) => path.steps[other]) : [step]).flatMap(({ inputs: from }) => from.map(({ source }) => source)));
  const others = [...path.steps.keys()].filter((other) => !both || !node.steps.includes(other));
  beside("Fed by", others.filter((other) => sources.has(path.steps[other].name)).map(mini));
  beside("Feeds", others.filter((other) => path.steps[other].inputs.some(({ source }) => source === step.name)).map(mini));
  if (step.empty_inputs.length) {
    parts.push(make("h3", {}, "Inputs with nothing in them"), make("p", { class: "quiet" }, step.empty_inputs.join(", ")));
  }
  return parts;
}

// Its patch file and name, which any agent can read, and look up with `oblique describe`.
async function copyPath() {
  const { patch, steps } = state.path;
  const place = `${patch}#${steps[shownStep()].name}`;
  try {
    await navigator.clipboard.writeText(place);
    say(`Copied ${place}`);
  } catch {
    say(`The browser did not allow copying ${place}`);
  }
}

// -- swap and drop ---------------------------------------------------------

const kindOf = (name) => name.replace(/Module$/, "");
const words = (names) => names.join(", ").replaceAll("_", " ");

// Which module it is, and what the code has in its place if it was swapped.
function aboutKind({ name }, kind) {
  const change = state.edits.changes.find(({ module, to, problem }) => module === name && to && !problem);
  if (!change) return says(name, kind) ? [] : [make("p", { class: "quiet kind" }, kind)];
  const parts = [make("p", { class: "quiet kind" }, `${kind}, in place of ${kindOf(change.was)}`)];
  if (change.lost.length) parts.push(make("p", { class: "quiet" }, `Did not carry over: ${words(change.lost)}.`));
  return parts;
}

// The modules that fit in the place of this one, drawn with what feeds it.
function aboutSwap(step) {
  const { choices } = state;
  const face = picture("chosen", 0, `Picture of ${step.name}`);
  paint(face, "chosen", 0);
  const parts = [make("div", { class: "face still" }, face), make("div", { class: "heading" }, make("h2", {}, `Swap ${step.name} for`),
    make("button", { type: "button", onclick: out }, "Cancel", caps(byId.out.show)))];
  if (!choices) return [...parts, make("p", { class: "quiet" }, "Looking for what fits")];
  if (!choices.length) return [...parts, make("p", { class: "quiet" }, "Nothing in the library fits in this place.")];
  const grid = make("div", { class: "choices" }, ...choices.map(({ name, about }, index) => {
    const button = nodeButton(kindOf(name), "", picture("choices", index), [], async () => {
      grid.classList.add("busy");
      if (await change("swap", { module: step.name, to: name })) stopSwapping();
      grid.classList.remove("busy");
      drawStep();
    });
    button.title = about;
    return button;
  }));
  return [...parts, grid];
}

async function startSwapping() {
  const { name } = state.path.steps[shownStep()];
  Object.assign(state, { swapping: name, choices: null });
  drawStep();
  const answer = await ask("choices", { module: name }).catch((error) => say(error.message));
  if (state.swapping !== name) return;
  if (!answer) stopSwapping();
  sheets.get("choices")?.image.close();
  sheets.delete("choices"); // of another module
  state.choices = answer?.choices;
  drawStep();
  $("step").querySelector(".choices button")?.focus({ preventScroll: true });
}

function stopSwapping() {
  if (!state.swapping) return;
  state.swapping = state.choices = null;
  ask("choices", { module: null }).catch(() => {});
}

// One change at a time: the next is made in the patch that this one leaves.
let changing = Promise.resolve();
function change(what, body = {}) {
  changing = changing.then(() => steer(what, body));
  return changing;
}

// One state to try things from, as on an Elektron machine. It is gone when the show ends or the code changes.
async function saveState() {
  await dialled();
  if (await change("save_state")) say("State saved");
}

async function reloadState() {
  waiting.clear(); // what a dial was still to send
  await dialled();
  if (await change("reload_state")) say("Back to the saved state");
  readValues();
}

function drawEdits(edits) {
  if (!edits || JSON.stringify(edits) === JSON.stringify(state.edits)) return;
  if (edits.unsaved && !state.edits.unsaved) say("The change is shown, but not saved");
  state.edits = edits;
  const { changes, undo, waiting, unsaved } = edits;
  const count = changes.length || waiting;
  $("undo").hidden = !undo;
  $("reload-state").disabled = !edits.state;
  $("changes").hidden = !count && !unsaved;
  const many = `${count} ${count === 1 ? "change" : "changes"}`;
  $("changes").textContent = unsaved ? `${count ? `${many}, ` : ""}not saved` : `${many}${changes.length ? "" : " from last time"}`;
  if ($("edits").open) {
    if (count || unsaved) drawChanges();
    else $("edits").close();
  }
  if (state.path && !state.input && !state.swapping) drawStep();
}

function drawChanges() {
  const { changes, waiting, handed, redo, unsaved } = state.edits;
  const button = (text, what) => make("button", { type: "button", onclick: () => change(what) }, text);
  const trouble = unsaved ? [make("p", {}, `${unsaved}.`.replace(/\.\.$/, ".")),
    make("p", { class: "quiet" }, "The show is as you see it. Until this is saved, a new show begins with the changes as they were before.")] : [];
  const again = unsaved ? [button("Save again", "keep")] : [];
  if (!changes.length && unsaved) {
    $("edits").replaceChildren(...trouble, make("div", { class: "actions" }, ...again, ...(redo ? [button("Redo", "redo")] : [])));
    return;
  }
  if (!changes.length) {
    $("edits").replaceChildren(make("p", {}, `You left ${waiting === 1 ? "a change" : `${waiting} changes`} that the code does not have. The show runs without.`),
      make("div", { class: "actions" }, button("Bring back", "resume"), button("Discard", "discard")));
    return;
  }
  const lines = changes.map(({ module, to, was, also, lost, problem }) => {
    const title = to ? `${module}: ${was ? `${kindOf(was)} to ` : ""}${kindOf(to)}` : `${module} dropped`;
    const about = problem ? `Not shown. ${problem}` : [also.length ? `Went with it: ${words(also)}.` : "", lost.length ? `Did not carry over: ${words(lost)}.` : ""].filter(Boolean).join(" ");
    return make("li", {}, title, ...(about ? [make("p", { class: "quiet" }, about)] : []));
  });
  $("edits").replaceChildren(
    make("ul", {}, ...lines),
    ...trouble,
    make("p", { class: "quiet" }, handed
      ? "Handed over. The agent that works on this patch finds them in its journal, and each goes from this list once the code has it."
      : "The show has these, the patch's code does not."),
    make("div", { class: "actions" }, ...again, ...(handed ? [] : [button("Ask the agent to write them", "hand")]), button("Discard", "discard"),
      ...(redo ? [button("Redo", "redo")] : [])),
  );
}
$("changes").addEventListener("click", () => {
  drawChanges();
  openModal($("edits"));
});

function copyOf(node) {
  const canvas = picture("path", node);
  paint(canvas, "path", node);
  return canvas;
}

const link = (words, onclick) => make("button", { type: "button", class: "link", onclick }, words);

function chooseStep(step) {
  const index = nodeOf(step);
  choose(index, state.path.nodes[index].steps.length > 1 ? step : null);
  (memberAt(step) ?? nodeAt(index)).focus({ preventScroll: true });
}

// -- values ----------------------------------------------------------------

const keyOf = (name) => `${state.path.steps[shownStep()].name}.${name}`;

// A dial for each number, those that move first. The rest is said in words.
function aboutValues(step) {
  const heard = new Map(step.sound.map(({ field, features }) => [field, features]));
  const field = ({ name }) => name.replace(/\.[xy]$/, "");
  const rank = (about) => (heard.has(field(about)) ? 0 : step.moves.includes(field(about)) || about.bound ? 1 : 2);
  const used = step.values.filter(({ value }) => value !== null).sort((a, b) => rank(a) - rank(b));
  const numbers = used.filter(({ kind }) => kind !== "bool");
  const shown = state.everything ? numbers : numbers.slice(0, DIALS);
  const parts = [];
  if (shown.length) parts.push(make("div", { class: "dials" }, ...shown.map((about) => dial(about, heard.get(field(about)) ?? []))));
  const more = make("p", { class: "more" });
  if (numbers.length > DIALS) {
    more.append(link(state.everything ? "Show fewer" : `Show all ${numbers.length} dials`, () => {
      state.everything = !state.everything;
      const { scrollTop } = $("step");
      drawStep();
      $("step").scrollTop = scrollTop;
    }));
  }
  const reset = link("", () => {
    const keys = [...rows.values()].map(({ key }) => key).filter((key) => state.values[key]?.set);
    steer("reset", { keys }).then(readValues);
  });
  reset.id = "reset";
  reset.title = "Let the patch decide again. A double click on a dial does it for that one.";
  reset.hidden = true;
  more.append(reset);
  if (used.length) more.append(link("Map to MIDI", byId.teach.run));
  parts.push(more);
  const switches = used.filter(({ kind }) => kind === "bool");
  if (switches.length) {
    parts.push(make("dl", {}, ...switches.map((about) => {
      const now = make("dd");
      const row = { about, key: keyOf(about.name), number: now };
      now.append(link("", () => (state.teaching ? teachValue(row) : set(row, row.value ? 0 : 1))));
      rows.set(about.name, row);
      drawValue(row, about.value);
      return make("div", { class: "value", title: about.doc || null }, make("dt", {}, about.name.replaceAll("_", " ")), now);
    })));
  }
  readValues();
  return parts;
}

// Which values can be set, and which were.
async function readValues() {
  state.values = await ask("values").catch(() => state.values);
  let changed = 0;
  rows.forEach((row) => {
    const { key, face, note, about } = row;
    const { set: was = false, value, bound } = state.values[key] ?? {};
    changed += was;
    if (!note) return;
    const { min, max } = state.values[key] ?? {};
    if (min !== undefined && !bound && (about.min !== min || about.max !== max)) { // it was widened, or put back
      Object.assign(about, { min, max });
      face.setAttribute("aria-valuemin", min);
      face.setAttribute("aria-valuemax", max);
      row.drawn = undefined;
      drawValue(row, row.value);
    }
    offerMore(row);
    face.setAttribute("aria-disabled", !(key in state.values));
    const control = controlOf({ key });
    note.textContent = [row.features.join(", ").replaceAll("_", " "), was ? (bound ? `\u00d7 ${number(value)}` : "set") : "", control && controlName(control)].filter(Boolean).join(", ") || "\u00a0";
  });
  const reset = $("reset");
  if (!reset) return;
  reset.hidden = !changed;
  reset.textContent = changed === 1 ? "Reset the value you set" : `Reset the ${changed} values you set`;
}

const TURN = 220; // pixels of a drag over the whole range

function dial(about, features) {
  const { name, doc, min, max, kind } = about;
  const canvas = make("canvas", { "aria-hidden": true });
  const number_ = make("span", { class: "number", title: "Type a value" });
  const note = make("span", { class: features.length ? "heard" : "quiet" }, "\u00a0");
  const words = name.replace(/_px$/, "").replaceAll(/[_.]/g, " ");
  const face = make("div", { class: "dial", role: "slider", tabindex: 0, "aria-label": words, "aria-valuemin": min, "aria-valuemax": max,
    title: [words, doc].filter(Boolean).join(": ") }, canvas, make("span", {}, words), number_, note);
  const row = { about, words, key: keyOf(name), face, canvas, number: number_, note, features, value: about.value };
  rows.set(name, row);

  // A bound value goes on following its source, and what is set multiplies it.
  let clicked = false; // the number, and not turned since
  const range = () => {
    const entry = state.values[row.key];
    return entry && (entry.bound ? { low: entry.min, high: entry.max, now: entry.value } : { low: entry.min, high: entry.max, now: row.value ?? entry.value });
  };
  let turning = null;
  face.addEventListener("pointerdown", (event) => {
    const at = range();
    clicked = event.target === number_;
    if (event.button || !at) return;
    if (state.teaching) return teachValue(row);
    face.setPointerCapture(event.pointerId);
    turning = { ...at, y: event.clientY };
  });
  face.addEventListener("pointermove", (event) => {
    if (!turning) return;
    const by = ((turning.y - event.clientY) / TURN) * (turning.high - turning.low) * (event.shiftKey ? 0.1 : 1);
    if (!by) return;
    turning.y = event.clientY;
    clicked = false;
    turning.now = Math.min(turning.high, Math.max(turning.low, turning.now + by));
    set(row, turning.now);
  });
  for (const end of ["pointerup", "pointercancel"]) face.addEventListener(end, () => { turning = null; });
  face.addEventListener("click", () => {
    if (clicked && range() && !state.teaching) typeValue(row, range());
    clicked = false;
  });
  const reset = () => steer("reset", { keys: [row.key] }).then(readValues);
  face.addEventListener("dblclick", () => state.teaching || reset());
  face.addEventListener("keydown", (event) => {
    const way = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[event.key];
    const at = range();
    if (at && state.teaching && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      event.stopPropagation();
      return teachValue(row);
    }
    if (at && event.key === "Enter") {
      event.preventDefault();
      event.stopPropagation();
      return typeValue(row, at);
    }
    if (!at || !(way || event.key === "Backspace")) return;
    event.preventDefault();
    event.stopPropagation(); // the arrows walk the map elsewhere
    if (!way) return reset();
    const least = kind === "int" && !about.bound ? 1 : (at.high - at.low) / (event.shiftKey ? 400 : 40);
    set(row, Math.min(at.high, Math.max(at.low, at.now + way * least)));
  });
  requestAnimationFrame(() => drawValue(row, row.value));
  row.holder = make("div", { class: "turn" }, face);
  row.holder.addEventListener("pointerenter", () => { row.near = true; offerMore(row); });
  row.holder.addEventListener("pointerleave", () => { row.near = false; offerMore(row); });
  return row.holder;
}

// A dial that is at its end can go further, where its range is only a habit and not a limit of the module.
function offerMore(row) {
  const { holder, key, about } = row;
  const entry = state.values[key];
  const old = holder?.querySelector(".further");
  const now = entry && (entry.set || about.bound ? entry.value : row.value ?? entry.value);
  const top = entry && now >= entry.max;
  const end = entry?.widens && (top || (now <= entry.min && entry.min < 0));
  if (!end || !(entry.set || row.near || old?.matches(":focus"))) return old?.remove();
  const span = entry.max - entry.min;
  const to = top ? entry.max + span : entry.min - span;
  const words = `Go past ${number(top ? entry.max : entry.min)}`;
  if (old?.textContent === words) return;
  old?.remove();
  holder.append(make("button", { type: "button", class: "further", title: `Let this dial go to ${number(to)}. A double click on the dial takes that back.`,
    onclick: () => widen(row, to) }, words));
}

async function widen({ key }, to) {
  const done = await steer("widen", { key, to });
  await readValues();
  return done;
}

// Write a number in the place of the dial's own. One past the end of the dial widens its range.
function typeValue(row, at) {
  const { holder, face, words, about } = row;
  if (holder.querySelector("input")) return;
  const times = about.bound; // the patch moves it, and the number multiplies that
  const field = make("input", { type: "text", inputmode: "decimal", autocomplete: "off", "aria-label": times ? `${words}, times` : words,
    title: times ? "The sound or the patch moves this. The number multiplies it." : null, value: (times ? "\u00d7 " : "") + number(at.now) });
  field.style.top = `${row.number.offsetTop}px`;
  let over = false;
  const close = async (keep, back) => {
    if (over) return;
    over = true;
    const wanted = Number(field.value.replace(/[\u00d7x\s]/g, "").replace(",", "."));
    const typed = field.value !== field.defaultValue && /\d/.test(field.value);
    field.remove();
    if (back) face.focus({ preventScroll: true });
    if (!keep || !typed) return;
    if (!Number.isFinite(wanted)) return say("That is not a number.");
    const entry = state.values[row.key];
    if (wanted >= entry.min && wanted <= entry.max) return set(row, wanted);
    const to = wanted > entry.max ? 2 * wanted - entry.min : 2 * wanted - entry.max; // which puts it halfway
    if (await steer("widen", { key: row.key, to })) set(row, wanted);
  };
  field.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter" && !event.isComposing) close(true, true);
    if (event.key === "Escape") close(false, true);
  });
  field.addEventListener("blur", () => close(true, false));
  holder.append(field);
  field.select();
  field.focus({ preventScroll: true });
}

// Set a value of the running show. While one is on its way only the newest waits.
let sending = null;
const waiting = new Map();
const dialled = () => sending; // until the show has what the dials were turned to
function set({ key }, value) {
  if (state.values[key]) state.values[key].value = value;
  waiting.set(key, value);
  sending ??= sendValues();
}

async function sendValues() {
  while (waiting.size) {
    const [[next, last]] = waiting;
    waiting.delete(next);
    if (!await steer("set", { key: next, value: last })) waiting.clear();
  }
  sending = null;
  readValues();
}

function drawValue(row, value) {
  const { about, canvas, number: number_, face, features } = row;
  row.value = value;
  const words = valueWords(about, value);
  const line = canvas ? number_ : number_.firstChild;
  if (line.textContent !== words) line.textContent = words;
  if (!canvas) return;
  const size = Math.round(canvas.clientWidth * devicePixelRatio);
  if (!size || (row.drawn === value && canvas.width === size)) return;
  row.drawn = value;
  if (canvas.width !== size) Object.assign(canvas, { width: size, height: size });
  if (value !== null) face.setAttribute("aria-valuenow", value);
  const style = getComputedStyle(canvas);
  const [edge, text, sound] = ["--edge", "--text", "--sound"].map((name) => style.getPropertyValue(name));
  const [low, high] = [Math.min(about.min, value ?? about.min), Math.max(about.max, value ?? about.max)];
  const turn = (part) => Math.PI * (0.75 + 1.5 * part);
  const at = turn(((value ?? low) - low) / (high - low || 1));
  const pen = canvas.getContext("2d");
  const [middle, reach] = [size * 0.53, size * 0.36];
  const arc = (from, to, colour) => {
    pen.strokeStyle = colour;
    pen.beginPath();
    pen.arc(size / 2, middle, reach, from, to);
    pen.stroke();
  };
  pen.clearRect(0, 0, size, size);
  pen.lineWidth = 2 * devicePixelRatio;
  arc(turn(0), turn(1), edge);
  if (value === null) return;
  const colour = features.length ? sound : text;
  arc(turn(0), at, colour);
  pen.beginPath();
  pen.moveTo(size / 2 + Math.cos(at) * reach * 0.45, middle + Math.sin(at) * reach * 0.45);
  pen.lineTo(size / 2 + Math.cos(at) * reach, middle + Math.sin(at) * reach);
  pen.stroke();
}

function valueWords({ kind, unit }, value) {
  if (value === null || value === undefined) return "not used";
  if (kind === "bool") return value ? "on" : "off";
  return `${number(value)}${unit && unit.length < 5 ? ` ${unit}` : ""}`;
}

// -- MIDI controls ---------------------------------------------------------

// What moves the value, or runs the action, that *target* names.
const controlOf = ({ key, action, args }) => state.frame?.inputs?.controls.find((control) => (key
  ? control.key === key
  : control.action === action && (!args?.name || control.args?.name === args.name)));

// While controls are mapped, a click on a dial, a preset or Blackout says what the next one that moves is for.
function startTeaching() {
  state.teaching = {};
  drawTeaching();
}

function stopTeaching() {
  if (state.teaching?.target) ask("cancel", {}).catch(() => {});
  state.teaching = null;
  drawTeaching();
}

const teachValue = ({ about, key }) => teach({ key }, about.name.replaceAll(/[_.]/g, " "));

async function teach(target, words) {
  const teaching = { target, words, waiting: false };
  state.teaching = teaching;
  drawTeaching();
  try {
    await ask("learn", target);
  } catch (error) {
    if (state.teaching === teaching) state.teaching = { said: error.message };
    drawTeaching();
  }
}

async function forget({ target, words }) {
  if (!await steer("unmap", target)) return;
  await ask("cancel", {}).catch(() => {});
  state.teaching = { said: `Nothing moves ${words} now.` };
  drawTeaching();
}

function drawTeaching() {
  const { teaching } = state;
  document.body.classList.toggle("teaching", Boolean(teaching));
  $("teach").hidden = !teaching;
  rows.forEach(({ key, face }) => face?.classList.toggle("wanted", Boolean(key && teaching?.target?.key === key)));
  $("blackout").classList.toggle("wanted", teaching?.target?.action === "blackout");
  if (!teaching) return;
  const { target, words, said, devices } = teaching;
  const now = target && controlOf(target);
  const button = (text, onclick, ...more) => make("button", { type: "button", onclick }, text, ...more);
  $("teach").firstChild.textContent = devices === 0 ? "No MIDI device is connected. Plug one in."
    : target ? `${words}: ${target.key ? "move a knob or fader" : "press a pad or button"}.${now ? ` ${controlName(now)} does it now.` : ""}`
      : [said, "Click a dial, a preset or Blackout, then move the control for it."].filter(Boolean).join(" ");
  $("teach").lastChild.replaceChildren(...(now ? [button(`Remove ${controlName(now)}`, () => forget(teaching))] : []),
    button("Done", stopTeaching, caps(byId.out.show)));
}

// The show says when a control was moved, or that none was.
function followTeaching(midi) {
  const { teaching } = state;
  if (!teaching || !midi) return;
  const devices = midi.devices.length;
  if (teaching.devices !== devices) {
    teaching.devices = devices;
    drawTeaching();
  }
  if (!teaching.target) return;
  if (midi.learning) {
    teaching.waiting = true;
    return;
  }
  if (!teaching.waiting) return;
  const { result, mapping } = midi.outcome ?? {};
  state.teaching = { devices, said: result === "learned" ? `${controlName(mapping)} is mapped to ${teaching.words}.` : `No control moved for ${teaching.words}.` };
  drawTeaching();
}

// -- presets and blackout --------------------------------------------------

const MORPHS = [0, 2, 4, 8, 16]; // seconds
let morph = 0;

async function showPresets(shown = !$("presets").open) {
  $("show-presets").setAttribute("aria-expanded", shown);
  if (!shown) return $("presets").close();
  const names = await ask("presets").catch((error) => say(error.message));
  if (!names) return $("show-presets").setAttribute("aria-expanded", $("presets").open);
  drawPresets(names);
  if (!$("presets").open) $("presets").show(); // beside the map, to watch the change
}

function drawPresets(names) {
  const list = names.map((name) => make("li", {}, make("button",
    { type: "button", "aria-current": String(name === state.preset), onclick: () => loadPreset(name) }, name)));
  const seconds = make("select", {}, ...MORPHS.map((s) => make("option", { value: s, selected: s === morph }, s ? `over ${s} seconds` : "at once")));
  seconds.addEventListener("change", () => { morph = Number(seconds.value); });
  const name = make("input", { type: "text", maxlength: 100, placeholder: "Name of a new one", "aria-label": "Name", autocomplete: "off", spellcheck: "false" });
  const save = make("button", { type: "button", disabled: true, onclick: () => savePreset(name.value.trim()) }, "Save");
  name.addEventListener("input", () => {
    save.disabled = !name.value.trim();
    save.textContent = names.includes(name.value.trim()) ? "Replace" : "Save";
  });
  name.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.isComposing) save.click();
    if (event.key === "Escape") showPresets(false);
  });
  $("presets").replaceChildren(
    names.length ? make("ul", {}, ...list) : make("p", { class: "quiet" }, "A preset keeps every value as it is now, to come back to."),
    ...(names.length ? [make("label", {}, "Values move there", seconds)] : []),
    make("div", { class: "save actions" }, name, save),
  );
}

async function loadPreset(name) {
  if (state.teaching) return teach({ action: "preset.load", args: { name, morph_s: morph } }, name);
  try {
    const { unknown } = await ask("load", { name, morph_s: morph });
    if (unknown.length) say(`${unknown.length} ${unknown.length === 1 ? "value has" : "values have"} no place in this patch`);
  } catch (error) {
    return say(error.message);
  }
  state.preset = name;
  $("presets").querySelectorAll("li button").forEach((button) => button.setAttribute("aria-current", button.textContent === name));
  readValues();
  if (morph) setTimeout(readValues, morph * 1000 + 200);
}

async function savePreset(name) {
  if (!await steer("save", { name })) return;
  state.preset = name;
  showPresets(true);
}

const blackout = () => (state.teaching ? teach({ action: "blackout" }, "Blackout") : steer("blackout", {}));

function drawBlackout(on) {
  $("blackout").setAttribute("aria-pressed", Boolean(on));
  $("blackout").title = on ? "The output is black. Bring it back" : "Turn the output black";
  const last = state.path?.steps.at(-1).name; // full screen, the finished picture is the output
  $("alone").classList.toggle("black", Boolean(on) && (state.node === null || state.chosen === last));
}

// -- live ------------------------------------------------------------------

const sheets = new Map(); // the last pictures, by the name of their sheet
const TRACE_S = 4;

// What the server copies large. Of nothing, it is the finished picture.
const chosenNames = () => {
  const { steps, nodes } = state.path;
  if (state.node === null) return [];
  const step = shownStep();
  return (step === null ? nodes[state.node].steps : [step]).map((each) => steps[each].name);
};

// Full screen, the show draws at its full size, or larger if that was chosen, and sends no other picture.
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
  if (!alone) $("step").querySelector(".actions button, .heading button")?.focus();
  tellChosen();
});
$("alone").addEventListener("click", () => document.exitFullscreen());

// -- keys ------------------------------------------------------------------

// Every key is defined here once: what it does, the caps on its button and the list under ?. There are few. What
// plays or changes the patch is a plain key, and what belongs to the app has Command. "also" works, and goes unsaid.
const isModule = () => state.path && !state.input && shownStep() !== null && !(state.step === null && state.path.nodes[state.node].title === FINISH);
const ACTIONS = [
  { id: "walk", group: "Look", label: "Follow the path", keys: ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"],
    show: ["\u2190", "\u2192", "\u2191", "\u2193"], repeat: true, can: () => state.path, run: walk },
  { id: "out", group: "Look", label: "One step out", keys: ["Escape"], show: ["Esc"],
    can: () => state.path && !document.fullscreenElement, run: out },
  { id: "whole", group: "Look", label: "The whole patch", keys: ["0"], show: ["0"], can: () => state.path, run: () => (choose(null), look()) },
  { id: "fill", group: "Look", word: "Full screen", label: "Full screen, and back", keys: ["f"], show: ["F"], can: () => state.path,
    run: () => (document.fullscreenElement ? document.exitFullscreen() : fill()) },
  { id: "swap", group: "Change", word: "Swap", label: "Swap the module", keys: ["s"], show: ["S"], can: isModule,
    run: () => (state.swapping ? out() : startSwapping()) },
  { id: "drop", group: "Change", word: "Drop", label: "Drop the module", keys: ["Backspace", "Delete"], show: ["\u232b"], can: isModule,
    run: () => change("drop", { module: state.path.steps[shownStep()].name }) },
  { id: "copy", group: "Go", word: "Copy path", label: "Copy the path of the module, for an agent", keys: ["c"], show: ["C"], can: isModule, run: copyPath },
  { id: "undo", group: "Change", label: "Undo a swap, drop or reload", keys: ["z"], command: true, also: ["u"], show: ["\u2318", "Z"], can: () => state.edits.undo, run: () => change("undo").then(readValues) },
  { id: "redo", group: "Change", label: "Redo", keys: ["z"], command: true, shift: true, show: ["\u21e7", "\u2318", "Z"],
    can: () => state.edits.redo, run: () => change("redo").then(readValues) },
  { id: "save-state", group: "Change", label: "Save the state", keys: ["y"], show: ["Y"], can: () => state.path, run: saveState },
  { id: "reload-state", group: "Change", label: "Reload the saved state", keys: ["n"], show: ["N"], can: () => state.edits.state, run: reloadState },
  { id: "presets", group: "Play", label: "Presets", keys: ["p"], show: ["P"], can: () => state.path, run: () => showPresets() },
  { id: "teach", group: "Play", label: "Map MIDI controls", keys: ["m"], show: ["M"], can: () => state.path,
    run: () => (state.teaching ? stopTeaching() : startTeaching()) },
  { id: "blackout", group: "Play", label: "Blackout, and back", keys: ["b"], show: ["B"], can: () => state.path, run: blackout },
  { id: "toggle", group: "Hear", label: "Stop or play", keys: [" "], show: ["Space"], can: () => state.path, run: stopOrPlay },
  { id: "again", group: "Hear", label: "Play again from the start", keys: ["r"], show: ["R"], can: () => state.path,
    run: () => ($("moment").disabled ? say("Live sound has no start to go back to") : seek(0)) },
  { id: "scene", group: "Hear", label: "Go to a scene", keys: [..."123456789"], show: ["1\u20139"],
    can: () => $("scene").options.length, run: (key) => goScene(Number(key) - 1) },
  { id: "inputs", group: "Hear", label: "Show what comes in", keys: ["i"], show: ["I"], can: () => state.path, run: () => showInputs() },
  { id: "patch", group: "Go", label: "Choose a patch", keys: ["p"], command: true, also: ["o"], show: ["\u2318", "P"], can: () => app,
    run: () => app.postMessage({ open: true }) },
  { id: "sound", group: "Hear", label: "Choose the sound", keys: ["t"], show: ["T"], can: () => app, run: () => openMenu("sound", $("sound")) },
  { id: "home", group: "Go", label: "Home", keys: ["h"], command: true, shift: true, show: ["\u21e7", "\u2318", "H"], can: () => app,
    run: () => app.postMessage({ home: true }) },
  { id: "back", group: "Go", label: "Back", keys: ["["], command: true, typing: true, show: ["\u2318", "["], can: () => true, run: goBack },
  { id: "settings", group: "Go", label: "Settings", keys: [","], command: true, typing: true, show: ["\u2318", ","], can: () => true,
    run: () => toggleSettings() },
  { id: "help", group: "Go", label: "This list", keys: ["?"], show: ["?"], can: () => true, run: () => toggleHelp() },
];
const byId = Object.fromEntries(ACTIONS.map((action) => [action.id, action]));
const ELSEWHERE = [ // the mouse, and the keys of the browser and the app
  { group: "Look", label: "Move the map", show: ["Drag"], can: () => true },
  { group: "Look", label: "Closer or further", show: ["Scroll"], can: () => true },
  { group: "Look", label: "Reset a dial", show: ["Double click"], can: () => true },
  { group: "Look", label: "Type a value, also past the end of the dial", show: ["Click its number"], can: () => true },
  { group: "Go", label: "Patch above or below in the list", show: ["\u2318", "\u2191", "\u2193"], can: () => app },
];

// In the list under ? also while there is nothing to do them to.
const LISTED = new Set(["swap", "drop", "copy", "undo", "redo", "reload-state"]);

const caps = (keys) => make("span", { class: "caps", "aria-hidden": "true" }, ...keys.map((key) => make("kbd", {}, key)));

// The action that a key press is for.
function actionFor({ key: pressed, metaKey, ctrlKey, altKey, shiftKey, isComposing }) {
  if (altKey || isComposing) return undefined;
  const key = pressed.length === 1 ? pressed.toLowerCase() : pressed;
  if (metaKey || ctrlKey) return ACTIONS.find((action) => action.command && action.keys.includes(key) && Boolean(action.shift) === shiftKey);
  return ACTIONS.find((action) => (action.command ? action.also : action.keys)?.includes(key));
}

document.addEventListener("keydown", (event) => {
  const { target } = event;
  const action = actionFor(event);
  if (!action) return;
  const open = document.querySelector("dialog:modal");
  if (open) { // it has its own keys, such as Escape. Back closes it, and so does the key that opened it
    if (action.id !== "back" && !["help", "settings"].includes(action.id)) return;
    if (!action.typing && target.closest("input, select")) return;
    event.preventDefault();
    if (event.repeat) return;
    open.close();
    if (action.id !== "back" && open.id !== action.id) action.run();
    return;
  }
  if (target.closest("input, select, textarea") && !action.typing) return;
  // They press the button that Tab reached. On the map, Space does what it does everywhere.
  if (event.key === " " && target.closest("button, a") && !target.closest("#field")) return;
  if (!action.can()) return;
  event.preventDefault();
  if (event.repeat && !action.repeat) return;
  action.run(event.key.length === 1 ? event.key.toLowerCase() : event.key);
});

// Keys work after any click: a button or menu that the mouse used does not keep them.
document.addEventListener("click", (event) => {
  if (event.detail && event.target.closest("button, input")) release(event.target.closest("button, input"));
});
document.addEventListener("change", (event) => release(event.target));
const release = (control) => setTimeout(() => {
  if (document.activeElement === control && !control.closest("#field, dialog")) control.blur();
});

// A window over the page. One at a time. What the mouse clicked does not get the keyboard back when it closes.
function openModal(dialog) {
  const before = document.activeElement;
  if (before && !before.matches(":focus-visible")) before.blur();
  dialog.showModal();
}
for (const id of ["edits", "help", "settings"]) $(id).addEventListener("click", (event) => event.target === $(id) && $(id).close());

function toggleHelp() {
  const help = $("help");
  if (help.open) return help.close();
  const groups = Map.groupBy([...ACTIONS, ...ELSEWHERE].filter((action) => LISTED.has(action.id) || action.can()), ({ group }) => group);
  help.replaceChildren(make("h2", {}, "Keyboard shortcuts"), make("div", {}, ...["Look", "Change", "Play", "Hear", "Go"].filter((group) => groups.has(group)).map((group) => section(group,
    make("dl", {}, ...groups.get(group).map(({ label, show }) => make("div", {}, make("dt", {}, caps(show)), make("dd", {}, label)))),
  ))));
  openModal(help);
}

// Each button says its key, and does what the key does.
for (const [button, id] of Object.entries({ back: "back", undo: "undo", "save-state": "save-state", "reload-state": "reload-state",
  "show-presets": "presets", blackout: "blackout", "show-settings": "settings", "show-inputs": "inputs", toggle: "toggle", fit: "whole" })) {
  $(button).append(caps(byId[id].show));
  $(button).addEventListener("click", () => byId[id].run());
}
$("keys").addEventListener("click", toggleHelp);
if (app) {
  for (const id of ["patch", "sound"]) $(id).addEventListener("click", byId[id].run);
  $("patch").classList.add("menu");
  $("patch").setAttribute("aria-haspopup", "dialog");
  $("home").addEventListener("click", byId.home.run);
  $("sound").hidden = $("home").hidden = false;
} else $("patch").addEventListener("click", byId.whole.run);

// -- settings --------------------------------------------------------------

const SCALES = [2, 4 / 3, 1, 1 / 2, 1 / 3, 1 / 4]; // of 1920 x 1080: 4K and 1440p first
function drawSizes() {
  const select = $("setting-size");
  const { drawing } = state.frame?.status ?? {};
  if (!select || !drawing) return;
  const { size, scale, most } = drawing;
  const scales = SCALES.filter((part) => part <= most);
  const full = size.map((side) => side / scale);
  const words = scales.map((part) => full.map((side) => Math.round(side * part))).map(([width, height]) => (
    `${width} \u00d7 ${height}${{ 3840: ", 4K", 2560: ", 1440p", 1920: ", full HD" }[width] ?? ""}`));
  if ([...select.options].map((option) => option.textContent).join() !== words.join()) {
    select.replaceChildren(...words.map((word, index) => make("option", { value: scales[index] }, word)));
  }
  const nearest = scales.reduce((a, b) => (Math.abs(b - scale) < Math.abs(a - scale) ? b : a));
  if (document.activeElement !== select) select.value = nearest;
}

const SETTINGS_S = 2; // between two looks at what is connected, while they are open
let asked = ""; // what the settings were drawn from
let opened = 0;

async function toggleSettings() {
  const settings = $("settings");
  if (settings.open) return settings.close();
  asked = "";
  settings.replaceChildren(make("h2", {}, "Settings"), make("p", { class: "quiet" }, "Loading"));
  openModal(settings);
  const turn = ++opened;
  while (settings.open && turn === opened) {
    await readSettings();
    await pause(SETTINGS_S * 1000);
  }
}

async function readSettings() {
  const about = await ask("settings").catch((error) => say(error.message));
  if (about && $("settings").open) drawSettings(about);
}

// Settings take effect at once, and there is nothing to save.
function drawSettings({ midi, version }) {
  const machines = (state.frame?.status.plugged_in?.machines ?? []).map((machine) => (
    { ...machine, used: machine.name === state.frame.status.plugged_in.used }));
  const now = JSON.stringify([midi, version, machines]);
  if (now === asked) return;
  asked = now;
  const settings = $("settings");
  const focused = settings.contains(document.activeElement) && document.activeElement.id;
  const { scrollTop } = settings;
  const button = (text, onclick, more = {}, ...inside) => make("button", { type: "button", onclick, ...more }, text, ...inside);
  settings.replaceChildren(
    make("h2", {}, "Settings"),
    make("p", { id: "settings-problem", role: "alert", hidden: true }),
    section("Picture", setting("Resolution", "More is sharper and slower. Full screen is never below the patch\u2019s own size.",
      sizeChoice())),
    section("Sound", ...soundSettings(machines, button)),
    section("MIDI", ...midiSettings(midi, button)),
    section("Oblique",
      setting("Version", version, ...(app ? [button("Show Logs", () => app.postMessage({ logs: true }), { id: "setting-logs" }),
        button("Update", () => app.postMessage({ update: true }), { id: "setting-update", title: "Get the newest version. Oblique opens again when it is done" })] : [])),
      setting("Keyboard shortcuts", "Every key, and what it does.", button("Show", () => {
        settings.close();
        toggleHelp();
      }, { id: "setting-keys" }, caps(byId.help.show)))),
  );
  $("setting-size").closest(".setting").firstChild.append(make("p", { class: "quiet", id: "settings-speed" }));
  drawSizes();
  drawSound();
  settings.scrollTop = scrollTop;
  if (focused) $(focused)?.focus({ preventScroll: true });
}

const section = (title, ...inside) => make("section", {}, make("h3", {}, title), ...inside);

// What it is and does on the left, and what sets it on the right.
const setting = (title, about, ...controls) => make("div", { class: "setting" },
  make("div", {}, make("h4", {}, title), make("p", { class: "quiet" }, about)), make("div", { class: "controls" }, ...controls));

function sizeChoice() {
  const select = make("select", { id: "setting-size", "aria-label": "Resolution" });
  select.addEventListener("change", () => steer("scale", { scale: Number(select.value) }));
  return select;
}

function soundSettings(machines, button) {
  const chosen = app ? [setting("Play to", "Another sound starts the patch again. The choice is kept for every patch.",
    button("", () => openMenu("sound", $("setting-sound")), { id: "setting-sound", class: "menu", "aria-haspopup": "menu" }))] : [];
  const gear = machines.map(({ name, label, used }) => setting(label,
    used ? "The patch hears this machine until the show ends." : "Plugged in, and not used.",
    button(used ? "Back to the patch\u2019s own sound" : "Use its sound", () => take(used ? null : name).then(readSettings), { id: `setting-${name}` })));
  return [...chosen, ...(gear.length ? gear : [setting("Elektron machine", "None is plugged in. Plug one in to play the patch from its sound.")])];
}

function midiSettings({ wanted, available, mappings }, button) {
  const kind = wanted.toLowerCase();
  const choices = [["all", "All inputs"], ["none", "None"], ...available.map((name) => [name, name])];
  if (!choices.some(([value]) => value.toLowerCase() === kind)) choices.push([wanted, `${wanted}${available.some((name) => name.toLowerCase().includes(kind)) ? "" : ", not connected"}`]);
  const select = make("select", { id: "setting-midi", "aria-label": "Listen to" },
    ...choices.map(([value, words_]) => make("option", { value, selected: value.toLowerCase() === kind }, words_)));
  select.addEventListener("change", () => steer("listen", { wanted: select.value }).then(readSettings));
  const connected = available.length ? `Connected: ${available.join(", ")}.` : "No MIDI device is connected.";
  const rows_ = mappings.map((mapping) => {
    const { key, action, args, device } = mapping;
    const target = key ? { key } : { action, args };
    const does = key ?? [action, args?.name].filter(Boolean).join(" ");
    return make("li", {}, make("span", {}, controlName(mapping)), make("span", {}, does), make("span", { class: "quiet" }, device ?? "any device"),
      button("\u00d7", () => steer("unmap", target).then(readSettings), { "aria-label": `Remove ${controlName(mapping)} from ${does}`, title: "Remove" }));
  });
  return [
    setting("Listen to", connected, select),
    setting("Mapped controls", mappings.length ? "Of this patch." : "None yet in this patch. Map a knob to a dial, or a pad to a preset or Blackout.",
      button("Map a control", () => {
        $("settings").close();
        startTeaching();
      }, { id: "setting-map" }, caps(byId.teach.show))),
    ...(rows_.length ? [make("ul", { class: "mapped" }, ...rows_)] : []),
  ];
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
    else if (state.frame) state.frame.status = frame.status; // a show that has stopped draws none
    if (frame.sounds !== state.sounds) {
      state.sounds = frame.sounds;
      refresh();
    }
    number_ = frame.number;
    drawState(frame);
  }
}

function drawFrame(frame) {
  state.frame = frame;
  const { steps, nodes } = state.path;
  const wanted = state.node === null ? [steps.at(-1).name] : chosenNames();
  const current = wanted.join("\n") === frame.chosen.join("\n");
  const pile = nodeOf(steps.findIndex(({ name }) => name === frame.chosen.at(-1)));
  for (const sheet of frame.sheets) {
    if ((sheet.name === "chosen" && !current) || (sheet.name === "members" && pile !== state.node)) {
      sheet.image.close();
      continue; // of what was chosen before
    }
    sheets.get(sheet.name)?.image.close();
    sheets.set(sheet.name, sheet);
    if (sheet.name === "chosen") $("field").querySelectorAll("canvas.large").forEach((canvas) => canvas.classList.remove("large"));
    document.querySelectorAll(`canvas[data-sheet="${sheet.name}"]:not(.large)`)
      .forEach((canvas) => paint(canvas, sheet.name, Number(canvas.dataset.cell)));
    if (sheet.name === "chosen") { // the map has it too, as sharp
      const place = state.step === null ? nodeAt(state.node ?? nodes.length - 1) : memberAt(state.step);
      const canvas = place?.querySelector("canvas");
      canvas?.classList.add("large");
      if (canvas) paint(canvas, "chosen", 0);
    }
  }
  drawInputs(frame);
  document.querySelectorAll("[data-hears]").forEach((dot) => { dot.style.opacity = loudness(dot.dataset.hears.split(" ")); });
  if (current) rows.forEach((row, name) => name in frame.values && drawValue(row, frame.values[name]));
  if (!moving) {
    if (!$("moment").disabled) $("moment").value = frame.t;
    $("time").textContent = clock(frame.t);
    drawHead();
  }
}

// How strongly the loudest of these features sounds now, from 0.3 to 1. A count or a clock has no strength.
function loudness(features) {
  const parts = features.map((name) => inputs.get(`feature ${name}`)?.past)
    .filter((past, index) => past?.length && !/count|times|age|phase|tempo|section/.test(features[index]))
    .map((past) => past.at(-1)[1] / Math.max(0.001, ...past.map(([, value]) => value)));
  return parts.length ? 0.3 + 0.7 * Math.max(0, ...parts) : 0.6;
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
  for (const machine of machinesOf(state.frame)) found.set(`machine ${machine.name}`, { kind: "machine", title: machine.label, machine });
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

// The Elektron machines that are plugged in or heard. One that is heard has its channels.
function machinesOf({ inputs: now, status }) {
  const { machines, used } = status.plugged_in ?? { machines: [], used: null };
  const found = new Map(machines.map((machine) => [machine.name, { ...machine, plugged: true }]));
  for (const { machine: name, label, state: how, channels } of now.machines) {
    if (name && how !== "stand-in") found.set(name, { name, label, ...found.get(name), how, channels });
  }
  return [...found.values()].map((machine) => ({ ...machine, used: machine.name === used }));
}

// The values that an input drives, as [step, field]. A step that listens itself has no field.
function drives({ kind, name, control, machine }) {
  const { steps } = state.path;
  if (machine) return machine.how ? drives({ kind: "sound" }) : [];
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
    $("show-inputs").hidden = !inputs.size;
    showInputs(!$("inputs").hidden || Boolean(state.wanted));
    readValues(); // a dial says which control moves it
    marked = false;
    if (state.input && !inputs.has(state.input)) {
      state.input = null;
      drawStep();
    }
    if (inputs.has(state.wanted)) showInput(state.wanted);
  }
  drawOffer([...found.values()].flatMap(({ machine }) => machine ?? []), now);
  found.forEach((about, key) => {
    const input = Object.assign(inputs.get(key), about);
    const value = numberOf(about, now);
    if (value !== null && value !== undefined) {
      if (input.past.length && t < input.past.at(-1)[0]) input.past.length = 0;
      input.past.push([t, value]);
      while (input.past[0][0] < t - TRACE_S) input.past.shift();
    }
    if ($("inputs").hidden) return;
    drawInputPicture(input, input.button.querySelector("canvas"), now, t);
    const words = inputWords(input, now, status);
    const line = input.button.lastChild;
    if (line.textContent !== words) line.textContent = words;
  });
  const chosen = inputs.get(state.input);
  if (chosen?.kind === "machine") drawMachine(chosen.machine);
  const long = $("step").querySelector(".long");
  if (chosen && long) {
    drawInputPicture(chosen, long, now, t);
    $("input-words").textContent = aboutInput(chosen, now, status);
  }
  if (!marked) markInputs();
}

function numberOf({ kind, name, control }, { sound, features, gear }) {
  if (kind === "machine") return null;
  if (kind === "sound") return sound.level;
  if (kind === "control") return control.value;
  if (kind === "clock") return gear ? gear.beat % 1 : features[name];
  return features[name];
}

function drawInputPicture({ kind, past, machine }, canvas, { sound }, t) {
  const top = { control: 127, sound: 0.3 }[kind] ?? 0.001;
  const bars = kind === "sound" ? sound.bands : machine ? (machine.channels ?? []).map(({ level }) => strength(level)) : null;
  if (!bars) return trace(canvas, past, t, 0, top, kind === "feature");
  const pen = canvas.getContext("2d");
  pen.clearRect(0, 0, canvas.width, canvas.height);
  pen.fillStyle = getComputedStyle(canvas).getPropertyValue("--sound");
  const step = canvas.width / bars.length;
  bars.forEach((band, index) => {
    const height = Math.max(1, band * canvas.height);
    pen.fillRect(index * step, canvas.height - height, step - 1.5, height);
  });
}

// Loudness from 0 to 1, as the eye wants it: from -60 dB
const strength = (level) => Math.min(1, Math.max(0, 1 + Math.log10(Math.max(level, 1e-6)) / 3));

function inputWords(input, now, status) {
  if (input.kind === "machine") {
    const { how, plugged, inputs: sent } = input.machine;
    return { ok: "in use", partial: sent > 2 ? "some channels" : "mix only", waiting: plugged ? "connecting" : "unplugged" }[how] ?? "plugged in";
  }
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

function showInputs(shown = $("inputs").hidden) {
  $("inputs").hidden = !shown || !inputs.size;
  $("show-inputs").setAttribute("aria-expanded", !$("inputs").hidden);
  if (!shown && state.input) choose(null);
}

function chooseInput(key) {
  if (state.input === key) return choose(state.node, state.step);
  showInput(key);
  remember(`input=${encodeURIComponent(key)}`);
}

function showInput(key) {
  state.input = key;
  state.wanted = null;
  showInputs(true);
  mark();
  drawInput();
  look();
}

function drawInput() {
  const input = inputs.get(state.input);
  rows.clear();
  if (input.kind === "machine") return drawMachine(input.machine, true);
  const by = new Map(); // fields, by step
  for (const [step, field] of drives(input)) by.set(step, [...(by.get(step) ?? []), field]);
  const { steps } = state.path;
  const list = [...by].map(([step, fields]) => make("li", {}, link(steps[step].name, () => chooseStep(step)), " ",
    make("span", { class: "quiet" }, fields.filter(Boolean).join(", ") || "listens itself")));
  const none = {
    control: input.control?.action ? `It runs ${input.control.action}.`
      : input.control?.key ? `${input.control.key} is not in the picture now.`
        : "Nothing is mapped to it. To map it, press M, click a dial, and move it.",
    clock: "No module reads it directly.",
  }[input.kind] ?? "The patch works with it in its own code, so the page cannot tell which values it moves.";
  drawPanel(
    make("canvas", { class: "long face", width: 1280, height: 384, "aria-hidden": true }),
    make("div", { class: "heading" }, make("h2", {}, input.title)),
    make("p", { class: "quiet", id: "input-words" }),
    make("h3", {}, "Drives"),
    list.length ? make("ul", {}, ...list) : make("p", { class: "quiet" }, none),
  );
}

// -- an Elektron machine ----------------------------------------------------

const declined = new Set(); // machines that were offered, until they are unplugged
let taking = false;

// Say that a machine was plugged in, if the patch hears none.
function drawOffer(machines, { sound }) {
  for (const name of declined) if (!machines.some((machine) => machine.name === name && machine.plugged)) declined.delete(name);
  const heard = machines.some(({ how }) => how === "ok" || how === "partial");
  const offered = heard || !sound ? undefined : machines.find(({ name, plugged, how }) => plugged && !how && !declined.has(name));
  const bar = $("offer");
  bar.hidden = !offered;
  if (!offered) {
    delete bar.dataset.name;
    return;
  }
  if (bar.dataset.name === offered.name) return;
  bar.dataset.name = offered.name;
  bar.firstChild.textContent = `${offered.label} is plugged in.`;
  bar.lastChild.replaceChildren(
    make("button", { type: "button", onclick: () => take(offered.name) }, "Use its sound"),
    make("button", { type: "button", onclick: () => {
      declined.add(offered.name);
      bar.hidden = true;
    } }, "Not now"),
  );
}

// Hear a machine in place of the patch's own sound, or with null that again.
async function take(name) {
  if (taking) return;
  taking = true;
  document.querySelectorAll("#offer button, .take button").forEach((button) => { button.disabled = true; });
  const done = await steer("machine", { name });
  taking = false;
  document.querySelectorAll("#offer button, .take button").forEach((button) => { button.disabled = false; });
  if (done && name === null) declined.add(state.input?.replace("machine ", "")); // it was just put away
  const key = `machine ${name}`;
  if (done && name && state.input !== key && inputs.has(key)) chooseInput(key);
}

function aboutMachine({ how, plugged, label, inputs: sent, of }) {
  if (!how) return `Plugged in, and not used. It sends ${sent} of its ${of} channels.`;
  if (how === "waiting") return plugged ? "Connecting." : `Unplugged. ${label} is heard again once it is back.`;
  if (how === "partial") {
    return "Only part of its channels arrive, so the others are silent. Set USB CONFIG to OVERBRIDGE on the machine, "
      + "and turn all channels on in Overbridge's control panel.";
  }
  return "The patch hears its main mix, and its tracks where the patch names them. You hear it from the machine itself.";
}

let drawn = ""; // what the panel of a machine was made from
function drawMachine(machine, afresh = false) {
  const { name, label, how, used, tested, channels } = machine;
  const now = JSON.stringify([name, how, used, tested, machine.plugged, channels?.map((channel) => [channel.name, channel.names])]);
  if (afresh || now !== drawn) {
    drawn = now;
    marked = false; // it may drive something only now
    const button = used ? ["Back to the patch's own sound", null] : how ? null : ["Use its sound", name];
    drawPanel(
      make("div", { class: "heading" }, make("h2", {}, label)),
      make("p", { class: "quiet", id: "input-words" }, aboutMachine(machine)),
      ...(button ? [make("div", { class: "actions take" }, make("button", { type: "button", onclick: () => take(button[1]) }, button[0]))] : []),
      ...(channels ? [
        make("h3", {}, "Channels"),
        ...(tested === false ? [make("p", { class: "quiet" }, "The names come from Elektron's manual and have not been tried on this machine. "
          + "Play one track at a time and see that its own bar moves.")] : []),
        make("ul", { class: "channels" }, ...channels.map((channel) => make("li", { class: "channel", title: channel.label },
          make("span", {}, [channel.name, ...channel.names].join(", ")), make("div", { class: "meter" }, make("i"))))),
      ] : []),
    );
  }
  const meters = $("step").querySelectorAll(".meter i");
  channels?.forEach(({ level }, index) => { meters[index].style.transform = `scaleX(${strength(level)})`; });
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
    const mine = button.dataset.step ? [Number(button.dataset.step)] : nodes[button.dataset.node].steps;
    const moved = mine.some((step) => driven.has(step));
    button.classList.toggle("driven", moved);
    if (input) button.classList.toggle("far", !moved);
    button.classList.toggle("by-sound", ["sound", "feature", "machine"].includes(input?.kind));
  });
  const own = new Set(state.node === null ? [] : state.step === null ? nodes[state.node].steps : [state.step]);
  inputs.forEach((other, key) => {
    const to = drives(other);
    other.button.setAttribute("aria-pressed", key === state.input);
    other.button.classList.toggle("feeds", !input && !["sound", "machine"].includes(other.kind) && to.some(([step]) => own.has(step)));
    other.button.classList.toggle("unused", other.kind === "control" && !other.control.key && !other.control.action);
  });
}

let told = 0;
function drawState({ status, trails, fps }) {
  drawEdits(status.edits);
  drawBlackout(status.blackout);
  followTeaching(status.midi);
  if (!pausing && Boolean(status.paused) !== paused) drawPaused(Boolean(status.paused));
  const failure = status.error;
  $("problem").hidden = !failure;
  if (failure) {
    const where = failure.file ? ` ${failure.file}${failure.line ? `, line ${failure.line}` : ""}.` : "";
    const words = `The show keeps its last good picture. ${failure.message}${where}`;
    if ($("problem").textContent !== words) $("problem").textContent = words; // read out once
  }
  if (performance.now() - told < 500) return;
  told = performance.now();
  if (paused) {
    drawSound();
    if ($("settings").open && !alone) drawSizes();
  } else if (fps === undefined) {
    if (!state.path) $("state").textContent = "Waiting for the show";
    return;
  }
  const words = paused ? ["Stopped"] : [`${fps.toFixed(0)} fps`];
  $("state").title = !paused && fps < 55 && trails.length ? "Trails look shorter than at 60 frames a second" : "";
  if (status.audio === "lost") words.push("sound lost");
  if (status.frozen) words.push("output frozen");
  $("state").textContent = words.join(", ");
  drawSound();
  if ($("settings").open) {
    if (!alone) drawSizes();
    const speed = $("settings-speed");
    if (speed) speed.textContent = paused ? "" : `Now ${fps.toFixed(0)} frames a second`;
  }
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
  const problem = $("settings").open && $("settings-problem"); // they cover the line at the bottom
  if (problem) Object.assign(problem, { textContent: words, hidden: false });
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

new ResizeObserver(async () => {
  widenPanel(panelWidth);
  const { path } = state;
  if (!path) return;
  if (wide() !== map.across) {
    await show(path);
    look();
  }
  look(true);
}).observe($("map"));

async function start() {
  const { patch, panel } = await ask("about");
  widenPanel(panel ?? PANEL.own);
  document.title = `${patch}, light path`;
  const name = patch.split(/[./\\]/).filter((part) => !["", "py", "patch"].includes(part)).at(-1) ?? patch;
  $("patch").textContent = name.replace(/^demo_(?=.)/, "").replaceAll("_", " ").replace(/(^| )[a-z]/g, (letter) => letter.toUpperCase()); // as in the list of the app
  if (app) $("patch").append(caps(byId.patch.show));
  $("patch").title = `${patch}: ${app ? "choose another" : "show the whole patch"}`;
  app?.postMessage({ ready: true }); // to be told what it knows
  if (read() === "step") state.step = 0; // show() finds which
  return follow();
}
start().catch(() => { $("state").textContent = "Oblique has stopped. Run oblique path again."; });
