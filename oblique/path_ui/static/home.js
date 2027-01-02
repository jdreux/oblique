// The home screen of Oblique.app. The app lays this page over its falling light and calls `home(about)` and `settings()`.
// The page answers with `{return}`, `{open}`, `{play}`, `{keep, value}`, `{menu}`, `{logs}`, `{update}` or `{drag}`.
// The keys with ⌘ are those of the app's menus.
"use strict";

const $ = (id) => document.getElementById(id);
const app = window.webkit?.messageHandlers?.home;
const say = (what) => app?.postMessage(what);
const SCALES = [2, 4 / 3, 1, 1 / 2, 1 / 3, 1 / 4]; // of 1920 x 1080, as in page.js
const AT_FIRST = 1 / 3; // what play.py draws before anything was chosen
let canReturn = false;

function option(value, text) {
  const element = document.createElement("option");
  element.value = value;
  element.textContent = text;
  return element;
}

window.home = ({ patch, open, notice, recent, sound, kept, inputs }) => {
  canReturn = Boolean(patch);
  $("return").hidden = !patch;
  $("return").firstChild.textContent = `${open ? "Back to" : "Play"} ${patch}`;
  $("notice").hidden = !notice;
  $("notice").textContent = notice;
  $("recent").hidden = !recent.length;
  $("recent").querySelector("div").replaceChildren(...recent.map(({ patch: each, name }) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = name;
    button.addEventListener("click", () => say({ play: each }));
    return button;
  }));
  $("sound").textContent = sound;

  const names = { 2: ", 4K", [4 / 3]: ", 1440p", 1: ", full HD" };
  $("scale").replaceChildren(...SCALES.map((scale) => option(scale, `${1920 * scale} \u00d7 ${1080 * scale}${names[scale] ?? ""}`)));
  const scale = typeof kept.scale === "number" ? kept.scale : AT_FIRST;
  $("scale").value = SCALES.reduce((a, b) => (Math.abs(b - scale) < Math.abs(a - scale) ? b : a));

  const wanted = typeof kept.midi === "string" ? kept.midi : "all";
  const choices = [["all", "All inputs"], ["none", "None"], ...inputs.map((name) => [name, name])];
  if (!choices.some(([value]) => value.toLowerCase() === wanted.toLowerCase())) choices.push([wanted, wanted]);
  $("midi").replaceChildren(...choices.map(([value, text]) => option(value, text)));
  $("midi").value = choices.find(([value]) => value.toLowerCase() === wanted.toLowerCase())[0];
};

window.settings = () => ($("settings").open ? $("settings").close() : $("settings").showModal());

$("return").addEventListener("click", () => say({ return: true }));
$("open").addEventListener("click", () => say({ open: true }));
$("show-settings").addEventListener("click", window.settings);
$("logs").addEventListener("click", () => say({ logs: true }));
$("update").addEventListener("click", () => say({ update: true }));
$("scale").addEventListener("change", () => say({ keep: "scale", value: Number($("scale").value) }));
$("midi").addEventListener("change", () => say({ keep: "midi", value: $("midi").value }));
$("sound").addEventListener("click", () => {
  const { left, bottom } = $("sound").getBoundingClientRect();
  say({ menu: "sound", x: left, y: bottom + 4 });
});

document.addEventListener("keydown", (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey || $("settings").open) return;
  const leaves = event.key === "Escape" || (event.key === " " && !event.target.closest("button"));
  if (!leaves || event.repeat) return;
  event.preventDefault();
  if (canReturn) say({ return: true });
});
document.addEventListener("mousedown", (event) => { // an empty place moves the window; beside the settings it closes them
  if (event.target === $("settings")) {
    const { left, right, top, bottom } = $("settings").getBoundingClientRect();
    if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) $("settings").close();
  } else if (event.button === 0 && !event.target.closest("button, dialog")) say({ drag: event.detail });
});
say({ ready: true });
