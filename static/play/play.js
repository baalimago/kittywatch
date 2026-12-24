// Runs the cat, the yarn, the laser pointer and the cursors on top of any page.
// It needs nothing from the page. The page can ask for quiet, see isBusy().

import { BALL, BED, CAT } from "./art.js";
import { Cat } from "./cat.js";
import { Yarn } from "./yarn.js";

const SETTING = "kittywatch_cat"; // "awake" or "asleep", once someone has chosen
const LASER_EVERY = [45, 90];
const LASER_FOR = 14;
const SHAKE = 5200; // pixels of shaking that win the cursor back
const YANK = 0.07; // what a click is worth, as a share of that

const seconds = () => performance.now() / 1000;
const between = ([low, high]) => low + Math.random() * (high - low);
const at = (x, y) => `translate3d(${x.toFixed(1)}px,${y.toFixed(1)}px,0)`;
const file = (name) => new URL(name, import.meta.url).href;

const remembered = {
  get: () => { try { return localStorage.getItem(SETTING); } catch { return null; } },
  set: (value) => { try { localStorage.setItem(SETTING, value); } catch { /* blocked: ask again next page */ } },
};

function start() {
  const host = document.createElement("kitty-play");
  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = `
    <link rel="stylesheet" href="${file("play.css")}">
    <div class="room" hidden>
      <div class="shield" hidden></div>
      <div aria-hidden="true" class="toys">
        <svg class="tails"></svg>
        <img class="dot" src="${file("laser.svg")}" alt="" hidden>
        <div class="cat"><div class="shadow"></div><div class="body">${CAT}</div></div>
        <img class="loot" src="${file("paw.svg")}" alt="" hidden>
        <div class="bubble" hidden><span></span><small></small><div class="meter"><i></i></div></div>
      </div>
      <button type="button" class="bed">${BED}</button>
    </div>`;
  const $ = (selector) => root.querySelector(selector);
  const room = $(".room");
  const shield = $(".shield");
  const toys = $(".toys");
  const catEl = $(".cat");
  const body = $(".body");
  const shadow = $(".shadow");
  const loot = $(".loot");
  const dot = $(".dot");
  const bubble = $(".bubble");
  const meter = $(".meter i");
  const pupils = $(".sit .pupils");
  const bed = $(".bed");

  const cursors = document.createElement("link");
  cursors.rel = "stylesheet";
  cursors.href = file("cursors.css");
  document.head.append(cursors);
  document.body.append(host);

  let width = innerWidth;
  let height = innerHeight;
  let mouse = null; // { x, y } while a mouse is over the page
  let buttonDown = false;
  let tap = null; // where a finger last tapped: { x, y, until }
  let last = { x: 0, y: 0 };
  let laserUntil = 0;
  let nextLaser = seconds() + between(LASER_EVERY);
  let frame = 0;
  let timer = 0;
  let drawnAt = seconds();

  const cat = new Cat({ x: width * 0.15, y: height, now: seconds() });
  const balls = [];
  for (let i = 0; i < (width < 700 ? 1 : 2); i++) {
    const ball = new Yarn(width * (0.35 + i * 0.3), 17 - i * 3);
    ball.el = document.createElement("div");
    ball.el.className = "ball";
    ball.el.innerHTML = BALL(ball.r);
    ball.thread = document.createElementNS("http://www.w3.org/2000/svg", "path");
    $(".tails").append(ball.thread);
    toys.insertBefore(ball.el, catEl);
    balls.push(ball);
  }

  // Motion only starts on its own for people who haven't asked for less of it.
  const choice = remembered.get();
  let awake = choice ? choice === "awake" : !matchMedia("(prefers-reduced-motion: reduce)").matches;

  /** Someone is in the middle of something that the cat must not interrupt. */
  function isBusy() {
    const focused = document.activeElement;
    return buttonDown
      || Boolean(document.fullscreenElement)
      || Boolean(focused?.closest("form, [contenteditable]"))
      || Boolean(mouse?.over?.closest("form"))
      || [...document.querySelectorAll("dialog[open], [data-cat-nap]")].some((el) => el.getClientRects().length > 0);
  }

  function world(now) {
    const busy = isBusy();
    let target = null;
    if (tap && now < tap.until) target = { x: tap.x, y: tap.y, solid: false };
    else if (mouse) target = { x: mouse.x, y: mouse.y, solid: now >= laserUntil };
    return { width, height, busy, target, yarn: balls };
  }

  // --- the loop: it only runs while something moves ---

  function wake() {
    if (frame || !awake || document.hidden) return;
    clearTimeout(timer);
    frame = requestAnimationFrame(tick);
  }

  function tick() {
    frame = 0;
    const now = seconds();
    const step = Math.min(0.05, now - drawnAt);
    drawnAt = now;
    switchLaser(now);
    const scene = world(now);
    if (scene.busy && cat.holding) release();
    if (scene.busy) cat.callOff();
    const event = cat.tick(now, scene);
    if (event === "caught") steal();
    if (event === "bored") release("Bored now. Keep it.");
    if (mouse) {
      if (!scene.busy && !cat.holding) {
        for (const ball of balls) ball.nudge(mouse, mouse.x - last.x, mouse.y - last.y, step);
      }
      last = { x: mouse.x, y: mouse.y };
    }
    for (const ball of balls) ball.tick(step, width, height);
    draw();

    if (cat.state === "asleep") return settle();
    if (cat.still && balls.every((ball) => ball.still)) {
      // Nothing moves until the cat gets its next idea. CSS does the tail.
      timer = setTimeout(wake, Math.max(50, (cat.until - now) * 1000));
    } else {
      wake();
    }
  }

  function draw() {
    if (catEl.dataset.pose !== cat.pose) catEl.dataset.pose = cat.pose;
    catEl.style.transform = at(cat.x, cat.y);
    body.style.transform = `translateY(${-cat.lift}px) scaleX(${cat.dir})`;
    shadow.style.transform = `scaleX(${1 - cat.lift / 90})`;
    if (cat.state === "rest" && mouse) {
      const angle = Math.atan2(mouse.y - (cat.y - 58), (mouse.x - cat.x) * cat.dir);
      pupils.setAttribute("transform", `translate(${(Math.cos(angle) * 1.6).toFixed(1)} ${Math.sin(angle).toFixed(1)})`);
    }
    for (const ball of balls) {
      ball.el.style.transform = `${at(ball.x - ball.r, ball.y - ball.r)} rotate(${ball.angle.toFixed(2)}rad)`;
      if (!ball.still || !ball.drawn) ball.thread.setAttribute("d", ball.tailPath);
      ball.drawn = true;
    }
    if (cat.holding) {
      const { x, y } = cat.paws;
      loot.style.translate = `${x}px ${y}px`;
      meter.style.transform = `scaleX(${Math.min(1, cat.freedom)})`;
      placeBubble();
    }
  }

  // --- the fight over the cursor ---

  function steal() {
    shield.hidden = false;
    loot.hidden = false;
    loot.classList.remove("home");
    say("Mine!", "Shake the mouse to win it back");
    $(".meter").hidden = false;
  }

  function release(words = "") {
    cat.letGo();
    if (shield.hidden) return;
    loot.classList.add("home");
    // The real pointer never left the mouse, so the paw flies back to it.
    if (mouse) loot.style.translate = `${mouse.x}px ${mouse.y}px`;
    setTimeout(() => {
      if (cat.holding) return;
      shield.hidden = true;
      loot.hidden = true;
    }, mouse ? 160 : 0);
    if (words) say(words);
    else bubble.hidden = true;
  }

  let hush = 0;
  function say(words, more = "") {
    $(".bubble span").textContent = words;
    $(".bubble small").textContent = more;
    $(".meter").hidden = true;
    bubble.hidden = false;
    clearTimeout(hush);
    if (!more) hush = setTimeout(() => (bubble.hidden = true), 1600);
    placeBubble();
  }

  function placeBubble() {
    const wide = bubble.offsetWidth;
    const tall = bubble.offsetHeight;
    const above = cat.y - 100 - tall;
    const x = Math.max(8, Math.min(width - wide - 8, cat.x - wide / 2));
    bubble.style.transform = at(x, above > 8 ? above : Math.min(height - tall - 8, cat.y + 14));
  }

  function pull(amount) {
    if (cat.struggle(amount)) release("Hisss!");
  }

  // --- the laser pointer and the cursors ---

  function switchLaser(now) {
    if (now >= nextLaser && mouse && !cat.holding && !isBusy()) {
      laserUntil = now + LASER_FOR;
      nextLaser = laserUntil + between(LASER_EVERY);
      cat.nextHunt = now;
    }
    const cursor = now < laserUntil ? "laser" : "paw";
    if (document.documentElement.dataset.cursor !== cursor) document.documentElement.dataset.cursor = cursor;
    dot.hidden = !(tap && now < tap.until);
  }

  // --- bed: the switch that turns all of this off ---

  function settle() {
    awake = false;
    delete document.documentElement.dataset.cursor;
    toys.hidden = true;
    bed.setAttribute("aria-pressed", "true");
    bed.title = "Wake the cat";
  }

  function getUp() {
    toys.hidden = false;
    bed.setAttribute("aria-pressed", "false");
    bed.title = "Put the cat to bed";
    drawnAt = seconds();
    wake();
  }

  bed.setAttribute("aria-label", "Cat asleep, no games");
  bed.addEventListener("click", () => {
    if (awake && cat.state !== "bedtime") {
      remembered.set("asleep");
      release();
      bubble.hidden = true;
      cat.goToBed({ x: width - 38, y: height - 10 });
      wake();
      return;
    }
    remembered.set("awake");
    awake = true;
    cat.now = seconds();
    cat.wakeUp();
    getUp();
  });

  // --- input: every listener is passive, the page gets its events first ---

  addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse") return;
    if (cat.holding) {
      const moved = Math.min(140, Math.hypot(event.movementX, event.movementY));
      pull(moved / SHAKE);
      // The tug shows: the cat gets dragged a little by each pull.
      cat.x += Math.max(-6, Math.min(6, event.movementX * 0.12));
    }
    mouse = { x: event.clientX, y: event.clientY, over: event.target instanceof Element ? event.target : null };
    wake();
  }, { passive: true });

  addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse") return;
    if (cat.holding) pull(YANK);
    else buttonDown = true;
  }, { passive: true });

  addEventListener("pointerup", (event) => {
    buttonDown = false;
    if (event.pointerType === "mouse") return;
    if (!awake || (event.target instanceof Element && event.target.closest("form, a, button")) || isBusy()) return;
    // No cursor on a touch screen: a tap shines the laser there instead. A
    // scroll ends in pointercancel, so it doesn't count as a tap.
    const now = seconds();
    tap = { x: event.clientX, y: event.clientY, until: now + 2.5 };
    dot.style.transform = at(tap.x, tap.y);
    cat.nextHunt = now;
    for (const ball of balls) {
      const dx = ball.x - tap.x;
      if (Math.hypot(dx, ball.y - tap.y) < ball.r + 24) ball.kick((Math.sign(dx) || 1) * 500);
    }
    wake();
  }, { passive: true });

  for (const type of ["pointercancel", "dragend"]) {
    addEventListener(type, () => (buttonDown = false), { passive: true });
  }
  document.documentElement.addEventListener("pointerleave", () => {
    mouse = null;
    buttonDown = false;
  });
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && cat.holding) release();
  });
  document.addEventListener("focusin", wake);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) release();
    else wake();
  });
  addEventListener("resize", () => {
    width = innerWidth;
    height = innerHeight;
    for (const ball of balls) ball.still = false;
    wake();
  }, { passive: true });

  $("link").addEventListener("load", () => {
    room.hidden = false;
    if (awake) getUp();
    else {
      cat.enter("asleep");
      settle();
    }
  });
}

// The page comes first: the cat waits until the browser has nothing to do.
if ("requestIdleCallback" in window) requestIdleCallback(start, { timeout: 2000 });
else setTimeout(start, 200);
