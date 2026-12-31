// Explicit local-backend smoke test: browse one material and one English Q06 answer.
// Never triggers category/market/recommendation generation or speech/model calls.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");

(async () => {
  const origin = process.env.MAERII_TEST_ORIGIN || "http://127.0.0.1:8000";
  if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(origin))
    throw new Error("Live smoke testing is limited to a local server.");
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  try {
    await page.route("**/api/**", (route) => {
      const request = route.request();
      if (
        request.method() === "POST" &&
        !["/api/assistant/suggestions", "/api/assistant/answer"].includes(
          new URL(request.url()).pathname,
        )
      )
        return route.abort();
      if (new URL(request.url()).pathname === "/api/assistant/answer") {
        const body = request.postDataJSON();
        if (body.question_id !== "Q06" || body.language !== "en-IN")
          return route.abort();
      }
      return route.continue();
    });
    const listResponse = page.waitForResponse((r) =>
      r.url().endsWith("/api/materials"),
    );
    await page.goto(origin + "/");
    const list = await (await listResponse).json();
    assert.ok(list.materials?.length > 0);
    await page.locator(".material-button").first().click();
    await page.locator(".detail-header h1").waitFor();
    const name = await page.locator(".detail-header h1").textContent();
    await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
    await page.getByRole("button", { name: "English", exact: false }).click();
    const q = page.getByRole("button", {
      name: "What is this material?",
      exact: false,
    });
    if (!(await q.first().isVisible()))
      await page.getByText("More questions", { exact: true }).click();
    const answerResponse = page.waitForResponse((r) =>
      r.url().endsWith("/api/assistant/answer"),
    );
    await q.first().click();
    const answer = await (await answerResponse).json();
    assert.equal(answer.status, "answered");
    assert.ok(["data", "template"].includes(answer.mode));
    assert.equal(answer.context.material_id, list.materials[0].mfp_id);
    assert.ok(answer.context.refs.material);
    await page.locator(".chat-answer").waitFor();
    assert.equal(await page.locator(".chat-more").getAttribute("open"), null);
    assert.ok(
      (await page.locator(".chat-context").textContent()).includes(name),
    );
    fs.mkdirSync("test-results", { recursive: true });
    await page.screenshot({ path: "test-results/live-assistant-desktop.png" });
    await page
      .getByRole("button", { name: "Close assistant", exact: true })
      .first()
      .click();
    await page.getByRole("button", { name: "Switch to light theme" }).click();
    await page.screenshot({ path: "test-results/live-overview.png" });
    assert.deepEqual(errors, []);
    console.log(
      JSON.stringify({
        materials: list.materials.length,
        selected_material: name,
        assistant_status: answer.status,
        assistant_mode: answer.mode,
        authorised_material_ref: !!answer.context.refs.material,
        browser_errors: errors.length,
        provider_calls_triggered: 0,
      }),
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
