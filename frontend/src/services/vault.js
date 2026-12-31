// Interviews kept on this device until they reach the server.
//
// Everything is encrypted with a key made from the device passcode. The key exists
// only in memory while unlocked; neither it, the passcode nor a login is ever stored.
const DB = "maerii-offline";
const STORES = ["meta", "interviews", "files"];
const ITERATIONS = 600000;
const IDLE = 15 * 60 * 1000;
export const MIN_PASSCODE = 8;

let key = null;
let release = null;
let owner = null;
let idle = null;
let queue = Promise.resolve();
const listeners = new Set();

export class DeviceFull extends Error {
  constructor() {
    super(
      "This device is full, so the latest change is not saved. Free some space, then try again.",
    );
    this.name = "DeviceFull";
  }
}

export const isSupported = () =>
  Boolean(
    window.isSecureContext &&
      window.indexedDB &&
      window.crypto?.subtle &&
      navigator.serviceWorker &&
      navigator.locks,
  );
export const isUnlocked = () => key !== null;
export const ownerId = () => owner;
export function onChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
const changed = () => listeners.forEach((listener) => listener());

// ── Storage ────────────────────────────────────────────────────────────────

function open() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB, 1);
    request.onupgradeneeded = () =>
      STORES.forEach((name) =>
        request.result.createObjectStore(name, { keyPath: "id" }),
      );
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
async function transaction(mode, run) {
  const db = await open();
  const readable = (error) =>
    error?.name === "QuotaExceededError"
      ? new DeviceFull()
      : error || new Error("This device could not save the change.");
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORES, mode, { durability: "strict" });
      const result = run((name) => tx.objectStore(name));
      const failed = () => reject(readable(tx.error));
      // Only a completed transaction counts as saved.
      tx.oncomplete = () => resolve(result?.result);
      tx.onerror = failed;
      tx.onabort = failed;
    });
  } catch (error) {
    throw readable(error);
  } finally {
    db.close();
  }
}
const read = (store, id) =>
  transaction("readonly", (s) => (id ? s(store).get(id) : s(store).getAll()));

// ── Encryption ─────────────────────────────────────────────────────────────

const text = new TextEncoder();
async function derive(passcode, salt, iterations) {
  const material = await crypto.subtle.importKey(
    "raw",
    text.encode(passcode.normalize("NFC")),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations },
    material,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}
async function seal(store, id, bytes, secret = key) {
  if (!secret) throw new Error("This device is locked.");
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt(
    // Binding the ID means one record cannot be passed off as another.
    { name: "AES-GCM", iv, additionalData: text.encode(`${store}/${id}`) },
    secret,
    bytes,
  );
  return { id, iv, data };
}
function unseal(store, record, secret = key) {
  if (!secret) throw new Error("This device is locked.");
  return crypto.subtle.decrypt(
    {
      name: "AES-GCM",
      iv: record.iv,
      additionalData: text.encode(`${store}/${record.id}`),
    },
    secret,
    record.data,
  );
}
const sealJson = (store, id, value, secret) =>
  seal(store, id, text.encode(JSON.stringify(value)), secret);
const unsealJson = async (store, record, secret) =>
  JSON.parse(new TextDecoder().decode(await unseal(store, record, secret)));

// ── Unlocking ──────────────────────────────────────────────────────────────

const touch = () => {
  clearTimeout(idle);
  idle = setTimeout(lock, IDLE);
};
// Only one tab may have the store open, so two tabs cannot overwrite each other.
function claim() {
  return new Promise((resolve, reject) =>
    navigator.locks
      .request(DB, { ifAvailable: true }, (held) => {
        if (!held) {
          reject(
            new Error("Offline interviews are already open in another window."),
          );
          return null;
        }
        return new Promise((done) => {
          release = done;
          resolve();
        });
      })
      .catch(reject),
  );
}
function opened(secret, userId) {
  key = secret;
  owner = userId;
  ["pointerdown", "keydown"].forEach((e) => window.addEventListener(e, touch));
  touch();
  changed();
}
export function lock() {
  if (!key) return;
  key = owner = null;
  clearTimeout(idle);
  ["pointerdown", "keydown"].forEach((e) =>
    window.removeEventListener(e, touch),
  );
  release?.();
  release = null;
  changed();
}

