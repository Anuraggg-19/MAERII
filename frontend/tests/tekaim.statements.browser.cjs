// Reports one price of two in a real browser. Run `npm run build` first, then `node tests/tekaim.statements.browser.cjs`.
// PYTHON selects the interpreter; CHROMIUM_PATH selects an installed browser.
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { AxeBuilder } = require("@axe-core/playwright");

const root = path.resolve(__dirname, "../..");
const shots = path.resolve(__dirname, "../test-results");
const port = 8768;
const url = `http://127.0.0.1:${port}/`;
const password = "browser-test-pass";

async function main() {
  fs.mkdirSync(shots, { recursive: true });
  const server = spawn(
    process.env.PYTHON || "python",
    ["-B", "tests/tekaim/browser_server.py", String(port), "statements"],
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

    async function show(page) {
      await page.goto(url);
      await page.reload();
      await page
        .getByRole("button", { name: /Mahua Flowers/ })
        .first()
        .click();
    }
    async function market(page) {
      await show(page);
      await page.getByRole("button", { name: /Market Prices/ }).click();
      await page
        .locator(".tk-local:visible .tk-statement-item")
        .first()
        .waitFor();
      return page.locator(".tk-local:visible .tk-statement-item");
    }
    async function ask(page) {
      await show(page);
      await page
        .getByRole("button", { name: /What prices and buyers/ })
        .click();
      await page.getByText("Everything below is in the source").waitFor();
      return page.locator(".tk-ask .tk-statement-item.expert");
    }
    const prices = async (items) =>
      (await items.allInnerTexts()).map((t) => t.match(/(?:flowers: ₹|in rupees: )(\d+)/)[1]);
    async function resolveReport(page, comment) {
      await page.goto(url + "#experts");
      await page.reload();
      await page.getByRole("button", { name: "Feedback" }).click();
      const report = page.locator("li.section-card", { hasText: comment });
      await report.getByRole("button", { name: "Start checking" }).click();
      return report;
    }

    const visitor = await open();
    const reporter = await open();
    const reviewer = await open();
    await login(reporter, "coord");
    await reporter.getByRole("button", { name: "Log out" }).waitFor();
    await login(reviewer, "rev");
    await reviewer.getByRole("button", { name: "Log out" }).waitFor();

    // The whole quantity counts: ₹80 for half a kilogram is ₹160 per kg.
    let items = await market(visitor);
    assert.deepEqual(await prices(items), ["80", "120"]);
    assert.match(
      await items.first().innerText(),
      /₹80, 1\/2 kg[^]*₹160 per kg/,
    );
    assert.deepEqual(await prices(await ask(visitor)), ["80", "120"]);

    // Two reports open at once do not share their choices.
    items = await market(reporter);
    for (const i of [0, 1])
      await items
        .nth(i)
        .getByRole("button", { name: /Report this/ })
        .click();
    const wrong = (i) => items.nth(i).getByLabel("It is wrong or out of date");
    await wrong(0).check();
    await wrong(1).check();
    assert.ok(await wrong(0).isChecked());
    await items
      .first()
      .getByLabel("Explain briefly")
      .fill("Only this price is odd");
    await items.first().getByRole("button", { name: "Send report" }).click();
    await items.first().getByText("A reviewer will check this").waitFor();

    const report = await resolveReport(reviewer, "Only this price is odd");
    await report.getByText("Price · row 1 · version 1").waitFor();
    await report.getByLabel("Stop using this statement for this topic").check();
    await report.getByLabel("Explanation").fill("Checked with the contributor");
    await check(reviewer, "statement-review");
    await report.getByRole("button", { name: "Take this action" }).click();
    await reviewer.getByRole("button", { name: "Finished (2)" }).waitFor();
    assert.deepEqual(await prices(await market(visitor)), ["120"]);
    assert.deepEqual(await prices(await ask(visitor)), ["120"]);
    await check(visitor, "statement-ask", ".tk-ask");

    // The old report hides both prices of its account until the reviewer says which one.
    await reviewer.getByRole("button", { name: "Finished (2)" }).click();
    const old = reviewer.locator("li.section-card", {
      hasText: "An old report",
    });
    await old.getByText("none of these are used until you choose").waitFor();
    await check(reviewer, "statement-identify");
    await reviewer.setViewportSize({ width: 375, height: 740 });
    await check(reviewer, "statement-identify-phone");
    await old.getByLabel(/row 2/).check();
    await old.getByRole("button", { name: "Save which statement" }).click();
    await old.getByText("Price · row 2 · version 1").waitFor();
    assert.deepEqual((await prices(await market(visitor))).sort(), [
      "120",
      "60",
    ]);

    // The same from Ask: only the reported statement goes.
    items = await ask(reporter);
    const first = items.filter({ hasText: "in rupees: 60" });
    await first.getByRole("button", { name: /Report this/ }).click();
    await first.getByLabel("It is wrong or out of date").check();
    await first.getByLabel("Explain briefly").fill("Reported from an answer");
    await first.getByRole("button", { name: "Send report" }).click();
    await first.getByText("A reviewer will check this").waitFor();
    const second = await resolveReport(reviewer, "Reported from an answer");
    await second.getByLabel("Stop using this statement for this topic").check();
    await second.getByLabel("Explanation").fill("Checked again");
    await second.getByRole("button", { name: "Take this action" }).click();
    await reviewer.getByRole("button", { name: "Finished (3)" }).waitFor();
    assert.deepEqual(await prices(await market(visitor)), ["120"]);

    assert.deepEqual(problems, []);
    console.log("statement checks: ok");
  } finally {
    await browser?.close();
    server.kill();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
