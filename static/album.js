// The slideshow. Slides are layered in .stage and CSS animates .current.

const SECONDS = 5;
const show = document.querySelector("#show");
const play = document.querySelector("#play");

if (show) {
  const stage = show.querySelector(".stage");
  const caption = show.querySelector(".caption");
  const progress = show.querySelector("progress");
  const pause = show.querySelector('[data-show="pause"]');
  const links = [...document.querySelectorAll("#gallery a")];

  const slides = links.map((link, index) => {
    const slide = document.createElement("div");
    // Four ways to drift, so that neighbours don't move alike.
    slide.className = `slide photo-slide drift-${index % 4}`;
    const image = new Image();
    image.alt = link.querySelector("img").alt;
    slide.append(image);
    stage.append(slide);
    return { slide, image, link };
  });
  const title = { slide: stage.querySelector('[data-slide="title"]') };
  const end = { slide: stage.querySelector('[data-slide="end"]') };
  const all = [title, ...slides, end];

  let at = 0;
  let paused = false;
  let timer;
  let turn = 0;

  const load = ({ image, link } = {}) => {
    if (image && !image.src) image.src = link.href;
    return image?.decode().catch(() => {});
  };

  async function go(index) {
    clearTimeout(timer);
    const mine = ++turn;
    at = Math.max(0, Math.min(all.length - 1, index));
    const current = all[at];
    // Hold the previous slide until this one can be shown whole.
    await load(current);
    if (mine !== turn || !show.open) return;
    all.forEach((item) => item.slide.classList.toggle("current", item === current));
    const { day, guard, note } = current.link?.dataset ?? {};
    caption.textContent = day ? `${day}, ${guard}${note ? `: ${note}` : ""}` : "";
    progress.value = at / (all.length - 1);
    load(all[at + 1]);
    if (current === end && !paused) setPaused(true); // The button then plays it again.
    else schedule();
  }

  function schedule() {
    clearTimeout(timer);
    if (!paused && at < all.length - 1) timer = setTimeout(() => go(at + 1), SECONDS * 1000);
  }

  function setPaused(value) {
    paused = value;
    show.classList.toggle("paused", paused);
    pause.textContent = paused ? "Play" : "Pause";
    schedule();
  }

  function open(index) {
    show.showModal();
    setPaused(false);
    go(index);
  }

  const actions = {
    back: () => go(at - 1),
    next: () => go(at + 1),
    pause: () => (paused && at === all.length - 1 ? (setPaused(false), go(0)) : setPaused(!paused)),
    close: () => show.close(),
  };

  play.hidden = false;
  play.addEventListener("click", () => open(0));
  links.forEach((link, index) =>
    link.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      open(index + 1);
      setPaused(true);
    }),
  );
  show.addEventListener("click", (event) => actions[event.target.dataset.show]?.());
  show.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") actions.back();
    if (event.key === "ArrowRight") actions.next();
    if (event.key === " " && !event.target.closest("button")) {
      event.preventDefault();
      actions.pause();
    }
  });
  show.addEventListener("close", () => {
    clearTimeout(timer);
    turn++;
    all.forEach((item) => item.slide.classList.remove("current"));
  });
}
