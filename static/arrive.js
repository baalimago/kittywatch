// Thanks the guard when they get close to the cat's home. Browsers only share a
// position while the page is showing, so this runs then and when it's reopened.
(() => {
  const card = document.querySelector("#arrive");
  const thanks = document.querySelector("#thanks");
  if (!navigator.geolocation) return;

  const THANK_AGAIN = 4 * 60 * 60 * 1000; // long enough for one visit
  const TOO_ROUGH = 500; // metres
  const ASK_EVERY = 10000;
  const token = new URLSearchParams(location.search).get("watch");
  const show = (name, on = true) => (card.querySelector(`[data-arrive="${name}"]`).hidden = !on);

  function remember(key, value) {
    try {
      if (value === null) localStorage.removeItem(`${key}:${token}`);
      else if (value !== undefined) localStorage.setItem(`${key}:${token}`, value);
      return localStorage.getItem(`${key}:${token}`);
    } catch {
      return null; // Storage is blocked: the guard turns it on each time.
    }
  }

  let on = remember("arrive") === "on";
  let thankedAt = Number(remember("thanked"));
  let watcher = null;
  let latest = null; // a position that hasn't been checked yet
  let timer = null;
  let lastAsked = 0;
  const justThanked = () => Date.now() - thankedAt < THANK_AGAIN;

  function refresh() {
    show("ask", !on);
    show("on", !on);
    show("off", on);
    show("watching", on && !justThanked());
    show("thanked", on && justThanked());
    if (!on || justThanked()) show("rough", false);
  }

  function stop() {
    if (watcher !== null) navigator.geolocation.clearWatch(watcher);
    watcher = null;
    clearTimeout(timer);
    timer = latest = null;
  }

  function start() {
    if (on && watcher === null && !justThanked()) {
      watcher = navigator.geolocation.watchPosition(moved, failed, {
        enableHighAccuracy: true,
        maximumAge: 10000,
      });
    }
    refresh();
  }

  function turnOff() {
    on = false;
    remember("arrive", null);
    stop();
    refresh();
  }

  function failed(error) {
    // Anything else, such as no GPS signal in a stairwell, can still sort itself out.
    if (error.code !== error.PERMISSION_DENIED) return;
    turnOff();
    show("ask", false);
    show("on", false);
    show("denied");
  }

  function moved({ coords }) {
    show("rough", coords.accuracy > TOO_ROUGH);
    if (coords.accuracy > TOO_ROUGH) return;
    latest = { lat: coords.latitude, lng: coords.longitude };
    askSoon();
  }

  // A phone that lies still reports nothing new, so the last position is always
  // checked in the end, even when it came too soon after the one before it.
  function askSoon() {
    timer ??= setTimeout(ask, Math.max(0, lastAsked + ASK_EVERY - Date.now()));
  }

  async function ask() {
    const position = latest;
    latest = null;
    lastAsked = Date.now();
    try {
      const response = await fetch(`/arrival${location.search}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(position),
      });
      if (response.ok && (await response.json()).near && watcher !== null) arrived();
    } catch (error) {
      console.error(error); // Offline: try the same position again.
      latest ??= position;
    }
    timer = null;
    if (latest && watcher !== null) askSoon();
  }

  async function arrived() {
    if (justThanked()) return;
    thankedAt = Date.now();
    remember("thanked", thankedAt);
    stop();
    refresh();
    if (!thanks.open) thanks.showModal();
    // Only for those who turned on notifications for this cat, see notify.js.
    if (remember("notify") !== "on" || Notification.permission !== "granted") return;
    const registration = await navigator.serviceWorker.getRegistration();
    registration?.showNotification("Wow, thank you! You're the best", {
      body: `${card.dataset.cat} knows you're here.`,
      icon: "/static/icons/192.png",
      data: { url: location.pathname + location.search },
      tag: "arrived",
    });
  }

  card.querySelector('[data-arrive="on"]').addEventListener("click", () => {
    on = true;
    remember("arrive", "on");
    start();
  });
  card.querySelector('[data-arrive="off"]').addEventListener("click", turnOff);
  // An installed app is often brought back without loading again.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") start();
  });

  card.hidden = false;
  start();
})();
