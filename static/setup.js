// The owner's setup form: adding and removing rows.

const zones = document.querySelector("#timezones");
zones.append(...(Intl.supportedValuesOf?.("timeZone") ?? []).map((zone) => new Option("", zone)));

function showWhen(row) {
  const repeats = row.querySelector("[data-repeats]");
  if (!repeats) return;
  for (const part of row.querySelectorAll("[data-when]")) {
    part.hidden = part.dataset.when !== repeats.value;
  }
}

let added = 0;
for (const button of document.querySelectorAll("[data-add-row]")) {
  const kind = button.dataset.addRow;
  const rows = document.querySelector(`[data-rows="${kind}"]`);
  const template = document.querySelector(`[data-template="${kind}"]`);
  button.hidden = false;
  button.addEventListener("click", () => {
    const holder = document.createElement("template");
    holder.innerHTML = template.innerHTML.replaceAll("NEW", `new${++added}`);
    const row = holder.content.firstElementChild;
    rows.append(row);
    showWhen(row);
    row.querySelector("input:not([type=hidden])").focus();
  });
}

document.querySelectorAll(".row").forEach(showWhen);
document.addEventListener("change", (event) => {
  if (event.target.matches("[data-repeats]")) showWhen(event.target.closest(".row"));
});
document.addEventListener("click", (event) => {
  if (event.target.matches("[data-remove-row]")) event.target.closest(".row").remove();
});

// Pinning the home. Rounded here already, so the exact spot never leaves the device.
const home = document.querySelector("#home");
const findHome = document.querySelector("#find-home");
const homeStatus = document.querySelector("#home-status");
findHome.hidden = !navigator.geolocation;
findHome.addEventListener("click", () => {
  const say = (text) => {
    homeStatus.textContent = text;
    homeStatus.hidden = false;
  };
  findHome.disabled = true;
  say("Looking for you…");
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      findHome.disabled = false;
      if (coords.accuracy > 200) {
        const off = coords.accuracy < 1000 ? `${Math.round(coords.accuracy)} metres` : `${Math.round(coords.accuracy / 1000)} km`;
        say(`This device could be off by ${off}. Try on your phone, or copy the numbers from a map app.`);
        return;
      }
      home.value = `${coords.latitude.toFixed(3)}, ${coords.longitude.toFixed(3)}`;
      say("Found you. Press Save at the bottom to keep it.");
    },
    (error) => {
      findHome.disabled = false;
      say(error.code === error.PERMISSION_DENIED
        ? "Location is blocked for this site. Allow it in your settings, or copy the numbers from a map app."
        : "Couldn't find you. Try again, or copy the numbers from a map app.");
    },
    { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 },
  );
});
