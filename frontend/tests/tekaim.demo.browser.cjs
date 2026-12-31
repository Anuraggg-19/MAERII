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
    await visitor.getByText("includes 2 made-up sample accounts").waitFor();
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
    await visitor.getByText("Drying", { exact: true }).scrollIntoViewIfNeeded();
    await check(visitor, "demo-before", ".tk-ask");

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
    await storing.scrollIntoViewIfNeeded();
    await check(visitor, "demo-after", ".tk-ask");

    // The contributor withdraws, and the next answer leaves the account out.
    const coord = await open();
    await login(coord, "coord");
    await coord.getByRole("button", { name: /Sample person 1/ }).click();
    await coord.getByText("Made-up sample").waitFor();
    await coord.getByRole("button", { name: "Withdraw consent" }).click();
    await coord.getByRole("button", { name: /Yes/ }).click();
    await coord.getByText("Consent withdrawn").first().waitFor();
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
