"use strict";

const lessons = [...document.querySelectorAll("[data-lesson]")];
const steps = [...document.querySelectorAll("[data-step]")];
const storageKey = "qnx-pidog-codelab-v1";
const progress = document.querySelector("#lesson-progress");
const progressLabel = document.querySelector("#progress-label");
const position = document.querySelector("#page-position");
const next = document.querySelector("#next");
const previous = document.querySelector("#previous");
const finishNotice = document.querySelector("#finish-notice");
const sidebar = document.querySelector(".sidebar");
const mobileToggle = document.querySelector(".outline-toggle");
let active = 0;
let saved = {};
try {
  saved = JSON.parse(localStorage.getItem(storageKey)) ?? {};
} catch {
  // The lab remains usable when storage is unavailable.
}
const knownIds = new Set(lessons.map(lesson => lesson.id));
const completed = new Set(Array.isArray(saved.completed)
  ? saved.completed.filter(id => knownIds.has(id))
  : []);

function saveProgress() {
  try {
    localStorage.setItem(storageKey, JSON.stringify({
      active: lessons[active].id,
      completed: [...completed],
    }));
  } catch {
    // Current-session progress still works.
  }
}

function setOutline(open) {
  sidebar.classList.toggle("is-open", open);
  mobileToggle.setAttribute("aria-expanded", String(open));
}

function updateProgress() {
  progress.value = completed.size;
  progressLabel.textContent = completed.size + " of " + lessons.length + " complete";
  for (const [index, step] of steps.entries()) {
    const done = completed.has(lessons[index].id);
    step.classList.toggle("is-complete", done);
    step.querySelector("[data-step-status]").textContent = done ? " (complete)" : "";
  }
  saveProgress();
}

function showLesson(index, focus = false) {
  active = index;
  const lesson = lessons[index];
  for (const [lessonIndex, item] of lessons.entries()) {
    const current = lessonIndex === index;
    item.hidden = !current;
    if (current) steps[lessonIndex].setAttribute("aria-current", "step");
    else steps[lessonIndex].removeAttribute("aria-current");
  }
  setOutline(false);
  position.textContent = "Lesson " + (index + 1) + " of " + lessons.length;
  next.textContent = index === lessons.length - 1 ? "Finish codelab" : "Next lesson";
  previous.disabled = index === 0;
  finishNotice.hidden = true;
  document.title = index === 0 ? "PiDog QNX Codelab" : lesson.dataset.title + " | PiDog Codelab";
  updateProgress();
  if (focus) {
    window.scrollTo(0, 0);
    lesson.querySelector("[data-focus]").focus({ preventScroll: true });
  }
}

function lessonIndex(fragment) {
  const target = document.getElementById(fragment);
  return lessons.indexOf(target?.closest("[data-lesson]"));
}

function currentFragment() {
  try {
    return decodeURIComponent(window.location.hash.slice(1));
  } catch {
    return "";
  }
}

function openLesson(index) {
  const fragment = lessons[index].id;
  if (currentFragment() === fragment) showLesson(index, true);
  else window.location.hash = fragment;
}

window.addEventListener("hashchange", () => {
  const index = lessonIndex(currentFragment());
  if (index >= 0) showLesson(index, true);
});

previous.addEventListener("click", () => {
  if (active > 0) openLesson(active - 1);
});
next.addEventListener("click", () => {
  completed.add(lessons[active].id);
  updateProgress();
  if (active < lessons.length - 1) {
    openLesson(active + 1);
    return;
  }
  const remaining = lessons.length - completed.size;
  finishNotice.textContent = remaining
    ? "Final lesson completed. " + remaining + (remaining === 1 ? " lesson remains." : " lessons remain.")
    : "Codelab completed. All " + lessons.length + " lessons are marked complete.";
  finishNotice.hidden = false;
  finishNotice.scrollIntoView({ block: "nearest" });
});
for (const step of steps) {
  step.addEventListener("click", () => setOutline(false));
}
document.querySelector("[data-start]").addEventListener("click", () => {
  completed.add(lessons[0].id);
  updateProgress();
});
mobileToggle.addEventListener("click", () => setOutline(mobileToggle.getAttribute("aria-expanded") !== "true"));

const clipboardNotice = document.querySelector("#copy-result");

function selectText(code) {
  const range = document.createRange();
  range.selectNodeContents(code);
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
}

function addCopyButtons() {
  const languages = { sh: "Shell", bat: "Command Prompt", sshconfig: "SSH config", text: "Output",
    python: "Python", c: "C", cpp: "C++", xml: "XML" };
  for (const code of document.querySelectorAll(".lesson-body pre > code")) {
    const pre = code.parentElement;
    const wrapper = document.createElement("div");
    const toolbar = document.createElement("div");
    const copy = document.createElement("button");
    const language = [...code.classList].find(name => name.startsWith("language-"))?.slice(9);
    const languageLabel = languages[language] ?? language ?? "Code";
    const source = code.dataset.source;
    const label = document.createElement(source ? "a" : "span");
    wrapper.className = "code-block";
    toolbar.className = "code-toolbar";
    label.className = "code-language";
    label.textContent = source ?? languageLabel;
    if (source) {
      label.href = code.dataset.sourceUrl;
      label.title = source;
    }
    copy.type = "button";
    copy.textContent = "Copy";
    const kind = source ? " excerpt" : " block";
    copy.setAttribute("aria-label", "Copy " + languageLabel.toLowerCase() + kind);
    let reset;
    copy.addEventListener("click", async () => {
      clearTimeout(reset);
      try {
        await navigator.clipboard.writeText(code.textContent);
        copy.textContent = "Copied";
        clipboardNotice.textContent = "Code copied to the clipboard.";
      } catch {
        selectText(code);
        copy.textContent = "Selected";
        clipboardNotice.textContent = "Code selected. Use your keyboard shortcut to copy it.";
      }
      reset = setTimeout(() => { copy.textContent = "Copy"; }, 1800);
    });
    toolbar.append(label, copy);
    pre.replaceWith(wrapper);
    wrapper.append(toolbar, pre);
  }
}

const slider = document.querySelector("#servo-angle");
const angleValue = document.querySelector("#angle-value");
const pulseValue = document.querySelector("#pulse-value");
const tickValue = document.querySelector("#tick-value");
const packetValue = document.querySelector("#packet-value");
const waveform = document.querySelector("#waveform");

function updatePwm() {
  const angle = Number(slider.value);
  const micros = 500 + (angle + 90) * 2000 / 180;
  const ticks = Math.trunc(micros * 4095 / 20000);
  const value = ticks.toString(16).padStart(4, "0");
  angleValue.value = angle + "°";
  pulseValue.value = Math.round(micros).toLocaleString("en-US") + " µs";
  tickValue.value = String(ticks);
  packetValue.value = "29 " + value.slice(0, 2) + " " + value.slice(2);
  waveform.style.setProperty("--duty", (micros / 200) + "%");
}
slider.addEventListener("input", updatePwm);

const requested = currentFragment();
const initialIndex = lessonIndex(requested || (typeof saved.active === "string" ? saved.active : ""));
document.body.classList.add("is-enhanced");
document.querySelector(".pager").hidden = false;
mobileToggle.hidden = false;
addCopyButtons();
updatePwm();
showLesson(Math.max(0, initialIndex));
