// What the cat is thinking. No DOM in here: play.js feeds it the world each
// frame and draws the result. Positions are viewport pixels, and (x, y) is the
// ground between the cat's feet. Times are in seconds.

export const RULES = {
  firstHunt: 6, // peace after a page loads
  truce: [25, 45], // peace after the cursor has been stolen
  breather: [6, 11], // peace after too many misses
  misses: 4,
  pounceFrom: 150, // how close the cat sneaks before it pounces
  reach: 40, // a pounce that lands this close catches the cursor
  wiggle: 0.55, // the warning before a pounce
  leap: 0.36,
  boredAfter: 8, // the cat always gives the cursor back by then
  grip: 0.13, // how fast it recovers its grip, per second
};

const PAWS = 40; // from the middle of the cat to its front paws

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

export class Cat {
  constructor({ x = 0, y = 0, now = 0, random = Math.random } = {}) {
    Object.assign(this, { x, y, now, random });
    this.dir = 1;
    this.lift = 0;
    this.ground = y;
    this.misses = 0;
    this.freedom = 0; // 0 to 1: how far the cursor has wriggled loose
    this.nextHunt = now + RULES.firstHunt;
    this.enter("rest", 1.5);
  }

  /** Nothing to draw until the cat gets its next idea, at `until`. */
  get still() {
    return this.state === "rest" || this.state === "asleep";
  }
  get holding() {
    return this.state === "hold";
  }
  get paws() {
    return { x: this.x + this.dir * PAWS, y: this.y - 12 };
  }

  /**
   * world: { width, height, busy, target, yarn }
   *   busy    someone is filling something in, so no hunting
   *   target  { x, y, solid } to chase, or null. Only a solid one can be stolen
   *   yarn    balls to bat at, with x and kick(dx)
   * Returns what happened, if anything: "caught", "slipped", "missed" or "bored".
   */
  tick(now, world) {
    const step = Math.min(0.05, Math.max(0, now - this.now));
    this.now = now;
    this.x = clamp(this.x, 0, world.width);
    this.ground = this.floor(world);
    this.y = clamp(this.y, 40, this.ground);
    return this[this.state](step, world);
  }

  /** The person pulls. Returns true when that sets the cursor free. */
  struggle(amount) {
    if (!this.holding) return false;
    this.freedom += amount;
    if (this.freedom < 1) return false;
    this.letGo();
    return true;
  }

  letGo() {
    if (!this.holding) return;
    this.nextHunt = this.now + this.between(RULES.truce);
    this.freedom = 0;
    this.flee();
  }

  /** The hunt is off for now, for example because someone started to type. */
  callOff() {
    if (["stalk", "wiggle", "leap", "land"].includes(this.state)) {
      this.lift = 0;
      this.enter("rest", 0.4);
    }
  }

  goToBed(bed) {
    this.letGo();
    this.lift = 0;
    this.goal = bed;
    this.enter("bedtime");
  }

  wakeUp() {
    this.nextHunt = this.now + RULES.firstHunt;
    this.enter("rest", 0.8);
  }

  // --- states, one method each ---

  rest(step, world) {
    if (world.target && !world.busy && this.now >= this.nextHunt) return this.enter("stalk");
    const onFloor = this.y > this.floor(world) - 4;
    // Never sit on top of a form that someone is filling in.
    if (this.now < this.until && (onFloor || !world.busy)) return;
    this.pose = "sit";
    const roll = this.random();
    if (world.busy) {
      // Out of the way: half hidden behind the nearest side of the window.
      const side = this.x < world.width / 2 ? 0 : world.width;
      if (this.x === side && onFloor) this.until = this.now + 3;
      else this.stroll(side, this.floor(world), 380);
    } else if (!onFloor || roll < 0.2) this.stroll(this.random() * world.width, this.floor(world), 150);
    else if (roll < 0.45) {
      this.pose = roll < 0.35 ? "groom" : "sit";
      this.until = this.now + this.between([3, 7]);
    } else if (roll < 0.75 && world.yarn.length) {
      this.prey = world.yarn[Math.floor(this.random() * world.yarn.length)];
      this.enter("bat", 5);
    } else {
      // Zoomies.
      this.stroll(this.random() * world.width, world.height * (0.3 + this.random() * 0.6), 520);
    }
  }

  walk(step) {
    if (this.moveTo(this.goal, this.pace, step)) this.enter("rest", this.between([0.6, 4]));
  }

