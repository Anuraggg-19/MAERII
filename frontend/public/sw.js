// Opens the website without internet. It is registered only on devices prepared
// for offline interviews. It never touches /api, so no answers or lists are cached.
const SHELL = "maerii-shell";
const WAIT = 4000;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) =>
  event.waitUntil(self.clients.claim()),
);

async function page(request) {
  const saved = () => caches.match("/", { cacheName: SHELL });
  const online = fetch(request);
  online.catch(() => {});
  try {
    // A connection that hangs is treated like no connection.
    const slow = new Promise((resolve) => setTimeout(resolve, WAIT));
    const first = await Promise.race([online, slow]);
    if (first && first.status < 500) return first;
    return (await saved()) || first || online;
  } catch (error) {
    const page = await saved();
    if (page) return page;
    throw error;
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (request.mode === "navigate" && url.pathname === "/")
    event.respondWith(page(request));
  else if (url.pathname.startsWith("/ui/assets/"))
    // File names change with every release, so a saved one is never outdated.
    event.respondWith(
      caches
        .match(request, { cacheName: SHELL })
        .then((saved) => saved || fetch(request)),
    );
});
