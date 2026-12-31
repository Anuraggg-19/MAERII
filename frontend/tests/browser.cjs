/* Browser regressions against explicit synthetic API fixtures, never live providers. */
const { chromium } = require("playwright");
const { default: AxeBuilder } = require("@axe-core/playwright");
const assert = require("node:assert/strict");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { setTimeout: delay } = require("node:timers/promises");

const materials = [
  {
    mfp_id: 10,
    name: "Rangeeni Lac",
    scientific_name: "Test species",
    category: "Forest Produce",
    msp: 200,
    unit: "kg",
  },
  {
    mfp_id: 4,
    name: "Fixture crop",
    category: "Agriculture",
    msp: 40,
    unit: "kg",
  },
];
const product = {
  name: "Fixture lac bangles",
  difficulty: "Easy",
  market_potential: "high",
  estimated_cost: "INR 20 per piece",
  manufacturing_process: ["Fixture preparation", "Fixture shaping"],
  required_skills: ["Fixture hand tools"],
};
const market = {
  status: "complete",
  mfp_id: 10,
  products_found: 2,
  products_matched: 1,
  cached: true,
  elapsed_seconds: 1,
  market_summary: {
    avg_price: 100,
    avg_rating: 4.5,
    total_reviews: 10,
    demand_score: 0.7,
    trend: "stable",
  },
  competitor_analysis: {
    top_brands: ["Fixture brand"],
    market_gaps: ["Fixture opportunity"],
    llm_insights: ["Fixture insight"],
    demand_drivers: ["Fixture demand"],
  },
  all_products: [
    {
      title: "Fixture bangles",
      product_type: "derived",
      price: 100,
      price_per_gram: 2,
      rating: 4.5,
      review_count: 10,
      confidence: 0.9,
      is_matched: true,
      url: "https://example.com/fixture-product",
    },
    {
      title: "Fixture raw lac",
      product_type: "raw",
      price: 50,
      confidence: 0.4,
      is_matched: false,
    },
  ],
  product_demand_match: {
    demand_alignment_score: 0.6,
    validated_products: ["Fixture bangles"],
    unvalidated_products: [],
  },
  regional_market_fit: [
    { region: "Maharashtra", fit: "High", confidence: 0.8 },
  ],
  seasonal_demand: {
    peak_seasons: ["Fixture festival"],
    seasonal_pattern: "Fixture pattern",
    off_season_strategy: "Fixture strategy",
  },
};
market.top_products = [market.all_products[0]];
const recommendation = {
  product_name: "Fixture lac bangles",
  category_name: "Jewellery",
  difficulty: "Easy",
  unit_cost_inr: 20,
  expected_selling_price_inr: 100,
  profit_margin_percent: 80,
  demand_label: "High",
  product_origin: "Existing Product",
  pricing_unit: "per piece",
  rationale: "Synthetic test rationale",
  required_skills: ["Fixture hand tools"],
  artisan_guide: ["Fixture step"],
  export_potential: "Medium",
  target_customer_segment: "Fixture customer",
};
const questions = [
  { id: "Q01", label: "How do I find a material?" },
  { id: "Q06", label: "What is this material?" },
  { id: "Q25", label: "Simplify this result" },
  { id: "Q04", label: "Where do I find market prices?" },
  { id: "Q05", label: "Explain a term" },
];
const observed = [],
  errors = [];
let enabled = true,
  failAnswer = false,
  slowAnswer = false;
