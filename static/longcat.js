// The cat in the header keeps its eyes on the pointer, or on the last touch.

const eyes = document.querySelector(".longcat-head .eyes");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const FAR = 70; // Pixels away at which the eyes are turned all the way.

let target = null;
let frame = 0;

function look() {
  frame = 0;
  let x = 0;
  let y = 0;
  if (target && !calm.matches) {
    const box = eyes.getBoundingClientRect();
    const dx = target.x - (box.left + box.width / 2);
    const dy = target.y - (box.top + box.height / 2);
    const reach = Math.max(FAR, Math.hypot(dx, dy));
    x = dx / reach;
    y = dy / reach;
  }
  eyes.style.setProperty("--look-x", x.toFixed(3));
  eyes.style.setProperty("--look-y", y.toFixed(3));
}

function watch(point) {
  target = point;
  frame ||= requestAnimationFrame(look);
}

const follow = (event) => watch({ x: event.clientX, y: event.clientY });
addEventListener("pointermove", follow, { passive: true });
addEventListener("pointerdown", follow, { passive: true });
// Look straight ahead again when the mouse leaves the page.
document.documentElement.addEventListener("pointerleave", (event) => {
  if (event.pointerType === "mouse") watch(null);
});
