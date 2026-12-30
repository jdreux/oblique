// The light path page. It draws what the server read from the patch and changes nothing in it.
// Names and messages come from the patch, so they are only ever set as text.

const $ = (id) => document.getElementById(id);
const state = {
  moment: null, // the one shown: steps and nodes
  asked: 0, // id of the one asked for last
  node: null, // the chosen node, and in a pile the chosen step
  step: null,
  chosen: null, // its name, to choose it again in the next moment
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
const still = (kind, index) => `moment/${state.moment.id}/${kind}/${index}`;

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
  state.moment = moment;
  const found = moment.nodes.findIndex((node) => node.steps.some((step) => moment.steps[step].name === state.chosen));
  state.node = found >= 0 ? found : moment.nodes.length - 1;
  const steps = moment.nodes[state.node].steps;
  if (state.step !== null) state.step = steps.find((step) => moment.steps[step].name === state.chosen) ?? null;
  await drawPath();
  drawStep();
  stale(false);
  const count = moment.steps.length;
  $("state").textContent = `${clock(moment.t)}, ${count} ${count === 1 ? "module" : "modules"}`;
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
    const button = nodeButton(node.title, node.kind, still("node", index), node.words, () => choose(index));
    button.dataset.node = index;
    button.classList.toggle("pile", node.steps.length > 1 && node.title !== "finish");
    Object.assign(button.style, { left: `${box.x}px`, top: `${box.y}px`, width: `${box.width}px` });
    button.querySelector("img").style.height = `${box.height}px`;
    field.append(button);
  });
  mark();
  if (focused) nodeAt(state.node).focus();
}

function nodeButton(title, kind, source, words, onclick) {
  const name = make("span", { class: "name" }, title);
  if (kind) name.append(" ", make("i", {}, kind));
  return make("button", { type: "button", class: "node", onclick },
    make("img", { src: source, alt: "" }), name,
    ...words.map(({ text, heard }) => make("span", { class: heard ? "heard" : "quiet", title: text }, text)));
}

const nodeAt = (index) => $("field").querySelector(`[data-node="${index}"]`);

function mark() {
  $("field").querySelectorAll(".node").forEach((button) => {
    const chosen = Number(button.dataset.node) === state.node;
    button.setAttribute("aria-pressed", chosen);
    button.tabIndex = chosen ? 0 : -1; // Tab reaches the path once, the arrows move in it
  });
  $("lines").querySelectorAll("path").forEach((line) => {
    line.classList.toggle("near", line.dataset.ends.split(" ").includes(String(state.node)));
  });
}

function choose(index, step = null) {
  state.node = index;
  state.step = step;
  const { nodes, steps } = state.moment;
  state.chosen = steps[step ?? nodes[index].steps.at(-1)].name;
  mark();
  drawStep();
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
  const only = pile ? state.step : node.steps[0];
  $("step").replaceChildren(...(only === null ? aboutPile(node, index) : aboutStep(only, pile ? node : null, index)));
  $("step").scrollTop = 0;
}

function aboutPile(node, index) {
  const { steps } = state.moment;
  const kinds = node.title === "finish" ? "Bloom and grade, which make the picture" : `${node.steps.length} modules drawn as one step`;
  return [
    make("img", { src: still("node", index), alt: `Picture of ${node.title}` }),
    make("h2", {}, node.title),
    make("p", { class: "quiet" }, kinds),
    make("h3", {}, "In this step"),
    make("div", { class: "members" }, ...node.steps.map((step) => {
      const words = steps[step].sound.map(({ field, features }) => ({ text: soundWords(field, features), heard: true }));
      return nodeButton(steps[step].name, "", still("step", step), words, () => {
        choose(index, step);
        $("step").querySelector("button").focus();
      });
    })),
  ];
}

const soundWords = (field, features) =>
  (field ? `${features.join(", ")}: ${field}` : `hears ${features.join(", ")}`).replaceAll("_", " ");

function aboutStep(number_, pile, index) {
  const { moment } = state;
  const step = moment.steps[number_];
  const parts = [make("img", { src: still("step", number_), alt: `Picture of ${step.name}` })];
  if (pile) {
    parts.push(make("p", {}, link(`Back to ${pile.title}`, () => {
      choose(index);
      nodeAt(index).focus();
    })));
  }
  parts.push(
    make("h2", {}, step.name),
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

function valueRow({ name, value, min, max, kind, unit, doc, bound }, heard) {
  const bar = make("div", { class: "bar" });
  if (!bound && kind !== "bool" && max > min) {
    const dot = make("b");
    dot.style.left = `${Math.min(100, Math.max(0, (100 * (value - min)) / (max - min)))}%`;
    bar.append(dot);
  }
  const words = value === null ? "not used" : kind === "bool" ? (value ? "on" : "off") : `${number(value)}${unit ? ` ${unit}` : ""}`;
  const moved = heard.has(name.replace(/\.[xy]$/, ""));
  return make("div", { class: moved ? "value heard" : "value", title: doc || null },
    make("dt", {}, name), bound || kind === "bool" ? make("span") : bar, make("dd", {}, words));
}

const link = (words, onclick) => make("button", { type: "button", class: "link", onclick }, words);

function chooseName(name) {
  const { steps, nodes } = state.moment;
  const step = steps.findIndex((other) => other.name === name);
  const index = nodes.findIndex((node) => node.steps.includes(step));
  choose(index, nodes[index].steps.length > 1 ? step : null);
  nodeAt(index).focus();
}

// -- the track -------------------------------------------------------------

function drawTrack({ duration, levels, kicks }) {
  $("moment").max = Math.max(duration, Number($("moment").value));
  $("end").textContent = clock(Number($("moment").max));
  const wave = $("wave");
  wave.setAttribute("viewBox", `0 0 ${$("moment").max} 52`);
  if (!levels.length) return;
  const x = (index) => (index * duration) / levels.length;
  const top = levels.map((level, index) => `${x(index)},${51 - 40 * level}`);
  wave.replaceChildren(
    make("polygon", { class: "level", points: `0,52 ${top.join(" ")} ${duration},52` }),
    ...kicks.map((kick) => make("line", { class: "kick", x1: kick, x2: kick, y1: 2, y2: 10 })),
  );
}

$("moment").addEventListener("input", () => { $("time").textContent = clock(Number($("moment").value)); });
$("moment").addEventListener("change", () => go());
$("scene").addEventListener("change", () => go());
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
  $("moment").max = Math.max(60, about.t);
  $("moment").value = about.t;
  $("time").textContent = clock(about.t);
  const first = go();
  let scenes = false;
  while (!about.track || !scenes) {
    await pause(500);
    about = await ask("about");
    if (about.scenes.length && !scenes) {
      $("scene").replaceChildren(...about.scenes.map((name) => make("option", { value: name }, name)));
      $("scene").value = about.initial_scene;
      $("scene-label").hidden = false;
    }
    scenes = scenes || about.scenes.length > 0 || Boolean(about.track);
  }
  drawTrack(about.track);
  await first;
}
start().catch(() => { $("state").textContent = "Oblique has stopped. Run oblique path again."; });
