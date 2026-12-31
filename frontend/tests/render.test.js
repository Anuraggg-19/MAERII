import test from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
async function renderModule(file, expression) {
  const compiled = await build({
    stdin: {
      contents: `import React from 'react'; import {renderToStaticMarkup} from 'react-dom/server'; import Component from '${file}'; export default renderToStaticMarkup(${expression});`,
      resolveDir: process.cwd(),
      loader: "jsx",
    },
    bundle: true,
    write: false,
    platform: "node",
    format: "cjs",
    external: ["react", "react-dom/server"],
  });
  const module = { exports: {} };
  new Function("require", "module", "exports", compiled.outputFiles[0].text)(
    require,
    module,
    module.exports,
  );
  return module.exports.default;
}
test("overview preserves data, graph tags, metrics and labels estimates", async () => {
  const html = await renderModule(
    "./src/components/Overview.jsx",
    `<Component data={{material:{name:'Test material',msp:36,sustainability_score:.82,strength:'low'},graph:{states:[{name:'Test state'}],current_products:[{name:'Product'}],potential_products:[]}}} />`,
  );
  for (const text of [
    "Test material",
    "Test state",
    "82%",
    "288",
    "540",
    "illustration",
  ])
    assert.ok(html.includes(text));
});
test("market card escapes hostile text and rejects script links", async () => {
  const compiled = await build({
    stdin: {
      contents: `import React from 'react'; import {renderToStaticMarkup} from 'react-dom/server'; import {ProductCard} from './src/components/Market.jsx'; export default renderToStaticMarkup(<ProductCard product={{title:'<script>alert(1)</script>',url:'javascript:alert(1)',price:25}} />);`,
      resolveDir: process.cwd(),
      loader: "jsx",
    },
    bundle: true,
    write: false,
    platform: "node",
    format: "cjs",
    external: ["react", "react-dom/server"],
  });
  const module = { exports: {} };
  new Function("require", "module", "exports", compiled.outputFiles[0].text)(
    require,
    module,
    module.exports,
  );
  assert.ok(module.exports.default.includes("&lt;script&gt;"));
  assert.ok(!module.exports.default.includes('href="javascript:'));
});

test("assistant shows disabled Listen with a reason rather than hiding voice", async () => {
  const html = await renderModule(
    "./src/components/assistant/AssistantMessages.jsx",
    `<Component messages={[{id:'one',role:'assistant',answer:{answer_id:'a',text:'A readable answer.',language:'en-IN',audio_available:false,audio_unavailable_reason:'trial_not_confirmed'}}]} t={{listen:'Listen',audioReasons:{trial_not_confirmed:'Voice has not been enabled.'}}} audioState={{}} />`,
  );
  assert.ok(html.includes("Listen"));
  assert.ok(html.includes("disabled"));
  assert.ok(html.includes("Voice has not been enabled."));
});

test("assistant labels fallback English speech honestly", async () => {
  const html = await renderModule(
    "./src/components/assistant/AssistantMessages.jsx",
    `<Component messages={[{id:'one',role:'assistant',answer:{answer_id:'a',text:'English fallback.',language:'en-IN',requested_language:'mr-IN',audio_available:true}}]} t={{listenEnglish:'Listen in English',audioReasons:{}}} audioState={{}} />`,
  );
  assert.ok(html.includes("Listen in English"));
});
