// Offline interviews in a real browser. Run `npm run build` first, then `node tests/tekaim.offline.browser.cjs`.
// A switch between the browser and the server really cuts the connection, also during an upload.
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");
const { AxeBuilder } = require("@axe-core/playwright");

const root = path.resolve(__dirname, "../..");
const shots = path.resolve(__dirname, "../test-results");
const backPort = 8768;
const port = 8767;
const url = `http://127.0.0.1:${port}/`;
const direct = `http://127.0.0.1:${backPort}/`;
const password = "browser-test-pass";
const passcode = "forest-path-42";
const photo = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
  "base64",
);

// `line.up` is the connection. `line.lose` ends uploads: "upload" before it
// arrives, "reply" after the server saved it.
const line = { up: true, lose: null };
const sockets = new Set();
const connection = net.createServer((browser) => {
  if (!line.up) return browser.destroy();
  const server = net.connect(backPort, "127.0.0.1");
  let dropReply = false;
  const end = () => (browser.destroy(), server.destroy(), sockets.delete(end));
  sockets.add(end);
  for (const s of [browser, server]) s.on("error", end).on("close", end);
  browser.on("data", (data) => {
    if (line.lose && data.includes("/media?")) {
      // The browser retries by itself, so this lasts until the test ends it.
      if (line.lose === "upload") return end();
      dropReply = true;
    }
    server.write(data);
  });
  server.on("data", (data) => (dropReply ? end() : browser.write(data)));
});

