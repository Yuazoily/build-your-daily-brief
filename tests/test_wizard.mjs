import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const wizard = require("../docs/wizard/wizard_core.js");

test("wizard presets cover all 5 personas and produce valid config.json shapes", () => {
  const presetIds = Object.keys(wizard.PRESETS);
  assert.deepEqual(presetIds.sort(), ["commuter", "dual_exam", "en_exam", "jp_learner", "news_only"]);

  for (const id of presetIds) {
    const state = { ...wizard.createDefaultState(), ...wizard.PRESETS[id].patch };
    const cfg = wizard.buildConfigJson(state);
    assert.equal(cfg.cloudflare_pages.project_name, "my-daily-brief");
    assert.equal(cfg.learning.live_site_url, "");
    assert.ok(Array.isArray(cfg.sources));
    assert.ok(cfg.sources.length >= 1);
    assert.ok(Array.isArray(cfg.learning.listening_sources));
    assert.ok(Array.isArray(cfg.learning.reading_sources));
    if (id === "news_only") {
      assert.equal(cfg.learning.enabled, false);
      assert.deepEqual(wizard.buildActiveTabs(state), ["Today", "News"]);
    }
    if (id === "en_exam") {
      assert.equal(cfg.learning.enabled, true);
      assert.equal(cfg.learning.toefl_listening_enabled, true);
      assert.equal(wizard.buildActiveTabs(state).includes("Japanese"), false);
    }
  }
});

test("wizard generates ZH/EN prompts, theme CSS snippets, and deploy checklists", () => {
  const state = {
    ...wizard.createDefaultState(),
    themeId: "warm_forest",
    customAccent: "#0f766e",
    aiProvider: "both",
    enableD1Sync: true,
    timezone: "Asia/Tokyo",
    refreshHour: 7,
  };
  const zhPrompt = wizard.buildAiPrompt(state, "zh");
  const enPrompt = wizard.buildAiPrompt(state, "en");
  assert.ok(zhPrompt.includes("CUSTOMIZE_WITH_AI.md"));
  assert.ok(zhPrompt.includes("#0f766e"));
  assert.ok(zhPrompt.includes("0 22 * * *"));
  assert.ok(enPrompt.includes("Read CUSTOMIZE_WITH_AI.md first"));
  assert.ok(enPrompt.includes("DeepSeek"));
  assert.ok(enPrompt.includes("Gemini"));

  const css = wizard.buildThemeCssSnippet(state);
  assert.ok(css.includes(":root {"));
  assert.ok(css.includes("--accent: #0f766e;"));

  const stepsZh = wizard.buildDeployChecklist(state, "zh");
  const stepsEn = wizard.buildDeployChecklist(state, "en");
  assert.ok(stepsZh.some((s) => s.includes("D1")));
  assert.ok(stepsEn.some((s) => s.includes("0 22 * * *")));
});

test("wizard validates custom RSS feeds and converts timezones to UTC cron", () => {
  assert.equal(wizard.validateCustomFeed({ name: "", category: "AI与工程", url: "https://a.com/rss" }).ok, false);
  assert.equal(wizard.validateCustomFeed({ name: "Bad", category: "Unknown", url: "https://a.com/rss" }).ok, false);
  assert.equal(wizard.validateCustomFeed({ name: "Bad", category: "AI与工程", url: "ftp://a.com/rss" }).ok, false);
  const ok = wizard.validateCustomFeed({ name: "My Feed", category: "AI与工程", url: "https://example.org/rss.xml" });
  assert.equal(ok.ok, true);
  assert.equal(ok.feed.url, "https://example.org/rss.xml");

  assert.equal(wizard.computeCronForTimezone("Asia/Shanghai", 7).cron, "0 23 * * *");
  assert.equal(wizard.computeCronForTimezone("Asia/Tokyo", 7).cron, "0 22 * * *");
  assert.equal(wizard.computeCronForTimezone("America/New_York", 7).cron, "0 12 * * *");
  assert.equal(wizard.computeCronForTimezone("UTC", 6).cron, "0 6 * * *");
});
