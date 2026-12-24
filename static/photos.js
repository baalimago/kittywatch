// The photo picker. Photos are shrunk here and uploaded as soon as they are
// picked, so that checking in only has to send their ids.

const MAX_SIDE = 2048;
const MAX_PHOTOS = 30;
const AT_ONCE = 3;

const picker = document.querySelector("#photo-picker");
const inputs = picker.querySelectorAll("input[type=file]"); // The camera and the library.
const tray = picker.querySelector(".photo-tray");
const status = picker.querySelector("[role=status]");
const form = picker.closest("form");
const submit = form.querySelector("button:not([type])");

picker.hidden = false;

const waiting = [];
let running = 0;
let failed = 0;
let submitWhenDone = false;

function report() {
  const left = waiting.length + running;
  if (left) status.textContent = `Uploading ${left} ${left === 1 ? "photo" : "photos"}…`;
  else if (failed) status.textContent = "Some photos couldn't be uploaded. Remove them and try again.";
  else status.textContent = "";
}

async function shrink(file) {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const scale = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.88));
    canvas.width = 0; // Phones are slow to give the memory back otherwise.
    return blob ?? file;
  } catch {
    return file; // Not readable here, such as HEIC in Chrome. The server decides.
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function upload(item, file) {
  const blob = await shrink(file);
  if (!item.isConnected) return;
  const response = await fetch(picker.dataset.upload, { method: "POST", body: blob });
  if (!response.ok) throw new Error(`Upload answered ${response.status}`);
  const { id, thumb } = await response.json();
  item.dataset.photo = id;
  if (!item.isConnected) return discard(item);
  item.querySelector("img").src = thumb;
  const input = document.createElement("input");
  Object.assign(input, { type: "hidden", name: "photo", value: id });
  item.append(input);
}

async function work() {
  while (running < AT_ONCE && waiting.length) {
    const [item, file] = waiting.shift();
    if (!item.isConnected) continue;
    running++;
    upload(item, file)
      .then(() => item.classList.remove("uploading"))
      .catch(() => {
        item.classList.replace("uploading", "failed");
        if (item.isConnected) failed++;
      })
      .finally(() => {
        running--;
        work();
      });
  }
  report();
  if (submitWhenDone && !running && !waiting.length) {
    submitWhenDone = false;
    submit.disabled = false;
    if (!failed) form.requestSubmit();
  }
}

function discard(item) {
  const url = new URL(picker.dataset.upload, location);
  url.pathname += `/${item.dataset.photo}/delete`;
  fetch(url, { method: "POST", headers: { Accept: "application/json" } }).catch(() => {});
}

function add(input) {
  const room = MAX_PHOTOS - tray.children.length;
  for (const file of [...input.files].slice(0, room)) {
    const item = document.createElement("li");
    item.className = "uploading";
    const image = new Image();
    image.alt = "";
    const remove = document.createElement("button");
    Object.assign(remove, { type: "button", className: "quiet", textContent: "Remove" });
    remove.setAttribute("aria-label", "Remove this photo");
    item.append(image, remove);
    tray.append(item);
    waiting.push([item, file]);
  }
  input.value = "";
  work();
}

for (const input of inputs) input.addEventListener("change", () => add(input));

tray.addEventListener("click", (event) => {
  const item = event.target.closest("button")?.closest("li");
  if (!item) return;
  item.remove();
  if (item.classList.contains("failed")) failed--;
  if (item.dataset.photo) discard(item);
  report();
});

form.addEventListener("submit", (event) => {
  if (!running && !waiting.length) return;
  event.preventDefault();
  submitWhenDone = true;
  submit.disabled = true;
});
