"use strict";

const lessons = [...document.querySelectorAll("[data-lesson]")];
const filmViewer = document.querySelector(".film-viewer");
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
// A completed earlier version counts once even when the chapter was renamed.
const prior = new Set(Array.isArray(saved.completed) ? saved.completed : []);
const completed = new Set();
for (const lesson of lessons) {
  const predecessors = [...lesson.querySelectorAll("[data-previous-lesson]")];
  if (prior.has(lesson.id) || predecessors.some(alias => prior.has(alias.id))) {
    completed.add(lesson.id);
  }
}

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
  if (filmViewer.open) filmViewer.close();
  active = index;
  const lesson = lessons[index];
  for (const [lessonIndex, item] of lessons.entries()) {
    const current = lessonIndex === index;
    item.hidden = !current;
    if (current) steps[lessonIndex].setAttribute("aria-current", "step");
    else steps[lessonIndex].removeAttribute("aria-current");
  }
  setOutline(false);
  // A deep link can open a lesson below the visible part of the desktop outline.
  const step = steps[index];
  if (step.offsetTop < sidebar.scrollTop ||
      step.offsetTop + step.offsetHeight > sidebar.scrollTop + sidebar.clientHeight) {
    sidebar.scrollTop = step.offsetTop - (sidebar.clientHeight - step.offsetHeight) / 2;
  }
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
  const fragment = currentFragment();
  const index = lessonIndex(fragment);
  if (index < 0) return;
  const atLesson = fragment === lessons[index].id;
  showLesson(index, atLesson);
  if (!atLesson) document.getElementById(fragment)?.scrollIntoView({ block: "start" });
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

function copyButton(code, label) {
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = "Copy";
  copy.setAttribute("aria-label", label);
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
  return copy;
}

function setupWalkthroughs() {
  const screen = filmViewer.querySelector(".film-screen");
  const heading = filmViewer.querySelector("#film-heading");
  const note = filmViewer.querySelector(".film-note");
  const positions = new Map();
  filmViewer.addEventListener("close", () => {
    const video = screen.querySelector("video");
    if (video) {
      video.pause();
      if (video.currentTime) positions.set(video.src, video.ended ? 0 : video.currentTime);
      video.removeAttribute("src");
      video.load();
    }
    screen.replaceChildren();
  });
  filmViewer.addEventListener("click", event => {
    if (event.target === filmViewer) filmViewer.close();
  });
  for (const card of document.querySelectorAll(".walkthrough")) {
    const { movie, subtitles, youtube } = card.dataset;
    card.addEventListener("click", () => {
      // File URLs have no HTTP referrer for the YouTube embed.
      const watchURL = "https://youtu.be/" + youtube;
      if (!movie && location.protocol === "file:") {
        window.open(watchURL, "_blank", "noopener");
        return;
      }
      heading.textContent = card.querySelector("strong").textContent;
      note.textContent = card.querySelector(".film-info > span:last-child").textContent;
      if (youtube) {
        const link = document.createElement("a");
        link.href = watchURL;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Watch on YouTube";
        note.append(" ", link);
      }
      filmViewer.showModal();
      if (!movie) {
        const embed = document.createElement("iframe");
        embed.title = heading.textContent;
        embed.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
        embed.allowFullscreen = true;
        embed.referrerPolicy = "strict-origin-when-cross-origin";
        embed.src = "https://www.youtube-nocookie.com/embed/" + youtube + "?autoplay=1&playsinline=1";
        screen.replaceChildren(embed);
        return;
      }
      const video = document.createElement("video");
      video.controls = true;
      video.playsInline = true;
      video.setAttribute("aria-label", heading.textContent);
      video.poster = card.querySelector("img").src;
      if (subtitles) {
        const track = document.createElement("track");
        const soundCues = movie === "videos/orchard.mp4";
        track.kind = soundCues ? "captions" : "subtitles";
        track.label = soundCues ? "English sound cues" : "English narration";
        track.srclang = "en";
        track.src = subtitles;
        track.default = !soundCues;
        video.append(track);
      }
      video.src = movie;
      if (positions.has(video.src)) video.currentTime = positions.get(video.src);
      video.addEventListener("error", () => {
        if (!video.isConnected) return;
        const link = document.createElement("a");
        link.href = movie;
        link.textContent = "Open the MP4";
        link.target = "_blank";
        note.prepend("This browser couldn’t play the video. ", link, ". ");
      });
      screen.replaceChildren(video);
      video.play().catch(() => {}); // Native controls remain available if autoplay is restricted.
    });
  }
}

