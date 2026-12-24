// A ball of yarn that rolls along the bottom of the window with a loose end.

const GRAVITY = 1500;
const LINKS = 9;
const LINK = 9;

export class Yarn {
  constructor(x, radius) {
    this.r = radius;
    this.x = x;
    this.y = -radius;
    this.vx = 60;
    this.vy = 0;
    this.angle = 0;
    this.still = false;
    this.tail = Array.from({ length: LINKS }, (_, i) => ({ x: x - i * LINK, y: this.y, px: x - i * LINK, py: this.y }));
  }

  kick(dx, dy = -Math.abs(dx) * 0.7) {
    this.vx = Math.max(-1100, Math.min(1100, this.vx + dx));
    this.vy = Math.max(-1000, Math.min(1000, this.vy + dy));
    this.still = false;
  }

  /** Knocked by a pointer that moved by (dx, dy) in the last frame. */
  nudge(pointer, dx, dy, step) {
    if (Math.hypot(pointer.x - this.x, pointer.y - this.y) > this.r + 8 || Math.hypot(dx, dy) < 2) return;
    const push = 0.35 / Math.max(step, 0.008);
    this.kick(dx * push, dy * push - 120);
  }

  tick(step, width, height) {
    const floor = height - this.r;
    if (this.still && Math.abs(this.y - floor) < 1 && this.x <= width - this.r) return;
    this.still = false;
    this.vy += GRAVITY * step;
    this.x += this.vx * step;
    this.y += this.vy * step;
    if (this.x < this.r || this.x > width - this.r) {
      this.x = Math.max(this.r, Math.min(width - this.r, this.x));
      this.vx *= -0.7;
    }
    if (this.y >= floor) {
      this.y = floor;
      this.vy = this.vy > 120 ? this.vy * -0.5 : 0;
      this.vx *= Math.exp(-0.9 * step);
    }
    this.angle += (this.vx * step) / this.r;
    this.pullTail(step, height);
    this.still = this.y === floor && this.vy === 0 && Math.abs(this.vx) < 6;
  }

  pullTail(step, height) {
    for (const p of this.tail) {
      const { x, y } = p;
      p.x += (x - p.px) * 0.9;
      p.y += (y - p.py) * 0.9 + GRAVITY * step * step;
      p.px = x;
      p.py = y;
    }
    for (let pass = 0; pass < 3; pass++) {
      this.tail[0].x = this.x;
      this.tail[0].y = this.y + this.r - 3;
      for (let i = 1; i < LINKS; i++) {
        const a = this.tail[i - 1];
        const b = this.tail[i];
        const gap = Math.hypot(b.x - a.x, b.y - a.y) || 1;
        b.x = a.x + ((b.x - a.x) / gap) * LINK;
        b.y = Math.min(height - 2, a.y + ((b.y - a.y) / gap) * LINK);
      }
    }
  }

  get tailPath() {
    const points = this.tail.map((p) => `${p.x.toFixed(1)} ${p.y.toFixed(1)}`);
    return `M${points.join("L")}`;
  }
}