// What can be known without the passcode: whose device this is, and how much is waiting.
export async function info() {
  if (!window.indexedDB) return null;
  const meta = await read("meta", "vault");
  if (!meta) return null;
  const count = await transaction("readonly", (s) => s("interviews").count());
  return { user_id: meta.user_id, prepared_at: meta.prepared_at, count };
}
export async function prepare(passcode, kit) {
  if (await info()) throw new Error("This device is already prepared.");
  await claim();
  try {
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const secret = await derive(passcode, salt, ITERATIONS);
    const sealed = await sealJson("meta", "kit", kit, secret);
    const meta = {
      id: "vault",
      user_id: kit.user.user_id,
      salt,
      iterations: ITERATIONS,
      prepared_at: new Date().toISOString(),
    };
    await transaction("readwrite", (s) => {
      s("meta").put(meta);
      s("meta").put(sealed);
    });
    opened(secret, meta.user_id);
  } catch (error) {
    release?.();
    release = null;
    throw error;
  }
}
export async function unlock(passcode) {
  const meta = await read("meta", "vault");
  if (!meta) throw new Error("This device is not prepared.");
  await claim();
  try {
    const secret = await derive(passcode, meta.salt, meta.iterations);
    await unsealJson("meta", await read("meta", "kit"), secret);
    opened(secret, meta.user_id);
  } catch {
    release?.();
    release = null;
    throw new Error("That passcode is not correct.");
  }
}
// Removes everything, including interviews that were never sent.
export async function destroy() {
  lock();
  await transaction("readwrite", (s) => {
    STORES.forEach((name) => s(name).clear());
  });
  changed();
}

// ── Records ────────────────────────────────────────────────────────────────

export const getKit = async () => unsealJson("meta", await read("meta", "kit"));
export async function setKit(kit) {
  const sealed = await sealJson("meta", "kit", kit);
  await transaction("readwrite", (s) => {
    s("meta").put(sealed);
  });
}
export async function list() {
  const found = await Promise.all(
    (await read("interviews")).map((r) => unsealJson("interviews", r)),
  );
  return found.sort((a, b) => b.created_at.localeCompare(a.created_at));
}
export async function get(id) {
  const record = await read("interviews", id);
  return record ? unsealJson("interviews", record) : null;
}
// Changes run one after another, each on the latest stored copy.
function serial(run) {
  if (key) touch(); // sending counts as use
  const result = queue.then(run);
  result.then(changed, () => {});
  queue = result.catch(() => {});
  return result;
}
export const put = (interview) =>
  serial(async () => {
    const sealed = await sealJson("interviews", interview.id, interview);
    await transaction("readwrite", (s) => {
      s("interviews").put(sealed);
    });
    return interview;
  });
// `file` is { id, blob } to add together with the change.
export const update = (id, change, file = null) =>
  serial(async () => {
    const current = await get(id);
    if (!current)
      throw new Error("This interview is no longer on this device.");
    const next = { ...current, ...change(current) };
    const sealed = await sealJson("interviews", id, next);
    const sealedFile =
      file && (await seal("files", file.id, await file.blob.arrayBuffer()));
    const kept = new Set(next.files.map((f) => f.id));
    const dropped = current.files.filter((f) => !kept.has(f.id));
    // The interview and its files change together or not at all.
    await transaction("readwrite", (s) => {
      if (sealedFile) s("files").put(sealedFile);
      dropped.forEach((f) => s("files").delete(f.id));
      s("interviews").put(sealed);
    });
    return next;
  });
export const remove = (id) =>
  serial(async () => {
    const current = await get(id);
    if (!current) return;
    await transaction("readwrite", (s) => {
      current.files.forEach((f) => s("files").delete(f.id));
      s("interviews").delete(id);
    });
  });
// Puts a copy with new IDs in place of the old one. `next.files` keeps the old order.
export const replace = (id, next) =>
  serial(async () => {
    const current = await get(id);
    const files = [];
    for (const [i, file] of next.files.entries())
      files.push(
        await seal(
          "files",
          file.id,
          await (await getFile(current.files[i])).arrayBuffer(),
        ),
      );
    const sealed = await sealJson("interviews", next.id, next);
    await transaction("readwrite", (s) => {
      current.files.forEach((f) => s("files").delete(f.id));
      s("interviews").delete(id);
      files.forEach((f) => s("files").put(f));
      s("interviews").put(sealed);
    });
  });
export async function getFile({ id, type }) {
  const record = await read("files", id);
  if (!record) throw new Error("A file is missing from this device.");
  return new Blob([await unseal("files", record)], { type });
}
export async function hasRoom(bytes) {
  const { quota, usage } = (await navigator.storage?.estimate?.()) || {};
  return !quota || quota - usage > bytes * 1.1 + 1024 * 1024;
}
export async function digest(blob) {
  const hash = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(hash), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

// ── Opening the website without internet ───────────────────────────────────

export async function saveShell() {
  const response = await fetch("/", { cache: "no-cache" });
  const html = await response.clone().text();
  const assets = [...html.matchAll(/["'](\/ui\/assets\/[^"']+)["']/g)].map(
    (m) => m[1],
  );
  if (!response.ok || !assets.length)
    throw new Error("The website could not be saved for offline use.");
  const cache = await caches.open("maerii-shell");
  // The page is replaced last, so it never points to files that are missing.
  await cache.addAll(assets);
  await cache.put("/", response);
  for (const old of await cache.keys()) {
    const { pathname } = new URL(old.url);
    if (pathname !== "/" && !assets.includes(pathname)) await cache.delete(old);
  }
}
export async function installShell() {
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  await saveShell();
  await navigator.serviceWorker.ready;
}
export async function removeShell() {
  for (const worker of (await navigator.serviceWorker?.getRegistrations()) ||
    [])
    await worker.unregister();
  await window.caches?.delete("maerii-shell");
}
