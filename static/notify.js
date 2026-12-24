// Installing the app and turning on notifications.

const card = document.querySelector("#notify");
const part = (name) => card.querySelector(`[data-notify="${name}"]`);
const show = (name, on = true) => (part(name).hidden = !on);
const query = location.search;

const installed =
  matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const apple =
  /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const canPush = "serviceWorker" in navigator && "PushManager" in window;

let installPrompt;
addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  installPrompt = event;
  card.hidden = false;
  show("install");
});
addEventListener("appinstalled", () => show("install", false));

part("install").addEventListener("click", async () => {
  installPrompt.prompt();
  await installPrompt.userChoice;
  show("install", false);
});

function keyBytes(text) {
  const raw = atob(text.replaceAll("-", "+").replaceAll("_", "/"));
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

async function tell(path, body) {
  const response = await fetch(path + query, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`${path} answered ${response.status}`);
}

// One browser has one subscription for all cats, so which pages use it is noted
// here. Without this, a second cat's page would look as if it were already on.
const noteKey = `notify:${new URLSearchParams(query).get("watch")}`;
function noted(on) {
  try {
    if (on === true) localStorage.setItem(noteKey, "on");
    if (on === false) localStorage.removeItem(noteKey);
    return localStorage.getItem(noteKey) === "on";
  } catch {
    return false;
  }
}

async function turnOn(registration) {
  if ((await Notification.requestPermission()) !== "granted") return;
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(card.dataset.pushKey),
  });
  await tell("/push", subscription.toJSON());
  noted(true);
  const forOwner = card.dataset.owner === "true";
  registration.showNotification("Notifications are on", {
    body: forOwner ? "You'll hear about each check-in." : "You'll hear when it's time for a visit.",
    icon: "/static/icons/192.png",
  });
}

async function turnOff(registration) {
  const subscription = await registration.pushManager.getSubscription();
  if (subscription) await tell("/push/delete", { endpoint: subscription.endpoint });
  noted(false);
}

async function start() {
  if (!canPush) {
    // iPhones only offer notifications to apps on the Home Screen.
    if (apple && !installed) {
      card.hidden = false;
      show("ios");
    }
    return;
  }
  const registration = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;

  async function refresh() {
    const on =
      Notification.permission === "granted" &&
      noted() &&
      Boolean(await registration.pushManager.getSubscription());
    show("denied", Notification.permission === "denied");
    show("on", !on && Notification.permission !== "denied");
    show("off", on);
    card.classList.toggle("on", on);
  }
  for (const [name, action] of [["on", turnOn], ["off", turnOff]]) {
    part(name).addEventListener("click", async () => {
      show("error", false);
      part(name).disabled = true;
      try {
        await action(registration);
      } catch (error) {
        console.error(error);
        show("error");
      }
      part(name).disabled = false;
      refresh();
    });
  }
  await refresh();
  card.hidden = false;
}

start().catch(console.error);
