// Shows notifications. It caches nothing, so that no photo or page of a cat is
// left behind in a cache that outlives the visit.

addEventListener("install", () => skipWaiting());
addEventListener("activate", (event) => event.waitUntil(clients.claim()));

addEventListener("push", (event) => {
  const { title, body, url } = event.data.json();
  event.waitUntil(
    registration.showNotification(title, {
      body,
      icon: "/static/icons/192.png",
      data: { url },
      // A late reminder replaces the first one instead of piling up.
      tag: title,
    }),
  );
});

addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url ?? "/", location.origin).href;
  event.waitUntil(
    clients.matchAll({ type: "window" }).then(async (windows) => {
      const open = windows.find((client) => client.url.split("#")[0] === url);
      return open ? open.focus() : clients.openWindow(url);
    }),
  );
});
