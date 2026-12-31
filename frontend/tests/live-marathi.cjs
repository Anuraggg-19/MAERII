// Opt-in: one real Marathi Q08 translation and one Bulbul speech request.
// Run only after checking trial credits/billing. No Gemini or market generation.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");

(async () => {
  if (process.env.MAERII_LIVE_SARVAM !== "confirmed")
    throw new Error(
      "Set MAERII_LIVE_SARVAM=confirmed only after authorising trial usage.",
    );
  const origin = "http://127.0.0.1:8000";
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
  });
  const errors = [];
  const counts = { answer: 0, audio: 0 };
  page.on("pageerror", (e) => errors.push(e.message));
  try {
    await page.route("**/*", (route) => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin !== origin) return route.abort();
      if (req.method() === "POST") {
        if (url.pathname === "/api/assistant/answer") {
          const body = req.postDataJSON();
          if (
            body.question_id !== "Q08" ||
            body.language !== "mr-IN" ||
            ++counts.answer > 1
          )
            return route.abort();
        } else if (url.pathname === "/api/assistant/audio") {
          if (++counts.audio > 1) return route.abort();
        } else if (url.pathname !== "/api/assistant/suggestions")
          return route.abort();
      }
      return route.continue();
    });
    const capsPromise = page.waitForResponse((r) =>
      r.url().endsWith("/api/assistant/capabilities"),
    );
    await page.goto(origin);
    const caps = await (await capsPromise).json();
    assert.equal(
      caps.audio,
      true,
      "Sarvam must be configured and trial confirmed",
    );
    await page.getByRole("button", { name: /Gum Karaya/ }).click();
    await page.locator(".detail-header h1").waitFor();
    await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
    await page.getByRole("button", { name: /मराठी/ }).click();
    const question = page.getByRole("button", {
      name: "हे साहित्य कुठे मिळते?",
      exact: true,
    });
    await page.locator(".chat-suggestions, .chat-more").first().waitFor();
    if (!(await question.isVisible()))
      await page.getByText("आणखी प्रश्न", { exact: true }).click();
    const answerPromise = page
      .waitForResponse((r) => r.url().endsWith("/api/assistant/answer"), {
        timeout: 60000,
      })
      .catch(() => null);
    await question.click();
    const answer = await (await answerPromise).json();
    fs.mkdirSync("test-results", { recursive: true });
    fs.writeFileSync(
      "test-results/live-marathi-answer.json",
      JSON.stringify(
        {
          text: answer.text,
          language: answer.language,
          warnings: answer.warnings,
          audio_available: answer.audio_available,
        },
        null,
        2,
      ),
    );
    assert.equal(answer.status, "answered");
    assert.equal(
      answer.language,
      "mr-IN",
      "Translation must succeed; English fallback is not a pass",
    );
    assert.equal(answer.audio_available, true);
    assert.deepEqual(answer.warnings, []);
    assert.ok(!/confidence:|states:|name:/.test(answer.text));
    assert.match(answer.text, /[\u0900-\u097f]/);
    const speechPromise = page
      .waitForResponse((r) => r.url().endsWith("/api/assistant/audio"), {
        timeout: 60000,
      })
      .catch(() => null);
    const binaryPromise = page
      .waitForResponse(
        (r) => /\/api\/assistant\/audio\/[a-f0-9]+$/.test(r.url()),
        { timeout: 60000 },
      )
      .catch(() => null);
    await page.getByRole("button", { name: "ऐका", exact: true }).click();
    const speech = await speechPromise;
    assert.equal(speech.status(), 200, "Live speech endpoint must succeed");
    const audio = await binaryPromise;
    const bytes = await audio.body();
    assert.equal(bytes.subarray(0, 4).toString(), "RIFF");
    assert.equal(bytes.subarray(8, 12).toString(), "WAVE");
    const stop = page.getByRole("button", { name: /थांबवा/ });
    await stop.waitFor({ timeout: 15000 });
    fs.mkdirSync("test-results", { recursive: true });
    await page.screenshot({ path: "test-results/live-marathi-audio.png" });
    await stop.click();
    assert.deepEqual(errors, []);
    const result = {
      language: answer.language,
      text: answer.text,
      warnings: answer.warnings,
      audio_bytes: bytes.length,
      playback_started: true,
      browser_errors: errors.length,
      request_counts: counts,
    };
    fs.writeFileSync(
      "test-results/live-marathi-result.json",
      JSON.stringify(result, null, 2),
    );
    console.log(JSON.stringify(result));
  } catch (error) {
    fs.mkdirSync("test-results", { recursive: true });
    await page
      .screenshot({ path: "test-results/live-marathi-failure.png" })
      .catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
