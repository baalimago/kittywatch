// The promises the cat makes. Run with: node --test tests/cat.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { Cat, RULES } from "../static/play/cat.js";

const world = (changes) => ({ width: 1200, height: 800, busy: false, yarn: [], target: null, ...changes });
const mouse = { x: 600, y: 300, solid: true };

/** Runs the cat at 60 frames a second and returns what happened, with times. */
function play(cat, seconds, scene) {
  const events = [];
  const end = cat.now + seconds;
  while (cat.now < end) {
    const event = cat.tick(cat.now + 1 / 60, typeof scene === "function" ? scene(cat) : scene);
    if (event) events.push([event, cat.now]);
  }
  return events;
}

const newCat = () => new Cat({ x: 100, y: 796 });

function catchingCat() {
  const cat = newCat();
  while (!cat.holding && cat.now < 30) cat.tick(cat.now + 1 / 60, world({ target: mouse }));
  assert.ok(cat.holding);
  return cat;
}

test("catches a pointer that stays put, but not in the first seconds", () => {
  const [[event, when]] = play(newCat(), 20, world({ target: mouse }));
  assert.equal(event, "caught");
  assert.ok(when > RULES.firstHunt);
});

test("never hunts while someone is busy", () => {
  assert.deepEqual(play(newCat(), 120, world({ target: mouse, busy: true })), []);
});

test("gets out of the way of a form", () => {
  const cat = new Cat({ x: 500, y: 400 });
  play(cat, 10, world({ target: mouse, busy: true }));
  assert.deepEqual([cat.x, cat.pose], [0, "sit"]);
});

test("misses a pointer that jumps away during the pounce", () => {
  const dodge = (cat) => world({ target: cat.state === "leap" ? { ...mouse, x: 900 } : mouse });
  const events = play(newCat(), 15, dodge).map(([event]) => event);
  assert.ok(events.includes("missed") && !events.includes("caught"));
});

test("can't steal the laser", () => {
  const events = play(newCat(), 30, world({ target: { ...mouse, solid: false } })).map(([event]) => event);
  assert.ok(events.includes("slipped") && !events.includes("caught"));
});

test("always gives the cursor back, and then leaves it alone for a while", () => {
  const cat = catchingCat();
  const start = cat.now;
  const [[event, when]] = play(cat, RULES.boredAfter + 1, world({ target: mouse }));
  assert.equal(event, "bored");
  assert.ok(when - start <= RULES.boredAfter + 0.1);
  assert.deepEqual(play(cat, RULES.truce[0] - 2, world({ target: mouse })), []);
});

test("lets go when the person pulls hard enough", () => {
  const cat = catchingCat();
  assert.equal(cat.struggle(0.6), false);
  assert.equal(cat.struggle(0.6), true);
  assert.equal(cat.holding, false);
});