function setupOverviewMotion() {
  const poster = document.querySelector(".hero-motion source");
  const button = document.querySelector(".hero-motion button");
  const reducedMotion = window.matchMedia(poster.media);
  function setPaused(paused) {
    poster.media = paused ? "all" : "not all";
    button.classList.toggle("paused", paused);
    button.setAttribute("aria-label", paused ? "Play animation" : "Pause animation");
  }
  setPaused(reducedMotion.matches);
  reducedMotion.addEventListener("change", event => setPaused(event.matches));
  button.addEventListener("click", () => setPaused(poster.media !== "all"));
  button.hidden = false;
}

function setupScreenshotViewer() {
  const viewer = document.querySelector(".shot-viewer");
  if (!viewer?.showModal) return;
  const canvas = viewer.querySelector(".shot-canvas");
  const preview = canvas.querySelector("img");
  const zoom = viewer.querySelector("[data-zoom]");
  new ResizeObserver(() => {
    zoom.hidden = !canvas.classList.contains("actual-size") && preview.clientWidth >= preview.naturalWidth;
  }).observe(preview);
  function setZoom(actual) {
    canvas.classList.toggle("actual-size", actual);
    zoom.textContent = actual ? "Fit to screen" : "Actual size";
    canvas.scrollTo(0, 0);
  }
  zoom.addEventListener("click", () => setZoom(!canvas.classList.contains("actual-size")));
  viewer.addEventListener("click", event => {
    if (event.target === viewer) viewer.close();
  });
  for (const figure of document.querySelectorAll(".setup-shot")) {
    const image = figure.querySelector("img");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Enlarge";
    button.setAttribute("aria-label", "Enlarge screenshot. " + image.alt);
    button.setAttribute("aria-haspopup", "dialog");
    button.addEventListener("click", () => {
      preview.src = image.src;
      preview.alt = image.alt;
      setZoom(false);
      viewer.showModal();
    });
    figure.querySelector("figcaption").append(button);
  }
}

function addCopyButtons() {
  const languages = { sh: "Shell", bat: "Command Prompt", sshconfig: "SSH config", text: "Output",
    python: "Python", c: "C", cpp: "C++", xml: "XML" };
  for (const code of document.querySelectorAll(".lesson-body pre > code")) {
    if (code.closest(".platform-code")) continue;
    const pre = code.parentElement;
    const wrapper = document.createElement("div");
    const toolbar = document.createElement("div");
    const language = [...code.classList].find(name => name.startsWith("language-"))?.slice(9);
    const languageLabel = languages[language] ?? language ?? "Code";
    const source = code.dataset.source;
    const label = document.createElement(source ? "a" : "span");
    wrapper.className = "code-block";
    toolbar.className = "code-toolbar";
    label.className = "code-language";
    label.textContent = languageLabel;
    if (source) {
      const kind = language === "text" ? "Source" : languageLabel + " source";
      label.textContent = kind + " · " + source;
      label.href = code.dataset.sourceUrl;
      label.title = source;
    }
    const kind = source ? " excerpt" : " block";
    const copy = copyButton(code, "Copy " + languageLabel.toLowerCase() + kind);
    toolbar.append(label, copy);
    pre.replaceWith(wrapper);
    wrapper.append(toolbar, pre);
  }
}

