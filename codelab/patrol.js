// Local illustration only. No ROS connection, sensor access or hardware commands.
(() => {
  const demo = document.querySelector("#patrol-demo");
  if (!demo) return;
  const el = name => demo.querySelector("#patrol-" + name);
  const play = el("play"), slider = el("distance"), scenario = el("scenario"), sound = el("sound");
  const hips = demo.querySelectorAll(".patrol-hip");
  const wheels = demo.querySelectorAll("#patrol-car use");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const transform = (node, value) => node.setAttribute("transform", value);
  const show = (name, visible) => el(name).setAttribute("opacity", visible ? 1 : 0);
  const clamp = x => Math.min(1, Math.max(0, x));
  let seconds = 0, start, frame, playing = false, finished = false;
  let audio, voice;

  // A soft rising and falling call with a quieter harmonic. Only a user gesture enables sound.
  function silence() {
    if (voice) voice.forEach(osc => osc.stop());
    voice = null;
  }

  function enableSound() {
    if (!sound.checked) return silence();
    try {
      audio ??= new AudioContext();
      audio.resume();
    } catch {
      sound.checked = false;
      sound.disabled = true;
    }
  }

  function howl() {
    if (!audio || !sound.checked) return;
    const now = audio.currentTime;
    voice = [1, 2, 3].map(harmonic => {
      const osc = audio.createOscillator(), amp = audio.createGain();
      for (const [t, hz] of [[0, 295], [.19, 503], [.42, 525], [.57, 516], [.71, 519], [1, 326]]) {
        osc.frequency.linearRampToValueAtTime(hz * harmonic, now + t);
      }
      amp.gain.value = 0;
      amp.gain.linearRampToValueAtTime(.13 / harmonic ** 2, now + .17);
      amp.gain.setTargetAtTime(0, now + .72, .09);
      osc.connect(amp).connect(audio.destination);
      osc.start(now);
      osc.stop(now + 1.05);
      return osc;
    });
  }

  function stage(name, title, message) {
    if (demo.dataset.stage === name) return;
    demo.dataset.stage = name;
    el("status").querySelector("strong").textContent = title;
    el("status").querySelector("span").textContent = message;
    if (name === "howl") howl();
  }

  function draw(distance, travel, walk, sit, call, phase, signal) {
    const patrol = reduced.matches ? Number(seconds >= 5) : clamp(seconds / 5);
    transform(el("car"), `translate(${76 + 105 * patrol} ${162 - 15 * patrol})`);
    wheels.forEach(w => transform(w, `rotate(${280 * patrol} ${w.getAttribute("x")} -22)`));

    // Compress long distances to keep the entire mission in frame.
    const dx = Math.min(2.2, 300 / distance);
    const x = 585 - (distance - 10 - travel * walk) * dx;
    const gait = !reduced.matches && walk > 0 && walk < 1;
    const stride = gait ? Math.sin(walk * Math.PI * 2 * Math.min(7, Math.ceil(travel / 10))) : 0;
    const drop = 26 * sit;
    transform(el("dog"), `translate(${x} 230)`);
    transform(el("body"), `rotate(${-22 * sit} 34 -46)`);
    transform(el("tail"), `rotate(${stride * 17} -48 -51)`);
    transform(el("head"), `rotate(${-36 * call} 42 -52)`);
    el("rear").setAttribute("cy", -46 + drop);
    hips.forEach((leg, i) => {
      const rear = i % 2 === 0;
      const angle = (i === 0 || i === 3 ? -1 : 1) * stride * 19;
      transform(leg, `translate(${[-46, 19, -32, 34][i]} ${-46 + (rear ? drop : 0)}) rotate(${angle}) scale(1 ${rear ? 1 - drop / 45 : 1})`);
    });
    show("deer", scenario.value !== "missing-deer");
    show("check", phase === "verify");
    show("echo", phase === "sonar");
    show("howling", phase === "howl");
    show("message", phase === "signal" || phase === "reply");
    if (phase === "signal" || phase === "reply") {
      const route = el("route");
      route.setAttribute("d", `M156 68Q${(156 + x) / 2} -20 ${x + 50} 120`);
      const point = route.getPointAtLength(route.getTotalLength() * (reduced.matches ? .5 : signal));
      transform(el("packet"), `translate(${point.x} ${point.y})`);
    }
    const left = x + 84;
    show("ruler", seconds >= 7.65 && scenario.value === "deer");
    el("line").setAttribute("d", `M${left} 253v17m0-8H699m0-9v17`);
    el("ticks").setAttribute("d", `M${left} 262H699`);
  }

  function paint() {
    const t = seconds, distance = Number(slider.value);
    const missing = scenario.value === "missing-deer", noEcho = scenario.value === "no-echo";
    const travel = distance - 10 > 2 ? distance - 10 : 0;
    const measured = !missing && !noEcho && t >= 7.65;
    const sitAt = travel ? 10 : 7.65, replyAt = sitAt + 1.65;
    const end = missing ? 6.85 : noEcho ? 7.65 : replyAt + .85;
    finished = t >= end;
    el("progress").value = clamp(t / end);
    if (t === 0 && !playing) stage("ready", "Ready", "Start the patrol to see how the robots work together.");
    else if (t < 5) stage("patrol", "Patrolling", "PiCar follows the track. The 20-second patrol plays in five seconds.");
    else if (t < 5.95) stage("signal", "Investigate", "PiCar stops at the timed checkpoint and sends one request to PiDog.");
    else if (t < 6.85) stage("verify", "Checking the camera", "PiDog looks for the wooden deer before using sonar.");
    else if (missing) stage("hold", "Hold", "No deer in view. PiDog declines the request without ranging, walking or howling.");
    else if (t < 7.65) stage("sonar", "Deer confirmed", "PiDog measures the distance while seated.");
    else if (noEcho) stage("hold", "Hold", "No usable echo. PiDog declines the request and stays seated and silent.");
    else if (t < sitAt) stage("walk", "Approaching", "PiDog subtracts a 10 cm gap from the reading and walks the planned distance.");
    else if (t < sitAt + .55) stage("sit", "Seated", travel ? "PiDog sits down after the approach." : "At most 2 cm of travel, so PiDog skips the walk.");
    else if (t < replyAt) stage("howl", "Howling", "PiDog raises its head and howls once.");
    else if (!finished) stage("reply", "Reply", "PiDog sends the result back to PiCar.");
    else stage("success", "Success", "PiCar received the reply. PiDog " + (travel ? "walked " + travel + " cm, sat and howled once." : "stayed seated and howled once."));

    if (measured && el("reading").textContent === "—") {
      el("reading").textContent = distance + " cm";
      const cycles = Math.floor(travel / 10), remainder = travel % 10;
      el("plan").textContent = distance + " − 10 = " + (distance - 10) + " cm";
      const steps = document.createElement("small");
      steps.textContent = travel ? [cycles && cycles + " × 10 cm", remainder && remainder + " cm"].filter(Boolean).join(" + ") : "Skip walk (≤ 2 cm)";
      el("plan").append(steps);
      el("gap").textContent = distance - travel + " cm";
    } else if (noEcho && finished) el("reading").textContent = "No echo";

    const walk = measured && travel ? clamp((t - 7.9) / 2.1) : 0;
    const stance = measured && travel ? 1 - clamp((t - 7.65) / .25) + clamp((t - sitAt) / .4) : 1;
    const call = measured ? Math.min(clamp((t - sitAt - .55) / .2), clamp((replyAt - t) / .2)) : 0;
    const signal = t < 6 ? clamp((t - 5) / .95) : 1 - clamp((t - replyAt) / .85);
    const pose = n => reduced.matches ? Math.round(n) : n;
    draw(distance, travel, pose(walk), pose(stance), pose(call), demo.dataset.stage, signal);
  }

  function pause() {
    cancelAnimationFrame(frame);
    silence();
    playing = false;
    demo.dataset.running = "false";
    play.textContent = finished ? "Replay" : seconds > 0 ? "Resume" : "Play";
  }

  function tick(now) {
    seconds = Math.max(0, (now - start) / 1000);
    paint();
    if (finished) pause();
    else frame = requestAnimationFrame(tick);
  }

  function reset() {
    seconds = 0;
    finished = false;
    pause();
    slider.disabled = scenario.value !== "deer";
    el("cm").textContent = slider.disabled ? "—" : slider.value + " cm";
    for (const id of ["reading", "plan", "gap"]) el(id).textContent = "—";
    paint();
  }

  function run() {
    if (finished) reset();
    enableSound();
    playing = true;
    demo.dataset.running = "true";
    play.textContent = "Pause";
    start = performance.now() - seconds * 1000;
    tick(performance.now());
  }

  play.addEventListener("click", () => playing ? pause() : run());
  el("restart").addEventListener("click", () => { reset(); run(); });
  scenario.addEventListener("change", reset);
  slider.addEventListener("input", reset);
  sound.addEventListener("change", enableSound);
  window.addEventListener("pagehide", pause);
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  const lesson = demo.closest("[data-lesson]");
  // Stop the simulated howl before the recording starts.
  lesson?.querySelectorAll(".walkthrough").forEach(card => card.addEventListener("click", pause));
  if (lesson) new MutationObserver(() => { if (lesson.hidden) pause(); })
    .observe(lesson, { attributes: true, attributeFilter: ["hidden"] });
  reset();
})();