const dir = path.resolve("dist");
const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, "http://localhost");
    let body = "";
    for await (const chunk of req) body += chunk;
    const input = body ? JSON.parse(body) : {};
    observed.push({ url: url.pathname, method: req.method, input });
    const json = (value, status = 200, headers = {}) => {
      res.writeHead(status, { "Content-Type": "application/json", ...headers });
      res.end(JSON.stringify(value));
    };
    const ref = { "x-maerii-assistant-context": "a".repeat(64) };
    if (url.pathname === "/api/assistant/capabilities")
      return json({
        enabled,
        languages: { "en-IN": "English", "hi-IN": "हिन्दी", "mr-IN": "मराठी" },
        audio: true,
        explanation: true,
      });
    if (url.pathname === "/api/materials")
      return json({ materials, count: materials.length });
    if (/^\/api\/materials\/\d+$/.test(url.pathname)) {
      const m = materials.find(
        (m) => m.mfp_id === Number(url.pathname.split("/").at(-1)),
      );
      return json(
        {
          material: {
            ...m,
            description: "Synthetic fixture for browser regression only.",
            season: "Fixture season",
            shelf_life: "12 months",
            sustainability_score: 0.82,
            durability_rating: "medium",
            strength: "low",
            flexibility: "low",
          },
          graph: {
            states: [{ name: "Maharashtra" }],
            current_products: [{ name: "Fixture bangles" }],
            potential_products: [],
            skills: [],
            districts: [],
            clusters: [],
          },
        },
        200,
        ref,
      );
    }
    if (url.pathname.endsWith("/categories"))
      return json(
        {
          status: "complete",
          mfp_id: 10,
          cached: !url.searchParams.has("refresh"),
          product_categories: [
            {
              category_name: "Jewellery",
              products: [
                product,
                {
                  ...product,
                  name: "Fixture industrial resin",
                  difficulty: "Hard",
                },
              ],
            },
          ],
        },
        200,
        ref,
      );
    if (url.pathname.endsWith("/market")) return json(market, 200, ref);
    if (url.pathname.endsWith("/recommend"))
      return json(
        {
          status: "complete",
          mfp_id: 10,
          recommendations: [recommendation],
          provider: "fixture",
        },
        200,
        ref,
      );
    if (url.pathname.endsWith("/enhance"))
      return json(
        {
          mfp_id: 10,
          enhancement: {
            product_design: {
              inspiration: "Fixture design",
              color_palette: [{ name: "Green", hex: "#1E5138" }],
            },
            marketing_strategy: { positioning: "Fixture positioning" },
            packaging: { material: "Fixture box", certifications: [] },
            sales_channels: {
              online: [{ platform: "Fixture store", why: "Fixture reason" }],
            },
          },
          related_examples: market.top_products,
        },
        200,
        ref,
      );
    if (url.pathname === "/api/assistant/suggestions")
      return json({
        suggestions: questions.slice(0, 4),
        more: questions.slice(4),
      });
    if (url.pathname === "/api/assistant/answer") {
      if (slowAnswer) await delay(500);
      if (failAnswer)
        return json({ detail: "synthetic secret traceback" }, 503);
      return json({
        answer_id: "b".repeat(64),
        text:
          input.language === "hi-IN"
            ? "यह एक परीक्षण उत्तर है।"
            : input.language === "mr-IN"
              ? "हे चाचणी उत्तर आहे."
              : "Fixture answer.\n\n- Evidence one\n- Evidence two\n\n<script>window.bad=true</script>",
        language: input.language,
        status: "answered",
        mode: "template",
        question_id: input.question_id || null,
        choices: [],
        warnings: [],
        references: [{ id: "material", label: "Fixture evidence" }],
        action: input.question_id === "Q04" ? "market" : null,
        audio_available: true,
        context: input.context,
      });
    }
    if (url.pathname === "/api/assistant/feedback") return json({ ok: true });
    if (url.pathname === "/api/assistant/audio")
      return json({ url: "/api/assistant/audio/" + "c".repeat(64) });
    if (url.pathname.startsWith("/api/assistant/audio/")) {
      res.writeHead(200, { "Content-Type": "audio/wav" });
      return res.end(Buffer.alloc(44));
    }
    if (url.pathname.startsWith("/api/"))
      return json({ detail: "Unknown fixture route" }, 404);
    const file = url.pathname.startsWith("/ui/assets/")
      ? path.resolve(dir, url.pathname.slice(4))
      : path.join(dir, "index.html");
    if (!file.startsWith(dir + path.sep)) {
      res.writeHead(403);
      return res.end();
    }
    const ext = path.extname(file);
    res.writeHead(200, {
      "Content-Type":
        { ".js": "text/javascript", ".css": "text/css", ".html": "text/html" }[
          ext
        ] || "application/octet-stream",
    });
    res.end(fs.readFileSync(file));
  } catch (e) {
    errors.push(String(e));
    res.writeHead(500);
    res.end();
  }
});