function addPlatformTabs() {
  const groups = [];
  function selectPlatform(index) {
    for (const group of groups) {
      group.forEach(({ tab, panel, copy }, option) => {
        const selected = option === index;
        tab.setAttribute("aria-selected", String(selected));
        tab.tabIndex = selected ? 0 : -1;
        panel.hidden = !selected;
        copy.hidden = !selected;
      });
    }
  }

  for (const block of document.querySelectorAll(".platform-code")) {
    const toolbar = document.createElement("div");
    toolbar.className = "code-toolbar platform-toolbar";
    const tablist = document.createElement("div");
    tablist.className = "platform-tablist";
    tablist.setAttribute("role", "tablist");
    tablist.setAttribute("aria-label", "Workstation platform");
    toolbar.append(tablist);
    const group = Array.from(block.querySelectorAll("[data-platform-panel]"), (panel, index) => {
      const platform = panel.dataset.platformPanel;
      const id = "platform-" + groups.length + "-" + index;
      const tab = document.createElement("button");
      tab.type = "button";
      tab.className = "platform-tab";
      tab.textContent = platform;
      tab.id = id + "-tab";
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", id);
      tab.addEventListener("click", () => selectPlatform(index));
      tablist.append(tab);
      panel.id = id;
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", tab.id);
      panel.tabIndex = 0;
      const copy = copyButton(panel.querySelector("code"), "Copy " + platform + " commands");
      toolbar.append(copy);
      return { tab, panel, copy };
    });
    tablist.addEventListener("keydown", event => {
      const current = group.findIndex(({ tab }) => tab === event.target);
      if (current === -1) return;
      const next = {
        ArrowLeft: (current + group.length - 1) % group.length,
        ArrowRight: (current + 1) % group.length,
        Home: 0,
        End: group.length - 1,
      }[event.key];
      if (typeof next !== "number") return;
      event.preventDefault();
      selectPlatform(next);
      group[next].tab.focus();
    });
    groups.push(group);
    block.prepend(toolbar);
    block.classList.add("has-tabs");
  }
  selectPlatform(0);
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

function setupMenderDemo() {
  const demo = document.querySelector("#ota-demo");
  const signer = demo.querySelector("#ota-signer");
  const install = demo.querySelector("#ota-install");
  const commit = demo.querySelector("#ota-commit");
  const rollback = demo.querySelector("#ota-rollback");
  // Only a pending update has different on-disk and committed values.
  function display(state, message) {
    const activeCount = state === "baseline" ? 3 : 5;
    const committedCount = state === "committed" ? 5 : 3;
    demo.querySelector("#ota-release").textContent = "pidog-wag-" + committedCount;
    demo.querySelector("#ota-file").textContent = String(activeCount);
    demo.querySelector("#ota-wags").textContent = "wags=" + activeCount;
    // Each 50-unit segment is a 300 ms hold. Center before and after the wag loop.
    demo.querySelector("#ota-trace").setAttribute("d",
      "M0 33h50" + "V57h50V9h50".repeat(activeCount) + "V33H600");
    signer.disabled = install.disabled = state !== "baseline";
    rollback.disabled = commit.disabled = state !== "pending";
    demo.querySelector("#ota-status").textContent = message;
  }
  function reset() {
    signer.value = "unsigned";
    display("baseline", "Three wags are committed. Choose a signature and try the update.");
  }
  install.addEventListener("click", () => {
    if (signer.value === "trusted") {
      display("pending", "Pending. The next run uses five wags while the committed release still says three.");
    } else {
      display("baseline", signer.value === "unsigned" ?
        "Rejected. The signature is missing. Three wags remain active." :
        "Rejected. The signature does not match the enrolled key. Three wags remain active.");
    }
  });
  rollback.addEventListener("click", () => {
    display("baseline", "Rolled back. The previous file is active again and PiDog will wag three times.");
  });
  commit.addEventListener("click", () => {
    display("committed", "Five wags are committed. Returning to three now requires another deployment.");
  });
  demo.querySelector("#ota-reset").addEventListener("click", reset);
  reset();
  demo.hidden = false;
}

const requested = currentFragment();
const initialIndex = lessonIndex(requested || (typeof saved.active === "string" ? saved.active : ""));
document.body.classList.add("is-enhanced");
document.querySelector(".pager").hidden = false;
mobileToggle.hidden = false;
setupOverviewMotion();
setupScreenshotViewer();
setupWalkthroughs();
addCopyButtons();
addPlatformTabs();
updatePwm();
setupMenderDemo();
const start = Math.max(0, initialIndex);
showLesson(start);
if (requested && requested !== lessons[start].id) {
  document.getElementById(requested)?.scrollIntoView({ block: "start" });
}
