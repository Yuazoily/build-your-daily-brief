import { useMemo, useState } from "react";
import { Check, Copy, Download, Plus, Trash2 } from "lucide-react";
import { useAppState } from "../../context/AppStateContext";
import {
  buildBriefConfigYaml,
  computeUtcCron,
  TIMEZONE_OFFSETS,
  type StudioConfigState,
} from "../../lib/configYaml";
import { downloadTextFile } from "../../lib/storage";
import type { PublicConfig, ThemeId } from "../../types/brief";

export function StudioView() {
  const { brief, presets, effectiveConfig, setTheme, applyStarterScenario, applyConfigOverride } = useAppState();
  const [copied, setCopied] = useState(false);
  const [newCatId, setNewCatId] = useState("");
  const [newCatLabel, setNewCatLabel] = useState("");

  const [cfg, setCfg] = useState<StudioConfigState>(() => ({
    title: effectiveConfig?.site.title ?? "Daily Brief",
    tagline: effectiveConfig?.site.tagline ?? "零找资料、纯点击即用的每日语言精练与双语资讯",
    theme: effectiveConfig?.site.theme ?? "paper-ink",
    englishEnabled: effectiveConfig?.tracks.english.enabled ?? true,
    englishPreset: effectiveConfig?.tracks.english.preset ?? "toefl-2026",
    englishMinutes: effectiveConfig?.tracks.english.daily_minutes ?? 25,
    englishModules: effectiveConfig?.tracks.english.modules ?? {
      reading: true,
      word_completion: true,
      listening: true,
      sentence_builder: true,
      writing: true,
      speaking: true,
      external_vocab: true,
    },
    japaneseEnabled: effectiveConfig?.tracks.japanese.enabled ?? true,
    japanesePreset: effectiveConfig?.tracks.japanese.preset ?? "jlpt-n5",
    japaneseWeek: effectiveConfig?.tracks.japanese.week ?? 1,
    japaneseModules: effectiveConfig?.tracks.japanese.modules ?? {
      vocab_reading: true,
      grammar_builder: true,
      drill_translation: true,
      listening_phonetics: true,
      external_vocab: true,
    },
    reviewEnabled: effectiveConfig?.tracks.review.enabled ?? true,
    newsEnabled: effectiveConfig?.tracks.news.enabled ?? true,
    maxItemsPerCategory: effectiveConfig?.tracks.news.max_items_per_category ?? 5,
    marketTicker: effectiveConfig?.tracks.news.market_ticker ?? true,
    categories: presets?.default_categories ?? effectiveConfig?.tracks.news.categories ?? [],
    sources: presets?.default_sources ?? [],
    llmProvider: "deepseek",
    llmModel: "deepseek-chat",
    llmBaseUrl: "",
    audioEnabled: effectiveConfig?.audio.enabled ?? true,
    deployTarget: "github_pages",
    timezone: "Asia/Shanghai",
    refreshHour: 7,
    cloudflareProject: "my-daily-brief",
  }));

  const yamlText = useMemo(() => buildBriefConfigYaml(cfg), [cfg]);
  const cron = useMemo(() => computeUtcCron(cfg.timezone, cfg.refreshHour), [cfg.timezone, cfg.refreshHour]);

  const syncLivePreview = (next: StudioConfigState) => {
    setCfg(next);
    setTheme(next.theme);
    if (!effectiveConfig) return;
    const enMeta = presets?.english.find((p) => p.id === next.englishPreset) ?? null;
    const jpMeta = presets?.japanese.find((p) => p.id === next.japanesePreset) ?? null;
    const pub: PublicConfig = {
      ...effectiveConfig,
      site: { ...effectiveConfig.site, title: next.title, tagline: next.tagline, theme: next.theme },
      tracks: {
        english: { ...effectiveConfig.tracks.english, enabled: next.englishEnabled, preset: next.englishPreset, daily_minutes: next.englishMinutes, modules: next.englishModules, preset_meta: enMeta },
        japanese: { ...effectiveConfig.tracks.japanese, enabled: next.japaneseEnabled, preset: next.japanesePreset, week: next.japaneseWeek, modules: next.japaneseModules, preset_meta: jpMeta },
        review: { enabled: next.reviewEnabled },
        news: { ...effectiveConfig.tracks.news, enabled: next.newsEnabled, max_items_per_category: next.maxItemsPerCategory, market_ticker: next.marketTicker, categories: next.categories },
      },
      audio: { enabled: next.audioEnabled },
      deploy: { target: next.deployTarget, timezone: next.timezone },
    };
    applyConfigOverride(pub);
  };

  const addCategory = () => {
    const id = newCatId.trim().toLowerCase().replace(/[^a-z0-9-_]+/g, "-");
    const label = newCatLabel.trim();
    if (!id || !label || cfg.categories.some((c) => c.id === id)) return;
    syncLivePreview({
      ...cfg,
      categories: [...cfg.categories, { id, label, label_en: id }],
    });
    setNewCatId("");
    setNewCatLabel("");
  };

  if (!brief) return null;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">可视化配置向导（Studio）</h1>
        <p className="mt-1 text-sm text-[var(--db-ink-muted)]">
          改开关立即联动整个站点实时预览，右侧导出真正开箱即用的 <code className="font-mono text-xs">brief.config.yaml</code>，无需手改一行代码。
        </p>
      </div>

      {/* Starter Packs */}
      {presets?.starters?.length ? (
        <section className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
          {presets.starters.map((st) => (
            <button
              key={st.id}
              type="button"
              onClick={() => applyStarterScenario(st)}
              className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-3 text-left transition hover:border-[var(--db-accent)]"
            >
              <div className="text-xs font-semibold">{st.name_zh}</div>
              <div className="mt-1 text-[11px] text-[var(--db-ink-muted)]">~{st.daily_minutes} 分钟/天</div>
            </button>
          ))}
        </section>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Controls */}
        <div className="space-y-5 lg:col-span-7">
          {/* Tracks & Presets */}
          <section className="space-y-4 rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <h2 className="text-sm font-semibold">1. 学习模块与考试预设</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={cfg.englishEnabled}
                  onChange={(e) => syncLivePreview({ ...cfg, englishEnabled: e.target.checked })}
                />
                英语精练模块
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={cfg.japaneseEnabled}
                  onChange={(e) => syncLivePreview({ ...cfg, japaneseEnabled: e.target.checked })}
                />
                日语特训模块
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={cfg.reviewEnabled}
                  onChange={(e) => syncLivePreview({ ...cfg, reviewEnabled: e.target.checked })}
                />
                FSRS-5 间隔复习
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={cfg.newsEnabled}
                  onChange={(e) => syncLivePreview({ ...cfg, newsEnabled: e.target.checked })}
                />
                双语资讯外刊
              </label>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs">
                <span className="text-[var(--db-ink-muted)]">英语考试预设</span>
                <select
                  value={cfg.englishPreset}
                  disabled={!cfg.englishEnabled}
                  onChange={(e) => syncLivePreview({ ...cfg, englishPreset: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-2 text-sm"
                >
                  {(presets?.english ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name_zh} ({p.level})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-[var(--db-ink-muted)]">日语 JLPT 阶段</span>
                <select
                  value={cfg.japanesePreset}
                  disabled={!cfg.japaneseEnabled}
                  onChange={(e) => syncLivePreview({ ...cfg, japanesePreset: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-2 text-sm"
                >
                  {(presets?.japanese ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name_zh}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </section>

          {/* Theme */}
          <section className="space-y-3 rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <h2 className="text-sm font-semibold">2. 主题皮肤（点击即刻切换）</h2>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {([
                ["paper-ink", "纸墨极简"],
                ["warm-study", "暖纸护眼"],
                ["midnight", "暗夜模式"],
                ["sakura-zen", "浅樱和风"],
              ] as ReadonlyArray<[ThemeId, string]>).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => syncLivePreview({ ...cfg, theme: id })}
                  className={`rounded-xl border px-3 py-2 text-xs font-medium ${
                    cfg.theme === id ? "border-[var(--db-accent)] bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]" : "border-[var(--db-line)]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </section>

          {/* Free News Categories */}
          <section className="space-y-3 rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <h2 className="text-sm font-semibold">3. 自定义资讯分类（彻底告别写死 4 分类）</h2>
            <div className="flex flex-wrap gap-2">
              {cfg.categories.map((cat) => (
                <span key={cat.id} className="inline-flex items-center gap-1.5 rounded-full border border-[var(--db-line-strong)] bg-[var(--db-surface-2)] px-3 py-1 text-xs">
                  {cat.label}
                  <code className="text-[10px] text-[var(--db-ink-muted)]">{cat.id}</code>
                  {cfg.categories.length > 1 && (
                    <button
                      type="button"
                      aria-label={`删除分类 ${cat.label}`}
                      onClick={() =>
                        syncLivePreview({ ...cfg, categories: cfg.categories.filter((c) => c.id !== cat.id) })
                      }
                      className="text-[var(--db-ink-muted)] hover:text-[var(--db-err)]"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  )}
                </span>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                placeholder="分类 ID (如 medicine)"
                value={newCatId}
                onChange={(e) => setNewCatId(e.target.value)}
                className="flex-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-1.5 text-xs"
              />
              <input
                type="text"
                placeholder="显示名 (如 临床医学)"
                value={newCatLabel}
                onChange={(e) => setNewCatLabel(e.target.value)}
                className="flex-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-1.5 text-xs"
              />
              <button
                type="button"
                onClick={addCategory}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line-strong)] px-3 py-1.5 text-xs font-medium hover:border-[var(--db-accent)]"
              >
                <Plus className="h-3.5 w-3.5" />
                添加分类
              </button>
            </div>
          </section>

          {/* LLM & Two-Tier Cloud Deployment */}
          <section className="space-y-3 rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <h2 className="text-sm font-semibold">4. 大模型与两档云端自动部署</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs">
                <span className="text-[var(--db-ink-muted)]">AI 服务商</span>
                <select
                  value={cfg.llmProvider}
                  onChange={(e) => setCfg({ ...cfg, llmProvider: e.target.value as StudioConfigState["llmProvider"] })}
                  className="mt-1 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-2 text-sm"
                >
                  <option value="deepseek">DeepSeek（性价比首选）</option>
                  <option value="openai_compatible">通用 OpenAI 协议（OpenRouter / 硅基流动 / 中转 / 本地）</option>
                  <option value="gemini">Google Gemini 原生</option>
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-[var(--db-ink-muted)]">模型名称</span>
                <input
                  type="text"
                  value={cfg.llmModel}
                  onChange={(e) => setCfg({ ...cfg, llmModel: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-2 text-sm"
                />
              </label>
              {cfg.llmProvider === "openai_compatible" && (
                <label className="block text-xs sm:col-span-2">
                  <span className="text-[var(--db-ink-muted)]">自定义 Base URL（例如 https://openrouter.ai/api/v1）</span>
                  <input
                    type="url"
                    value={cfg.llmBaseUrl}
                    onChange={(e) => setCfg({ ...cfg, llmBaseUrl: e.target.value })}
                    placeholder="https://api.openai.com/v1"
                    className="mt-1 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-2 text-sm"
                  />
                </label>
              )}
              <label className="block text-xs">
                <span className="text-[var(--db-ink-muted)]">云端托管档位</span>
                <select
                  value={cfg.deployTarget}
                  onChange={(e) => setCfg({ ...cfg, deployTarget: e.target.value as StudioConfigState["deployTarget"] })}
                  className="mt-1 w-full rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2.5 py-2 text-sm"
                >
                  <option value="github_pages">方案一：纯 GitHub Pages 云端自动（3 分钟零成本）</option>
                  <option value="cloudflare_pages">方案二：Cloudflare 完整版（含多端同步 + AI 精批）</option>
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-[var(--db-ink-muted)]">时区与每日刷新时间（cron: {cron}）</span>
                <div className="mt-1 flex gap-1.5">
                  <select
                    value={cfg.timezone}
                    onChange={(e) => setCfg({ ...cfg, timezone: e.target.value })}
                    className="flex-1 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2 py-2 text-xs"
                  >
                    {TIMEZONE_OFFSETS.map((tz) => (
                      <option key={tz.id} value={tz.id}>
                        {tz.label}
                      </option>
                    ))}
                  </select>
                  <select
                    value={cfg.refreshHour}
                    onChange={(e) => setCfg({ ...cfg, refreshHour: Number(e.target.value) })}
                    className="w-20 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-bg)] px-2 py-2 text-xs"
                  >
                    {Array.from({ length: 24 }, (_, h) => (
                      <option key={h} value={h}>
                        {String(h).padStart(2, "0")}:00
                      </option>
                    ))}
                  </select>
                </div>
              </label>
            </div>
          </section>
        </div>

        {/* Live YAML Output */}
        <aside className="lg:col-span-5">
          <div className="sticky top-5 space-y-3 rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">实时生成的 brief.config.yaml</h2>
              <span className="font-mono text-[10px] text-[var(--db-ink-muted)]">{cron}</span>
            </div>
            <pre className="max-h-[420px] overflow-auto rounded-xl border border-[var(--db-line)] bg-[var(--db-bg)] p-3 font-mono text-[11px] leading-relaxed text-[var(--db-ink)]">
              {yamlText}
            </pre>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => downloadTextFile("brief.config.yaml", yamlText, "application/x-yaml")}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-[var(--db-ink)] px-3 py-2 text-xs font-medium text-[var(--db-bg)]"
              >
                <Download className="h-3.5 w-3.5" />
                下载 brief.config.yaml
              </button>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(yamlText);
                  setCopied(true);
                  window.setTimeout(() => setCopied(false), 1800);
                }}
                className="inline-flex items-center gap-1 rounded-xl border border-[var(--db-line-strong)] px-3 py-2 text-xs font-medium"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-[var(--db-ok)]" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "已复制" : "复制"}
              </button>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
