import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import {
  recommendationEvidence,
  recommendationCacheKey,
  monthlyIncome,
  sortProducts,
  normalizeDifficulty,
  safeUrl,
  broadCategory,
} from "../src/utils/workflow.js";
import { request } from "../src/services/api.js";

const legacy = {
  document: {
    addEventListener() {},
    getElementById() {
      return null;
    },
    querySelectorAll() {
      return [];
    },
  },
  localStorage: {
    getItem() {
      return null;
    },
    setItem() {},
  },
  console,
};
vm.createContext(legacy);
vm.runInContext(
  fs.readFileSync(new URL("../../app/static/app.js", import.meta.url), "utf8"),
  legacy,
);
const market = {
  market_summary: { avg_price: 120, demand_score: 0.4 },
  competitor_analysis: { top_brands: ["Test fixture"] },
  top_products: [{ title: "Fixture" }],
  product_demand_match: {},
  regional_market_fit: [],
  seasonal_demand: null,
};
test("recommendation evidence and cache key preserve legacy contract", () => {
  legacy.market = market;
  legacy.constraints = {
    budget_constraint: "Low",
    artisan_skill_level: "Beginner",
    production_time: "Quick turnaround",
    region_context: "All listed regions",
    cultural_motifs: null,
  };
  assert.deepEqual(
    recommendationEvidence(market),
    JSON.parse(
      vm.runInContext("JSON.stringify(recommendationEvidence(market))", legacy),
    ),
  );
  assert.equal(
    recommendationCacheKey(10, legacy.constraints, market),
    vm.runInContext("recommendationCacheKey(10,constraints,market)", legacy),
  );
  assert.notEqual(
    recommendationCacheKey(10, legacy.constraints, market),
    recommendationCacheKey(10, legacy.constraints, {
      ...market,
      market_summary: { avg_price: 121 },
    }),
  );
});
test("income calculation preserves unrounded multiplication and supports losses", () => {
  assert.deepEqual(
    monthlyIncome(
      { unit_cost_inr: 10.25, expected_selling_price_inr: 15.75 },
      50,
    ),
    { cost: 512.5, revenue: 787.5, profit: 275 },
  );
  assert.equal(
    monthlyIncome({ unit_cost_inr: 20, expected_selling_price_inr: 10 }, 10)
      .profit,
    -100,
  );
});
test("market filters and sorting retain legacy behavior without mutating inputs", () => {
  const products = [
    { title: "B", price: 0, confidence: 0.3, product_type: "raw" },
    { title: "A", price: 40, confidence: 0.8, product_type: "derived" },
  ];
  assert.equal(sortProducts(products, "all", "price_asc")[0].title, "A");
  assert.equal(sortProducts(products, "all", "confidence")[0].title, "A");
  assert.equal(sortProducts(products, "raw", "confidence").length, 1);
  assert.equal(products[0].title, "B");
});
test("all market sort modes match legacy comparators", () => {
  const products = [
    {
      title: "B",
      price: 5,
      price_per_gram: 2,
      rating: 3,
      review_count: 2,
      confidence: 0.1,
    },
    {
      title: "A",
      price: 20,
      price_per_gram: 1,
      rating: 5,
      review_count: 7,
      confidence: 0.9,
    },
  ];
  for (const [mode, first] of Object.entries({
    price_asc: "B",
    price_desc: "A",
    pergram_asc: "A",
    pergram_desc: "B",
    rating_desc: "A",
    reviews_desc: "A",
    name_asc: "A",
    confidence: "A",
  }))
    assert.equal(sortProducts(products, "all", mode)[0].title, first);
});
test("difficulty and broad categories preserve existing mappings", () => {
  for (const input of ["Easy", "Beginner", "Simple", "Basic"])
    assert.equal(normalizeDifficulty(input), "easy");
  for (const input of ["Hard", "Difficult", "Advanced", "Complex", "Expert"])
    assert.equal(normalizeDifficulty(input), "hard");
  assert.equal(normalizeDifficulty("Intermediate"), "medium");
  assert.equal(broadCategory("Agriculture"), "agriculture");
  assert.equal(broadCategory(null), "forest");
});
test("untrusted marketplace URLs cannot execute scripts", () => {
  assert.equal(safeUrl("javascript:alert(1)"), null);
  assert.equal(safeUrl("data:text/html,<script>"), null);
  assert.equal(
    safeUrl("https://example.com/product"),
    "https://example.com/product",
  );
});
test("API adapter preserves body and authorised reference", async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url, "/api/materials/10/recommend");
      assert.equal(options.credentials, "same-origin");
      assert.deepEqual(JSON.parse(options.body), {
        market_context: recommendationEvidence(market),
      });
      return new Response(JSON.stringify({ recommendations: [] }), {
        headers: { "x-maerii-assistant-context": "handle" },
      });
    };
    const r = await request("/api/materials/10/recommend", {
      body: { market_context: recommendationEvidence(market) },
    });
    assert.equal(r.ref, "handle");
    assert.deepEqual(r.data, { recommendations: [] });
  } finally {
    globalThis.fetch = original;
  }
});
test("API adapter hides backend traces and rejects invalid responses", async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: "password=secret traceback" }), {
        status: 500,
      });
    await assert.rejects(
      request("/api/test"),
      (e) => !e.message.includes("secret") && e.status === 500,
    );
    globalThis.fetch = async () => new Response("invalid");
    await assert.rejects(request("/api/test"), /unreadable/);
  } finally {
    globalThis.fetch = original;
  }
});