(async () => {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
  });
  // No external service calls are permitted during fixture tests.
  await context.route("**/*", (route) =>
    route.request().url().startsWith(origin) ? route.continue() : route.abort(),
  );
  const page = await context.newPage();
  // The player is stubbed for deterministic controls; provider audio quality is a live gate.
  await page.addInitScript(() => {
    window.audioPlays = 0;
    window.audioStops = 0;
    window.Audio = class {
      constructor(url) {
        this.src = url;
      }
      async play() {
        window.audioPlays++;
      }
      pause() {
        window.audioStops++;
      }
    };
  });
  page.on("pageerror", (e) => errors.push(e.message));
  fs.mkdirSync("test-results", { recursive: true });
  try {
    await page.goto(origin + "/ui/");
    await page.getByRole("button", { name: "Switch to light theme" }).click();
    await page
      .locator(".sidebar-pill")
      .filter({ hasText: "Agriculture" })
      .click();
    await page.getByRole("button", { name: /Fixture crop MSP/ }).waitFor();
    assert.equal(
      await page.getByRole("button", { name: /Rangeeni Lac MSP/ }).count(),
      0,
    );
    await page.getByRole("button", { name: /All 2/ }).click();
    await page
      .getByRole("textbox", { name: "Search materials" })
      .fill("Rangeeni");
    await page.getByRole("button", { name: /Rangeeni Lac MSP/ }).click();
    await page
      .getByRole("heading", { name: "Rangeeni Lac", exact: true })
      .waitFor();
    assert.equal(
      observed.filter(
        (r) => r.method === "POST" && !r.url.includes("/assistant/"),
      ).length,
      0,
    );
    await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
    await page.getByRole("button", { name: "English", exact: false }).click();
    await page
      .getByRole("button", { name: "What is this material?", exact: false })
      .first()
      .click();
    await page.locator(".chat-answer").waitFor();
    const request = observed.findLast((r) => r.url === "/api/assistant/answer");
    assert.equal(request.input.context.material_id, 10);
    assert.ok(request.input.context.refs.material);
    assert.equal(await page.evaluate(() => window.bad), undefined);
    assert.equal(
      observed.filter((r) => r.url === "/api/assistant/audio").length,
      0,
    );
    await page.getByRole("button", { name: "Helpful", exact: true }).click();
    await page.getByText("Feedback saved", { exact: true }).waitFor();
    await page.getByRole("button", { name: /Listen/, exact: false }).click();
    await page.getByRole("button", { name: /Stop/, exact: false }).click();
    assert.equal(
      observed.filter((r) => r.url === "/api/assistant/audio").length,
      1,
    );
    assert.equal(await page.evaluate(() => window.audioPlays), 1);
    assert.ok(await page.evaluate(() => window.audioStops > 0));
    await page.screenshot({ path: "test-results/assistant-desktop.png" });
    await page.getByText("More questions", { exact: true }).click();
    await page
      .getByRole("button", {
        name: "Where do I find market prices?",
        exact: true,
      })
      .click();
    await page.getByRole("button", { name: /See Market Prices/ }).click();
    assert.equal(
      await page
        .getByRole("button", { name: /Market Prices Real/ })
        .getAttribute("aria-pressed"),
      "true",
    );
    await page.getByRole("button", { name: /Overview Material/ }).click();
    await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
    await page
      .getByRole("button", { name: "Close assistant", exact: true })
      .first()
      .click();
    await page.getByRole("button", { name: /What to Make Products/ }).click();
    await page.getByRole("button", { name: /Show Me What I Can Make/ }).click();
    await page
      .getByRole("button", { name: "Home / Hand Tools", exact: true })
      .click();
    await page
      .getByRole("heading", { name: "Fixture lac bangles", exact: true })
      .waitFor();
    assert.equal(
      await page
        .getByRole("heading", { name: "Fixture industrial resin", exact: true })
        .count(),
      0,
    );
    await page.getByRole("button", { name: /Market Prices Real/ }).click();
    await page.getByRole("button", { name: /Fetch Live Market Data/ }).click();
    await page
      .getByRole("link", { name: "Fixture bangles", exact: true })
      .waitFor();
    assert.equal(
      await page
        .getByRole("link", { name: "Fixture bangles", exact: true })
        .getAttribute("href"),
      "https://example.com/fixture-product",
    );
    await page.getByRole("button", { name: /Show Best Matches Only/ }).click();
    assert.equal(
      await page.getByText("Fixture raw lac", { exact: true }).count(),
      0,
    );
    await page
      .getByRole("combobox", { name: "Sort market products" })
      .selectOption("price_desc");
    await page.getByRole("button", { name: /Business Plan Your/ }).click();
    await page.getByLabel("Intermediate", { exact: true }).check();
    await page.getByLabel("₹5K–25K", { exact: true }).check();
    await page
      .getByLabel("Target region", { exact: true })
      .selectOption("Maharashtra");
    await page
      .getByRole("button", { name: /Generate My Business Plan/ })
      .click();
    await page
      .getByRole("heading", { name: "Fixture lac bangles", exact: true })
      .waitFor();
    const recRequest = observed.findLast((r) => r.url.endsWith("/recommend"));
    assert.equal(recRequest.input.artisan_skill_level, "Intermediate");
    assert.equal(recRequest.input.budget_constraint, "Medium");
    assert.equal(recRequest.input.region_context, "Maharashtra");
    assert.equal(recRequest.input.production_time, "Quick turnaround");
    assert.deepEqual(
      recRequest.input.market_context.market_summary,
      market.market_summary,
    );
    await page
      .getByRole("button", { name: "Open Full Business Blueprint" })
      .click();
    await page.getByText("Fixture design", { exact: true }).waitFor();
    for (const [label, text] of [
      ["How to Sell", "Fixture positioning"],
      ["Packaging Ideas", "Fixture box"],
      ["Where to Sell", "Fixture store"],
    ]) {
      await page.getByRole("button", { name: label, exact: true }).click();
      await page.getByText(text, { exact: true }).waitFor();
    }
    await page
      .getByRole("button", { name: "Market Examples", exact: true })
      .click();
    await page
      .getByRole("dialog")
      .getByRole("link", { name: "Fixture bangles", exact: true })
      .waitFor();
    await page.keyboard.press("Escape");
    await page
      .getByRole("button", {
        name: "Change Preferences & Regenerate",
        exact: false,
      })
      .click();
    await page
      .getByRole("button", { name: /Generate My Business Plan/ })
      .click();
    assert.equal(
      observed.filter((r) => r.url.endsWith("/recommend")).length,
      1,
    );
    await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
    await page.getByRole("button", { name: "Assistant options" }).click();
    await page.getByLabel("Language", { exact: true }).selectOption("hi-IN");
    await page.getByRole("textbox").last().fill("इस सामग्री के बारे में बताएं");
    await page.getByRole("button", { name: "संदेश भेजें" }).click();
    await page.getByText("यह एक परीक्षण उत्तर है।", { exact: true }).waitFor();
    assert.equal(
      observed.findLast((r) => r.url === "/api/assistant/answer").input
        .language,
      "hi-IN",
    );
    await page.getByRole("button", { name: "सहायक विकल्प" }).click();
    await page.getByLabel("भाषा", { exact: true }).selectOption("en-IN");
    failAnswer = true;
    await page.getByRole("textbox").last().fill("Explain this material");
    await page.getByRole("button", { name: "Send message" }).click();
    await page
      .getByRole("button", { name: "Try again", exact: true })
      .waitFor();
    assert.equal(await page.getByText("synthetic secret traceback").count(), 0);
    failAnswer = false;
    await page.getByRole("button", { name: "Try again", exact: true }).click();
    await page.locator(".chat-typing").waitFor({ state: "hidden" });
    await page.getByRole("button", { name: "Assistant options" }).click();
    await page
      .getByRole("button", { name: "Clear conversation", exact: true })
      .click();
    assert.equal(await page.locator(".chat-message").count(), 0);
    slowAnswer = true;
    await page.getByRole("textbox").last().fill("Explain this material slowly");
    await page.getByRole("button", { name: "Send message" }).click();
    await page.getByRole("button", { name: "Assistant options" }).click();
    await page.getByLabel("Language", { exact: true }).selectOption("mr-IN");
    await delay(650);
    assert.equal(
      await page.locator(".chat-answer").count(),
      0,
      "late answer must not cross a language change",
    );
    slowAnswer = false;
    await page.getByRole("textbox").last().fill("या साहित्याबद्दल सांगा");
    await page.getByRole("button", { name: "संदेश पाठवा" }).click();
    await page.getByText("हे चाचणी उत्तर आहे.", { exact: true }).waitFor();
    await page.getByRole("button", { name: "सहाय्यक पर्याय" }).click();
    await page.getByLabel("भाषा", { exact: true }).selectOption("en-IN");
    await page.getByRole("button", { name: "Assistant options" }).click();
    await page
      .getByRole("button", { name: "Clear conversation", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Close assistant", exact: true })
      .first()
      .click();
    await page.getByRole("button", { name: /Overview Material/ }).click();
    for (const width of [375, 768, 1280, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      for (const label of [
        /Overview/,
        /What to Make/,
        /Market Prices/,
        /Business Plan/,
      ]) {
        await page.getByRole("button", { name: label }).click();
        assert.ok(
          await page
            .locator("#main-content")
            .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
          `main content overflow for ${label} at ${width}`,
        );
      }
      await page.getByRole("button", { name: /Overview/ }).click();
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        `page overflow at ${width}`,
      );
      await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
      const bounds = await page.locator("#assistant-panel").boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width + 0.5);
      const composer = await page.locator(".chat-composer").boundingBox();
      assert.ok(composer.y + composer.height <= 900);
      assert.ok(
        await page
          .locator("#assistant-panel")
          .evaluate((el) => el.scrollWidth <= el.clientWidth),
        `assistant overflow at ${width}`,
      );
      await page.screenshot({ path: `test-results/layout-${width}.png` });
      const accessibility = await new AxeBuilder({ page })
        .include("#assistant-panel")
        .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
        .analyze();
      fs.writeFileSync(
        `test-results/accessibility-${width}.json`,
        JSON.stringify(accessibility.violations, null, 2),
      );
      assert.deepEqual(
        accessibility.violations.map((v) => ({
          id: v.id,
          impact: v.impact,
          nodes: v.nodes.map((n) => n.target),
        })),
        [],
        `assistant accessibility at ${width}`,
      );
      if (width === 375) {
        await page.getByRole("button", { name: "Assistant options" }).focus();
        await page.keyboard.press("Shift+Tab");
        assert.ok(
          await page
            .locator("#assistant-panel")
            .evaluate((el) => el.contains(document.activeElement)),
          "mobile focus remains in dialog",
        );
      }
      await page.keyboard.press("Escape");
    }
    await page.reload();
    await page.getByRole("button", { name: "Open MAERII Assistant" }).click();
    assert.equal(
      await page.getByText("Your language.", { exact: false }).count(),
      0,
    );
    await page
      .getByRole("button", { name: "Close assistant", exact: true })
      .first()
      .click();
    enabled = false;
    await page.reload();
    await page.getByRole("button", { name: /Rangeeni Lac MSP/ }).waitFor();
    assert.equal(
      await page.getByRole("button", { name: "Open MAERII Assistant" }).count(),
      0,
    );
    assert.deepEqual(errors, []);
    console.log(
      "PASS: search, filters, all workflow tabs, request contracts, cache reuse, blueprint tabs, context, safe rendering, feedback, language switching, failure/retry, reset, theme, 4 viewport sizes, persistence and disabled mode. Synthetic fixtures only; no live provider calls.",
    );
  } finally {
    await browser.close();
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
  }
})().catch((error) => {
  console.error(error);
  server.close();
  process.exitCode = 1;
});