  bat(step, world) {
    const ball = this.prey;
    const side = Math.sign(ball.x - this.x) || 1;
    const there = this.moveTo({ x: ball.x - side * PAWS, y: this.floor(world) }, 330, step);
    if (there) {
      this.dir = side;
      ball.kick(side * (250 + this.random() * 450));
    }
    if (there || world.busy || this.now > this.until) this.enter("rest", 0.7);
  }

  stalk(step, world) {
    const { target } = world;
    if (!target || world.busy) return this.enter("rest", 1);
    const gap = Math.hypot(target.x - this.x, target.y - this.y);
    if (gap < RULES.pounceFrom) {
      this.face(target.x);
      return this.enter("wiggle", target.solid ? RULES.wiggle : RULES.wiggle / 2);
    }
    this.moveTo(target, clamp(gap * 1.8, 190, 560) * (target.solid ? 1 : 1.4), step);
  }

  wiggle(step, world) {
    const { target } = world;
    if (!target || world.busy) return this.enter("rest", 1);
    this.face(target.x);
    if (this.now < this.until) return;
    if (Math.hypot(target.x - this.x, target.y - this.y) > RULES.pounceFrom * 1.8) return this.enter("stalk");
    // The jump is aimed here and never corrected, which is how you dodge it.
    this.from = { x: this.x, y: this.y };
    this.goal = {
      x: target.x - this.dir * PAWS,
      y: clamp(target.y + 12, 40, this.floor(world)),
    };
    this.enter("leap", RULES.leap);
  }

  leap(step, world) {
    const done = clamp(1 - (this.until - this.now) / RULES.leap, 0, 1);
    this.x = this.from.x + (this.goal.x - this.from.x) * done;
    this.y = this.from.y + (this.goal.y - this.from.y) * done;
    this.lift = Math.sin(done * Math.PI) * 38;
    if (done < 1) return;
    this.lift = 0;
    const { target } = world;
    const hit = target && !world.busy
      && Math.hypot(target.x - this.paws.x, target.y - this.paws.y) < RULES.reach;
    if (hit && target.solid) {
      this.misses = 0;
      this.freedom = 0;
      this.enter("hold", RULES.boredAfter);
      return "caught";
    }
    if (!hit && ++this.misses >= RULES.misses) {
      this.misses = 0;
      this.nextHunt = this.now + this.between(RULES.breather);
    }
    this.enter("land", hit ? 0.7 : 0.3);
    return hit ? "slipped" : "missed";
  }

  land(step) {
    if (this.now < this.until) return;
    this.enter(this.now < this.nextHunt ? "rest" : "stalk", 1.5);
  }

  hold(step) {
    this.freedom = Math.max(0, this.freedom - RULES.grip * step);
    if (this.now < this.until) return;
    this.letGo();
    return "bored";
  }

  bedtime(step) {
    if (this.moveTo(this.goal, 480, step)) this.enter("asleep");
  }

  asleep() {}

  // --- helpers ---

  enter(state, seconds = 0) {
    this.state = state;
    this.until = this.now + seconds;
    this.pose = {
      rest: "sit", walk: "walk", bat: "run", stalk: "run", wiggle: "crouch", leap: "leap",
      land: "crouch", hold: "hold", bedtime: "run", asleep: "sleep",
    }[state];
  }

  stroll(x, y, pace) {
    this.goal = { x, y };
    this.pace = pace;
    this.enter("walk");
    if (pace > 300) this.pose = "run";
  }

  flee() {
    // All the way down, so that it never sulks on top of something you need.
    this.stroll(this.x - this.dir * 280, this.ground, 620);
  }

  moveTo(goal, pace, step) {
    const dx = goal.x - this.x;
    const dy = goal.y - this.y;
    const gap = Math.hypot(dx, dy);
    const stride = pace * step;
    if (gap <= stride + 0.5) {
      this.x = goal.x;
      this.y = goal.y;
      return true;
    }
    this.face(goal.x);
    this.x += (dx / gap) * stride;
    this.y += (dy / gap) * stride;
    return false;
  }

  face(x) {
    // The dead zone stops it from flipping back and forth right on top of you.
    if (Math.abs(x - this.x) > 12) this.dir = Math.sign(x - this.x);
  }

  floor(world) {
    return world.height - 4;
  }

  between([low, high]) {
    return low + this.random() * (high - low);
  }
}