async function main() {
  fs.mkdirSync(shots, { recursive: true });
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "tekaim-offline-"));
  const server = spawn(
    process.env.PYTHON || "python",
    ["-B", "tests/tekaim/browser_server.py", String(backPort), "offline"],
    { cwd: root, stdio: "inherit" },
  );
  await new Promise((r) => connection.listen(port, "127.0.0.1", r));
  const problems = [];
  let context;
  let page;
  async function start() {
    context = await chromium.launchPersistentContext(folder, {
      executablePath: process.env.CHROMIUM_PATH || undefined,
      viewport: { width: 390, height: 844 },
      offline: !line.up,
    });
    page = context.pages()[0] || (await context.newPage());
    watch(page);
    await page.goto(url + "#experts");
  }
  function watch(p) {
    p.setDefaultTimeout(8000);
    p.on("pageerror", (e) => problems.push(e.message));
  }
  async function connect(up) {
    line.up = up;
    if (!up) for (const end of [...sockets]) end();
    await context.setOffline(!up);
  }
  const button = (name, exact = false) =>
    page.getByRole("button", { name, exact });
  const sees = (text) => page.getByText(text).first().waitFor();
  const records = () => fetch(direct + "test/records").then((r) => r.json());
  async function login(username = "coord") {
    await page.getByLabel("Username").fill(username);
    await page.getByLabel("Password").fill(password);
    await button("Log in").click();
  }
  async function unlock(code = passcode) {
    await page.getByLabel("Device passcode").fill(code);
    await button("Unlock").click();
  }
  async function consent() {
    await page
      .getByLabel(/agrees|I agree/)
      .first()
      .check();
    await page.getByLabel("Anyone who uses MAERII", { exact: true }).check();
    await page.getByLabel("Keep me anonymous").check();
    await page.getByLabel("The contributor agreed verbally").check();
    await page
      .getByLabel("Language used to explain consent")
      .selectOption("Odia");
  }
  // Registers someone and opens the questionnaire.
  async function interview(name) {
    await button("New interview").click();
    if (await button("Someone new").count())
      await button("Someone new").click();
    await consent();
    await page.getByLabel("Name (optional)").fill(name);
    await page.getByLabel("Collector or gatherer").check();
    await page.getByLabel("Preferred language").selectOption("Odia");
    await page.getByLabel("State", { exact: true }).selectOption("Odisha");
    await page.getByLabel("District").fill("Sample District");
    await page.getByLabel("Filter materials").fill("flowers");
    await page.getByLabel("Mahua Flowers (dried)").check();
    await button("Save profile").click();
    await button("Start questionnaire").click();
    await page.getByLabel("What do people call it locally?").waitFor();
  }
  async function answer(text) {
    await page.getByLabel("What do people call it locally?").fill(text);
    await sees("Saved on this device");
  }
  const back = () => button("Save and close").click();
  async function check(name) {
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: path.join(shots, name + ".png"),
      fullPage: true,
    });
    const wide = await page.evaluate(() => {
      const main = document.querySelector(".main-content");
      return main.scrollWidth - main.clientWidth;
    });
    assert.ok(wide <= 1, `${name}: page scrolls sideways by ${wide}px`);
    const axe = await new AxeBuilder({ page })
      .include(".main-content")
      .analyze();
    const serious = axe.violations
      .filter((v) => ["serious", "critical"].includes(v.impact))
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(", ")}`);
    assert.deepEqual(serious, [], name);
  }

  try {
    for (let i = 0; ; i++) {
      if (
        await fetch(direct + "api/tekaim/status").then(
          (r) => r.ok,
          () => false,
        )
      )
        break;
      if (i > 60 || server.exitCode !== null)
        throw new Error("Test server did not start");
      await new Promise((r) => setTimeout(r, 250));
    }
    await start();

    // Prepare the device while online.
    await login();
    await button("Offline interviews").click();
    await page.getByLabel("Device passcode", { exact: true }).fill(passcode);
    await page.getByLabel("Device passcode again").fill(passcode);
    await button("Prepare this device").click();
    await sees("only for your own device");
    await page.getByLabel(/This is my own device/).check();
    await check("offline-prepare");
    await button("Prepare this device").click();
    await button("New interview").waitFor();

    // Record without a connection.
    await connect(false);
    assert.equal(
      await page.evaluate(() =>
        fetch("/api/tekaim/status").then(
          () => "reached",
          () => "blocked",
        ),
      ),
      "blocked",
    );
    await interview("Offline Person");
    await answer("Sample Mahula");
    await button("Photos and files").click();
    await page
      .getByLabel("File", { exact: true })
      .setInputFiles({ name: "a.png", mimeType: "image/png", buffer: photo });
    await page.getByLabel("Collecting", { exact: true }).check();
    await page.getByLabel(/Everyone who can be seen/).check();
    await button("Add file").click();
    await page.locator(".tk-list img, .main-content li img").first().waitFor();

    // Nothing readable is stored, and no list or answer is cached.
    const stored = await page.evaluate(async () => {
      const db = await new Promise((r) => {
        const o = indexedDB.open("maerii-offline");
        o.onsuccess = () => r(o.result);
      });
      const all = (name) =>
        new Promise((r) => {
          const q = db.transaction(name).objectStore(name).getAll();
          q.onsuccess = () => r(q.result);
        });
      let text = "";
      const read = (value) => {
        if (value instanceof ArrayBuffer || ArrayBuffer.isView(value))
          text += new TextDecoder("latin1").decode(value);
        else if (value && typeof value === "object")
          Object.values(value).forEach(read);
        else text += String(value);
      };
      for (const name of db.objectStoreNames) read(await all(name));
      db.close();
      const cached = [];
      for (const name of await caches.keys())
        for (const r of await (await caches.open(name)).keys())
          cached.push(new URL(r.url).pathname);
      return {
        text: text + JSON.stringify({ ...localStorage, ...sessionStorage }),
        cached,
      };
    });
    for (const secret of [
      "Offline Person",
      "Sample Mahula",
      passcode,
      password,
    ])
      assert.ok(!stored.text.includes(secret), secret + " is readable");
    assert.ok(
      stored.cached.every((p) => p === "/" || p.startsWith("/ui/assets/")),
      stored.cached.join(),
    );

    // Close the browser completely and open it again, still without a connection.
    await context.close();
    await start();
    await sees("You are working without a connection");
    // From here on this device has little space left. Chromium remembers the space
    // for a while, so it is set before anything is written.
    const origin = url.slice(0, -1);
    const tools = await context.newCDPSession(page);
    const { usage } = await tools.send("Storage.getUsageAndQuota", { origin });
    await tools.send("Storage.overrideQuotaForOrigin", {
      origin,
      quotaSize: usage + 1.5e6,
    });
    await sees("1 interview is stored only on this device");
    await unlock("wrong passcode");
    await sees("That passcode is not correct");
    await unlock();
    await sees("Offline Person");
    await sees("waiting to send");
    await check("offline-list");
    await button("Open", true).click();
    assert.equal(
      await page.getByLabel("What do people call it locally?").inputValue(),
      "Sample Mahula",
    );
    await back();
    assert.equal((await records()).profiles, 0);

    // Reconnect twice: the first time the upload breaks, the second time its reply is lost.
    line.lose = "upload";
    await connect(true);
    await sees("There is no connection to MAERII");
    line.lose = "reply";
    await button("Send now").click();
    await page
      .getByText("There is no connection to MAERII")
      .waitFor({ state: "detached" });
    await sees("There is no connection to MAERII");
    assert.equal((await records()).media, 1);
    line.lose = null;
    await button("Send now").click();
    await sees("1 interview sent and removed from this device");
    await sees("Nothing is stored on this device");
    await button("Offline interviews", true).waitFor(); // the count is gone
    let now = await records();
    assert.equal(now.profiles, 1);
    assert.equal(now.media, 1);
    assert.equal(now.contributions.length, 1);
    assert.equal(now.contributions[0].status, "draft");
    assert.equal(now.contributions[0].answers.local_names, "Sample Mahula");

    // The same draft is changed offline here, and online somewhere else.
    await button("Experts", true).click();
    await button(/Unnamed|Offline Person/)
      .first()
      .click();
    await button("Take offline").click();
    await sees("Ready to use without internet");
    const other = await context.newPage();
    watch(other);
    await other.goto(url + "#experts");
    await other
      .getByRole("button", { name: /Unnamed|Offline Person/ })
      .first()
      .click();
    await other.getByRole("button", { name: "Continue" }).first().click();
    await other.getByLabel("What do people call it locally?").fill("Theirs");
    await other.getByText("All answers saved").waitFor();
    // A second window cannot open the store at the same time.
    await other.getByRole("button", { name: /Offline interviews/ }).click();
    await other.getByLabel("Device passcode").fill(passcode);
    await other.getByRole("button", { name: "Unlock" }).click();
    await other.getByText("already open in another window").waitFor();
    await other.close();
    await button(/Offline interviews/).click();
    await button("Open", true).click();
    await answer("Mine");
    await back();
    await sees("Both versions are still there");
    await sees("Theirs");
    await check("offline-conflict");
    await button(/Keep both/).click();
    await button("Send now").click();
    await sees("1 interview sent");
    now = await records();
    assert.deepEqual(
      now.contributions.map((c) => c.answers.local_names).sort(),
      ["Mine", "Theirs"],
    );

    // Consent is withdrawn while another device holds the draft.
    await button("Experts", true).click();
    await button(/Unnamed|Offline Person/)
      .first()
      .click();
    await button("Take offline").first().click();
    await sees("Ready to use without internet");
    await page.evaluate(async () => {
      const { profiles } = await (await fetch("/api/tekaim/profiles")).json();
      await fetch(`/api/tekaim/profiles/${profiles[0].profile_id}/withdraw`, {
        method: "POST",
      });
    });
    await button(/Offline interviews/).click();
    await button("Open", true).click();
    await answer("After withdrawal");
    await back();
    await sees(/withdrawn/);
    assert.ok(!JSON.stringify(await records()).includes("After withdrawal"));
    await button("Delete from device").click();
    await button("Yes, delete it").click();
    await sees("Nothing is stored on this device");

    // The login ends and the consent text changes while the device is away.
    await connect(false);
    await interview("Second Person");
    await answer("Second name");
    await context.clearCookies();
    await fetch(direct + "test/rules?consent=draft-next&questionnaire=2", {
      method: "POST",
    });
    await connect(true);
    await back();
    await sees("Please log in again");
    await button("Log in").click();
    await login();
    await sees("The consent wording has changed");
    assert.equal((await records()).profiles, 1);
    await button("Read the new consent wording").click();
    await consent();
    await button("Save consent").click();
    await sees("The questions have changed");
    await button("Continue with the new questions").click();
    await button("Send now").click();
    await sees("1 interview sent");
    assert.equal((await records()).profiles, 2);

    // A full device never says "saved".
    await connect(false);
    await interview("Third Person");
    await answer("Kept");
    await button("Photos and files").click();
    await page.getByLabel("File", { exact: true }).setInputFiles({
      name: "b.png",
      mimeType: "image/png",
      buffer: Buffer.concat([photo, Buffer.alloc(3e6)]),
    });
    await page.getByLabel("Collecting", { exact: true }).check();
    await page.getByLabel(/Everyone who can be seen/).check();
    await button("Add file").click();
    await sees("This device is full");
    await button("The material").click();
    // Browsers let very small writes pass a quota, so the error itself is forced here.
    await page.evaluate(() => {
      const { put } = IDBObjectStore.prototype;
      window.makeRoom = () => (IDBObjectStore.prototype.put = put);
      IDBObjectStore.prototype.put = () => {
        throw new DOMException("full", "QuotaExceededError");
      };
    });
    await page.getByLabel("What do people call it locally?").fill("Too long");
    await sees("This device is full");
    assert.equal(await page.getByText("Saved on this device").count(), 0);
    await page.evaluate(() => window.makeRoom());
    await button("Try saving again").click();
    await sees("Saved on this device");
    await back();

    // Logging out warns, and the next person cannot open the interviews.
    await page.clock.setSystemTime(Date.now() + 8 * 24 * 60 * 60 * 1000);
    await button("Lock").click();
    await unlock();
    await sees("more than 7 days");
    line.up = true; // online for the website, but nothing is sent yet
    await context.setOffline(false);
    await sees(/sent and removed|Nothing is stored/);
    await connect(false);
    await interview("Fourth Person");
    await answer("Locked away");
    await back();
    await context.route("**/api/tekaim/profiles", (r) => r.abort());
    await connect(true);
    await sees("There is no connection to MAERII");
    await button("Log out").click();
    await sees("1 interview is stored only on this device");
    await button("Log out anyway").click();
    await login("coord2");
    await button("Offline interviews").click();
    await sees("prepared by another account");
    assert.equal(await button("Unlock").count(), 0);
    await check("offline-other-user");
    await context.unroute("**/api/tekaim/profiles");
    await button("Log out").click();
    await login();
    await button(/Offline interviews/).click();
    await unlock();
    await sees("1 interview sent");
    assert.equal((await records()).profiles, 4);
    assert.ok(
      (await records()).contributions.every((c) => c.status === "draft"),
    );

    // Switched off by MAERII: nothing new can be recorded.
    const allow = (value) =>
      fetch(direct + "test/rules?offline=" + value, { method: "POST" });
    await allow(false);
    await page.reload();
    await button("Offline interviews").click();
    await unlock();
    await sees("Offline interviews are switched off");
    assert.equal(await button("New interview").count(), 0);
    await allow(true);
    await page.reload();
    await button("Offline interviews").click();
    await unlock();

    // Removing offline use leaves nothing behind.
    await button("Stop using this device").click();
    await button("Remove offline use").click();
    await button("Prepare this device").waitFor();
    assert.deepEqual(
      await page.evaluate(async () => [
        (await caches.keys()).length,
        (await navigator.serviceWorker.getRegistrations()).length,
      ]),
      [0, 0],
    );
    assert.deepEqual(problems, []);
    console.log("offline checks: ok");
  } catch (error) {
    await page
      ?.screenshot({
        path: path.join(shots, "offline-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
    console.log(problems);
    throw error;
  } finally {
    await context?.close();
    connection.close();
    for (const end of [...sockets]) end();
    server.kill();
    fs.rmSync(folder, { recursive: true, force: true });
  }
}
main().then(
  () => process.exit(0),
  (e) => {
    console.error(e);
    process.exit(1);
  },
);
