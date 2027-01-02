// Open a patch, in Oblique.app: type a few letters, press Return. The app lays this page over the window and calls
// `openPatch(about)`; the page answers with `{play}`, `{browse}`, `{forget}` or `{close}`. It is plain text in, text out.
"use strict";

const $ = (id) => document.getElementById(id);
const app = window.webkit?.messageHandlers?.open;
const say = (what) => app?.postMessage(what);
let about = { patches: [], recent: [], now: null, folders: {} };
let rows = []; // what the list shows, in its order
let chosen = 0;

function make(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  element.append(...children);
  return element;
}

// How well the letters of *wanted* are found in *text*, in their order: `{score, at}`, or null if one is missing.
// A letter that begins a word or follows the one before counts more, so "de sc" and "scenes" both find Demo Scenes.
function match(wanted, text) {
  const low = text.toLowerCase();
  if (low.length !== text.length) return null;
  const whole = low.indexOf(wanted);
  if (whole >= 0) {
    const begins = whole === 0 || /[^a-z0-9]/.test(low[whole - 1]);
    return { score: 1000 + (begins ? 500 : 0) + (whole === 0 ? 200 : 0) - text.length, at: [...wanted].map((_, i) => whole + i) };
  }
  const at = [];
  let score = 0;
  for (const letter of wanted.replaceAll(" ", "")) {
    const from = at.length ? at.at(-1) + 1 : 0;
    let found = low.indexOf(letter, from);
    if (found < 0) return null;
    if (found !== from || !at.length) { // rather the beginning of a later word than the middle of this one
      for (let i = found; i < low.length; i++) {
        if (low[i] === letter && (i === 0 || /[^a-z0-9]/.test(low[i - 1]))) {
          if (rest(low, wanted.replaceAll(" ", "").slice(at.length + 1), i + 1)) found = i;
          break;
        }
      }
    }
    score += found === from && at.length ? 15 : found === 0 || /[^a-z0-9]/.test(low[found - 1]) ? 10 : 1;
    at.push(found);
  }
  return { score: score - text.length / 10, at };
}

function rest(text, letters, from) {
  for (const letter of letters) {
    from = text.indexOf(letter, from) + 1;
    if (!from) return false;
  }
  return true;
}

// Each word as a whole, in any order: scattered letters are found in nearly every path.
function contains(wanted, text) {
  const found = wanted.split(/\s+/).map((word) => [word, text.toLowerCase().indexOf(word)]);
  return found.some(([, from]) => from < 0) ? null : { score: 500 - text.length, at: found.flatMap(([word, from]) => [...word].map((_, i) => from + i)) };
}

// The patches that fit, best first. What fits the name comes before what fits only its place.
function find(wanted) {
  const recency = (patch) => { const i = about.recent.indexOf(patch); return i < 0 ? 0 : 5 - i / 10; };
  return about.patches.flatMap((patch) => {
    const name = match(wanted, patch.name);
    const where = contains(wanted, patch.where);
    if (!name && !where) return [];
    const inName = name && (name.score >= 1000 || !where);
    return [{ patch, name: inName ? name.at : [], where: inName ? [] : where.at,
      score: (inName ? name.score : where.score) + recency(patch.patch) }];
  }).sort((a, b) => b.score - a.score || a.patch.name.localeCompare(b.patch.name));
}

// Without a search: the recent ones, then every patch by its folder.
function groups() {
  const byPatch = new Map(about.patches.map((patch) => [patch.patch, patch]));
  const recent = about.recent.filter((patch) => patch !== about.now && byPatch.has(patch)).slice(0, 5).map((patch) => byPatch.get(patch));
  const grouped = [...Map.groupBy(about.patches, ({ group }) => group)];
  return [...(recent.length ? [["Recent", recent]] : []), ...grouped].map(([group, patches]) => [group, patches.map((patch) => ({ patch, name: [], where: [] }))]);
}

function marked(text, at) {
  const found = new Set(at);
  return [...text].map((letter, i) => (found.has(i) ? make("b", {}, letter) : letter));
}

function row({ patch, name, where }, index) {
  const still = make("span", { class: "still" });
  if (patch.still) still.style.backgroundImage = `url(${JSON.stringify(patch.still)})`;
  const element = make("div", { class: "patch", role: "option", id: `row-${index}`, "aria-selected": "false" }, still,
    make("span", { class: "what" }, make("span", {}, ...marked(patch.name, name)), make("span", { class: "where" }, ...marked(patch.where, where))),
    ...(patch.patch === about.now ? [make("span", { class: "now" }, "Open now")] : []));
  element.addEventListener("click", () => play(index));
  element.addEventListener("pointermove", () => chosen !== index && choose(index, false));
  return element;
}

function draw() {
  const wanted = $("wanted").value.trim().toLowerCase();
  rows = [];
  const list = [];
  for (const [group, found] of wanted ? [["", find(wanted)]] : groups()) {
    if (group) {
      const heading = make("h2", { role: "presentation" }, group);
      const folder = about.folders[group];
      if (folder) {
        const forget = make("button", { type: "button", tabindex: "-1", title: "Take this folder off the list. Its files stay.", "aria-label": `Take ${group} off the list` }, "\u00d7");
        forget.addEventListener("click", () => say({ forget: folder }));
        heading.append(forget);
      }
      list.push(heading);
    }
    for (const each of found) {
      list.push(row(each, rows.length));
      rows.push(each.patch);
    }
  }
  $("patches").replaceChildren(...list);
  $("none").hidden = rows.length > 0;
  $("none").textContent = wanted ? `No patch fits \u201c${$("wanted").value.trim()}\u201d.` : "There are no patches here yet. Open a file or a folder.";
  choose(0);
  $("patches").scrollTop = 0;
}

function choose(index, scroll = true) {
  document.getElementById(`row-${chosen}`)?.setAttribute("aria-selected", "false");
  chosen = index;
  const element = document.getElementById(`row-${chosen}`);
  element?.setAttribute("aria-selected", "true");
  if (element) $("wanted").setAttribute("aria-activedescendant", element.id);
  else $("wanted").removeAttribute("aria-activedescendant");
  if (scroll) element?.scrollIntoView({ block: "nearest" });
}

function play(index) {
  if (rows[index]) say({ play: rows[index].patch });
}

const close = () => say({ close: true });

document.addEventListener("keydown", (event) => {
  if (event.isComposing) return;
  const command = event.metaKey || event.ctrlKey;
  const key = event.key.toLowerCase();
  const step = { arrowdown: 1, arrowup: -1, pagedown: 8, pageup: -8 }[key] ?? (event.ctrlKey ? { n: 1, p: -1 }[key] : undefined);
  if (step && !event.metaKey) {
    if (rows.length) choose(Math.abs(step) === 1 ? (chosen + step + rows.length) % rows.length : Math.max(0, Math.min(rows.length - 1, chosen + step)));
  } else if (key === "enter" && !event.target.closest("button")) play(chosen);
  else if (key === "escape" || (command && ["p", "["].includes(key))) close();
  else if (command && key === "o") say({ browse: true });
  else return;
  event.preventDefault();
});
document.addEventListener("click", (event) => {
  if (event.target === document.body || event.target === document.documentElement) close();
  else $("wanted").focus();
});
$("wanted").addEventListener("input", draw);
$("browse").addEventListener("click", () => say({ browse: true }));

// The app calls this each time. *again* keeps what was typed, as a folder came or went.
window.openPatch = (next, again = false) => {
  about = next;
  if (!again) $("wanted").value = "";
  draw();
  $("wanted").focus();
};
say({ ready: true });
