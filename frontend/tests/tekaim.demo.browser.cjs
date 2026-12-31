// Follows docs/TEKAIM_DEMO.md in a real browser. Run `npm run build` first, then `node tests/tekaim.demo.browser.cjs`.
// PYTHON selects the interpreter; CHROMIUM_PATH selects an installed browser.
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { AxeBuilder } = require("@axe-core/playwright");

const root = path.resolve(__dirname, "../..");
const shots = path.resolve(__dirname, "../test-results");
const port = 8766;
const url = `http://127.0.0.1:${port}/`;
const password = "browser-test-pass";

async function main() {
  fs.mkdirSync(shots, { recursive: true });
  const server = spawn(
    process.env.PYTHON || "python",
    ["-B", "tests/tekaim/browser_server.py", String(port), "demo"],
    { cwd: root, stdio: "inherit" },
  );
  let browser;
  try {
    for (let i = 0; ; i++) {
      if (
        await fetch(url + "api/tekaim/status").then(
          (r) => r.ok,
          () => false,
        )
      )
        break;
      if (i > 60 || server.exitCode !== null)
        throw new Error("Test server did not start");
      await new Promise((r) => setTimeout(r, 250));
    }
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM_PATH || undefined,
    });
    const problems = [];
    async function open(viewport = { width: 1280, height: 900 }) {
      const context = await browser.newContext({ viewport });
      const page = await context.newPage();
      page.setDefaultTimeout(8000);
      page.on("pageerror", (e) => problems.push(e.message));
      await page.goto(url + "#experts");
      return page;
    }
    async function login(page, username, secret = password) {
      await page.getByLabel("Username").fill(username);
      await page.getByLabel("Password").fill(secret);
      await page.getByRole("button", { name: "Log in" }).click();
    }
    async function check(page, name, area = ".main-content") {
      // Judge resting colours, not a hover or a fade in progress.
      await page.mouse.move(0, 0);
      await page.evaluate(() =>
        Promise.all(
          document.getAnimations().map((a) => a.finished.catch(() => {})),
        ),
      );
      await page.screenshot({
        path: path.join(shots, name + ".png"),
        fullPage: true,
      });
      const wide = await page.evaluate(() => {
        const main = document.querySelector(".main-content");
        return main.scrollWidth - main.clientWidth;
      });
      assert.ok(wide <= 1, `${name}: page scrolls sideways by ${wide}px`);
      const axe = await new AxeBuilder({ page }).include(area).analyze();
      const serious = axe.violations
        .filter((v) => ["serious", "critical"].includes(v.impact))
        .map(
          (v) =>
            `${v.id}: ${v.nodes.map((n) => n.target + " " + (n.any[0]?.message || "")).join("; ")}`,
        );
      assert.deepEqual(serious, [], name + " accessibility");
    }

    async function ask(page) {
      await page.goto(url);
      await page
        .getByRole("button", { name: /Mahua Flowers/ })
        .first()
        .click();
      await page
        .getByRole("button", { name: /traditional methods used by tribal/ })
        .click();
      await page.getByText("Everything below is in the source").waitFor();
    }
    const card = (page, title) =>
      page.locator(".tk-ask section").filter({
        has: page.getByRole("heading", { name: title, exact: true }),
      });

    // Before: two different drying methods, and storage known only from published sources.
    const visitor = await open();
    await ask(visitor);
    await visitor.getByText("This answer includes 2 made-up").waitFor();
    await card(visitor, "Drying").getByText("for 4 days").first().waitFor();
    await card(visitor, "Drying").getByText("for 6 days").first().waitFor();
    const storing = card(visitor, "Storing and preserving");
    await storing.getByText("From a published source").waitFor();
    assert.equal(await storing.getByText("Made-up sample").count(), 0);
    assert.equal(
      await visitor.getByText("From a local contributor").count(),
      0,
    );
    assert.ok(!(await visitor.content()).includes("PRIVATE SAMPLE"));
    await card(visitor, "Drying").scrollIntoViewIfNeeded();
    await check(visitor, "demo-before", ".tk-ask");

    // The same knowledge reaches both engines without a question being asked.
    const section = (page, name) => page.getByRole("region", { name });
    const tab = (page, name) =>
      page
        .getByRole("navigation", { name: "Material sections" })
        .getByRole("button", { name })
        .click();
    const overview = section(visitor, "Overview").locator(".tk-local");
    await overview.getByText("for 4 days").waitFor();
    await overview.getByText("for 6 days").waitFor();
    await overview.getByText(/yet about:.*Storing and preserving/).waitFor();
    await tab(visitor, /What to Make/);
    const making = section(visitor, "What to Make");
    await making.getByText("for 4 days").waitFor();
    await making.getByRole("button", { name: /Show Me What/ }).click();
    await making.getByRole("button", { name: /Food/ }).click();
    const recipe = (name) =>
      making.locator("article").filter({
        has: visitor.getByRole("heading", { name, exact: true }),
      });
    await recipe("Mahua Flower Laddu").getByText("pound with sesame").waitFor();
    assert.equal(
      await recipe("Mahua Jam").getByText("local contributor").count(),
      0,
    );
    await check(visitor, "engine-making", ".tk-local, .tk-statement-item");
    await tab(visitor, /Market Prices/);
    const market = section(visitor, "Market Prices");
    await market.getByText("Dried flowers: ₹41").waitFor();
    await market.getByText("That is ₹44 per kg.").waitFor();
    await market
      .getByText(/prices for dried flowers are not compared/)
      .waitFor();
    await market
      .getByRole("button", { name: /Fetch Live Market Data/ })
      .click();
    await market.getByText("42.0%").waitFor();
    await market.getByText("Mahua sweets 500 g").waitFor();
    assert.equal(
      await market.locator(".tk-local").getByText("Mahua sweets").count(),
      0,
    );
    await check(visitor, "engine-market", ".tk-local, .tk-statement-item");
    await visitor.setViewportSize({ width: 375, height: 740 });
    await check(
      visitor,
      "engine-market-phone",
      ".tk-local, .tk-statement-item",
    );
    await visitor.setViewportSize({ width: 1280, height: 900 });
    assert.ok(!(await visitor.content()).includes("PRIVATE SAMPLE"));

    // A reviewer verifies the waiting account.
    const reviewer = await open();
    await login(reviewer, "rev");
    await reviewer.getByRole("button", { name: "To review (1)" }).waitFor();
    await reviewer
      .getByRole("button", { name: /Mahua Flowers.*Made-up sample/ })
      .last()
      .click();
    await reviewer.getByRole("button", { name: "Start review" }).click();
    await reviewer.getByRole("button", { name: "Verify" }).waitFor();
    await check(reviewer, "demo-review");
    await reviewer.getByRole("button", { name: "Verify" }).click();
    await reviewer.getByText("Verified", { exact: true }).first().waitFor();

    // Two drying methods are compared side by side, and the decision survives a reload.
    const other = (state) =>
      reviewer
        .locator(".section-card .tk-list > li")
        .filter({ hasText: "Sample district, " + state });
    await other("Jharkhand")
      .getByRole("button", { name: "Open account" })
      .click();
    const odisha = other("Odisha");
    await odisha
      .getByText("Different, and so are the circumstances")
      .first()
      .waitFor();
    await odisha.getByText("Dry on a raised bamboo tray").first().waitFor();
    await odisha.getByRole("button", { name: "Record a decision" }).click();
    await odisha.getByRole("button", { name: "Save decision" }).waitFor();
    await odisha.getByLabel("Reason").fill("Sun and roof both work");
    await odisha.getByRole("button", { name: "Save decision" }).click();
    await odisha.getByText("Choose how the two accounts relate").waitFor();
    await odisha.getByLabel(/keep both as separate knowledge/).check();
    await odisha.scrollIntoViewIfNeeded();
    await check(reviewer, "compare");
    await reviewer.setViewportSize({ width: 375, height: 740 });
    await check(reviewer, "compare-phone");
    await reviewer.setViewportSize({ width: 1280, height: 900 });
    await odisha.getByRole("button", { name: "Save decision" }).click();
    await odisha.getByText("Kept as separate knowledge").waitFor();
    await reviewer.reload();
    await reviewer.getByRole("button", { name: "Verified (4)" }).click();
    await reviewer
      .getByRole("button", { name: /Mahua Flowers.*Jharkhand/ })
      .click();
    await odisha.getByText("Sun and roof both work").waitFor();

    // After: the storage gap is filled.
    await ask(visitor);
    await storing.getByText("Keep in a closed tin").first().waitFor();
    await overview.getByText("Keep in a closed tin").waitFor();
    // A reviewer can trace a statement to its account; a visitor gets no link.
    assert.equal(await visitor.getByText("Open the full account").count(), 0);
    await reviewer.goto(url);
    await reviewer
      .getByRole("button", { name: /Mahua Flowers/ })
      .first()
      .click();
    await section(reviewer, "Overview")
      .locator("li")
      .filter({ hasText: "Keep in a closed tin" })
      .getByText("Open the full account")
      .click();
    await reviewer.getByText("Madhya Pradesh").first().waitFor();
    await storing.scrollIntoViewIfNeeded();
    await check(visitor, "demo-after", ".tk-ask");

    // The contributor withdraws, and the next answer leaves the account out.
    const coord = await open();
    await login(coord, "coord");
    await coord.getByRole("button", { name: /Sample person 1/ }).click();
    await coord.getByText("Made-up sample").waitFor();
    // The visitor already has both engines open, with their results loaded.
    await tab(visitor, /Market Prices/);
    await market.getByText("Dried flowers: ₹41").waitFor();
    await coord.getByRole("button", { name: "Withdraw consent" }).click();
    await coord.getByRole("button", { name: /Yes/ }).click();
    await coord.getByText("Consent withdrawn").first().waitFor();
    await tab(visitor, /What to Make/);
    await making.getByText("for 6 days").waitFor();
    await making.getByText("for 4 days").waitFor({ state: "detached" });
    await tab(visitor, /Market Prices/);
    await market.getByText("That is ₹44 per kg.").waitFor();
    await market.getByText("Dried flowers: ₹41").waitFor({ state: "detached" });
    assert.equal(await market.getByText(/are not compared/).count(), 0);
    // Nothing is carried over to the seeds of the same tree.
    await visitor
      .getByRole("button", { name: /Mahua seed/ })
      .first()
      .click();
    await tab(visitor, /Market Prices/);
    await market.getByText("No verified local account covers this").waitFor();
    assert.equal(await visitor.getByText("Dried flowers").count(), 0);
    // A failure is not mistaken for "nothing known".
    await visitor.route("**/api/tekaim/evidence/**", (r) => r.abort());
    await tab(visitor, /Overview/);
    await overview.getByText("could not be loaded just now").waitFor();
    await visitor.unroute("**/api/tekaim/evidence/**");
    await overview.getByRole("button", { name: "Try again" }).click();
    await overview.getByText("No verified local account covers this").waitFor();
    await ask(visitor);
    assert.equal(await visitor.getByText("for 4 days").count(), 0);
    await visitor.setViewportSize({ width: 375, height: 740 });
    await check(visitor, "demo-phone", ".tk-ask");

    assert.deepEqual(problems, []);
    console.log("demo checks: ok");
  } finally {
    await browser?.close();
    server.kill();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
