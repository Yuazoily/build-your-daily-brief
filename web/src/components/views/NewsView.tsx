import { useState } from "react";
import { Bookmark, Check, Download, ExternalLink } from "lucide-react";
import { useAppState } from "../../context/AppStateContext";
import { downloadTextFile } from "../../lib/storage";

export function NewsView() {
  const { brief, effectiveConfig, store, toggleBookmark, toggleReadArticle, addReviewCard } = useAppState();
  const [catFilter, setCatFilter] = useState<string>("all");
  const [viewMode, setViewMode] = useState<"zh" | "bilingual" | "en">("zh");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [notice, setNotice] = useState("");

  if (!brief || !effectiveConfig || !brief.news) {
    return <div className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] p-6 text-sm text-[var(--db-ink-muted)]">当前未启用双语资讯模块。</div>;
  }

  const { categories, articles, market } = brief.news;
  const catLabelMap = new Map(categories.map((c) => [c.id, c.label]));
  const bookmarkedCount = articles.filter((a) => store.bookmarks[a.url_key]).length;

  const visible = articles.filter((a) => {
    if (catFilter === "saved" && !store.bookmarks[a.url_key]) return false;
    if (catFilter !== "all" && catFilter !== "saved" && a.category !== catFilter) return false;
    if (unreadOnly && store.readArticles[a.url_key]) return false;
    return true;
  });

  const exportMarkdown = () => {
    const saved = articles.filter((a) => store.bookmarks[a.url_key]);
    if (!saved.length) {
      setNotice("还没有收藏的文章可导出。");
      window.setTimeout(() => setNotice(""), 2000);
      return;
    }
    const md = [
      `# Daily Brief 收藏摘录 (${brief.date})`,
      "",
      ...saved.map(
        (a) =>
          `## [${a.display_title}](${a.url})\n- 来源：${a.source} | 分类：${catLabelMap.get(a.category) ?? a.category}\n- 摘要：${a.display_summary}\n${a.original_title && a.original_title !== a.display_title ? `- 原文标题：${a.original_title}\n` : ""}`,
      ),
    ].join("\n");
    downloadTextFile(`daily-brief-bookmarks-${brief.date}.md`, md, "text/markdown;charset=utf-8");
    setNotice(`已导出 ${saved.length} 篇收藏 Markdown`);
    window.setTimeout(() => setNotice(""), 2000);
  };

  return (
    <div className="space-y-5">
      {/* Macro Market Ticker */}
      {effectiveConfig.tracks.news.market_ticker && market?.macro && Object.keys(market.macro).length > 0 && (
        <section className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          {Object.entries(market.macro).map(([key, item]) => {
            const up = item.change_percent >= 0;
            return (
              <div key={key} className="rounded-xl border border-[var(--db-line)] bg-[var(--db-surface)] px-3.5 py-2.5">
                <div className="text-[11px] text-[var(--db-ink-muted)]">{item.label}</div>
                <div className="mt-0.5 font-mono text-base font-semibold">
                  {key.includes("cny") ? item.price.toFixed(4) : item.price.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </div>
                <div className={`font-mono text-[11px] ${up ? "text-[var(--db-err)]" : "text-[var(--db-ok)]"}`}>
                  {up ? "+" : ""}
                  {item.change_percent}%
                </div>
              </div>
            );
          })}
        </section>
      )}

      {/* Takeaways */}
      {brief.today.takeaways.length > 0 && (
        <section className="rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">今日 3 分钟脉络</h2>
            <span className="text-[11px] text-[var(--db-ink-muted)]">Today&apos;s Takeaways</span>
          </div>
          <ol className="mt-2.5 space-y-1.5 text-sm leading-relaxed text-[var(--db-ink)]">
            {brief.today.takeaways.map((t, i) => (
              <li key={i} className="flex gap-2">
                <span className="font-mono text-xs font-semibold text-[var(--db-accent)]">{i + 1}.</span>
                <span>{t}</span>
              </li>
            ))}
          </ol>
        </section>
      )}

      {/* Dynamic Category Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setCatFilter("all")}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
              catFilter === "all" ? "border-[var(--db-ink)] bg-[var(--db-ink)] text-[var(--db-bg)]" : "border-[var(--db-line)] bg-[var(--db-surface)] text-[var(--db-ink-muted)]"
            }`}
          >
            全部 ({articles.length})
          </button>
          {categories.map((cat) => {
            const cnt = articles.filter((a) => a.category === cat.id).length;
            return (
              <button
                key={cat.id}
                type="button"
                onClick={() => setCatFilter(cat.id)}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                  catFilter === cat.id
                    ? "border-[var(--db-accent)] bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]"
                    : "border-[var(--db-line)] bg-[var(--db-surface)] text-[var(--db-ink-muted)]"
                }`}
              >
                {cat.label} ({cnt})
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => setCatFilter("saved")}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
              catFilter === "saved"
                ? "border-[var(--db-warn)] bg-[var(--db-warn-soft)] text-[var(--db-warn)]"
                : "border-[var(--db-line)] bg-[var(--db-surface)] text-[var(--db-ink-muted)]"
            }`}
          >
            已收藏 ({bookmarkedCount})
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex rounded-lg border border-[var(--db-line)] bg-[var(--db-surface)] p-0.5 text-[11px]">
            {([
              ["zh", "中文"],
              ["bilingual", "双语"],
              ["en", "原文"],
            ] as const).map(([m, label]) => (
              <button
                key={m}
                type="button"
                onClick={() => setViewMode(m)}
                className={`rounded px-2 py-1 font-medium ${viewMode === m ? "bg-[var(--db-surface-2)] text-[var(--db-ink)]" : "text-[var(--db-ink-muted)]"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => setUnreadOnly((v) => !v)}
            className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium ${
              unreadOnly ? "border-[var(--db-accent)] bg-[var(--db-accent-soft)] text-[var(--db-accent-ink)]" : "border-[var(--db-line)] text-[var(--db-ink-muted)]"
            }`}
          >
            只看未读
          </button>
          <button
            type="button"
            onClick={exportMarkdown}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line)] px-2.5 py-1 text-[11px] font-medium text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
          >
            <Download className="h-3 w-3" />
            导出 MD
          </button>
        </div>
      </div>

      {notice && <div className="text-xs font-medium text-[var(--db-ok)]">{notice}</div>}

      {/* Article Cards */}
      <div className="grid gap-4 md:grid-cols-2">
        {visible.map((art) => {
          const saved = Boolean(store.bookmarks[art.url_key]);
          const read = Boolean(store.readArticles[art.url_key]);
          return (
            <article
              key={art.url_key}
              className={`flex flex-col rounded-2xl border border-[var(--db-line)] bg-[var(--db-surface)] p-5 transition ${
                read ? "opacity-75" : ""
              }`}
            >
              <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--db-ink-muted)]">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-[var(--db-surface-2)] px-1.5 py-0.5 font-medium text-[var(--db-ink)]">
                    {catLabelMap.get(art.category) ?? art.category}
                  </span>
                  <span>{art.source}</span>
                </div>
                <span className="font-mono">{art.published_at?.slice(5, 16).replace("T", " ")}</span>
              </div>

              <h3 className="mt-2.5 text-base font-semibold leading-snug">
                {viewMode === "en" ? art.title : art.display_title}
              </h3>
              {viewMode === "bilingual" && art.title !== art.display_title && (
                <div className="mt-1 font-serif text-xs text-[var(--db-ink-muted)]">{art.title}</div>
              )}

              <p className="mt-2 text-sm leading-relaxed text-[var(--db-ink-muted)]">
                {viewMode === "en" ? art.summary : art.display_summary}
              </p>
              {viewMode === "bilingual" && art.summary !== art.display_summary && (
                <p className="mt-1 font-serif text-xs text-[var(--db-ink-muted)]/85">{art.summary}</p>
              )}

              {art.why_it_matters && (
                <div className="mt-2.5 rounded-lg bg-[var(--db-surface-2)]/60 px-3 py-1.5 text-xs text-[var(--db-ink)]">
                  <span className="font-medium text-[var(--db-accent-ink)]">要点：</span>
                  {art.why_it_matters}
                </div>
              )}

              {art.key_terms?.length ? (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {art.key_terms.map((term, ti) => (
                    <button
                      key={ti}
                      type="button"
                      title="点击加入 FSRS 复习"
                      onClick={() => {
                        const [front, ...rest] = term.split("·");
                        const ok = addReviewCard({
                          id: `news-term-${art.url_key}-${ti}`,
                          kind: "news",
                          source_date: brief.date,
                          prompt: front.trim(),
                          reference: rest.join("·").trim() || term,
                          hint_note: `来自《${art.display_title}》`,
                        });
                        setNotice(ok ? `已收藏术语：${front.trim()}` : "该术语已在复习队列中");
                        window.setTimeout(() => setNotice(""), 2000);
                      }}
                      className="rounded-md border border-[var(--db-line)] bg-[var(--db-surface-2)]/60 px-2 py-0.5 text-[11px] text-[var(--db-ink-muted)] hover:border-[var(--db-accent)] hover:text-[var(--db-accent)]"
                    >
                      + {term}
                    </button>
                  ))}
                </div>
              ) : null}

              <div className="mt-auto flex items-center justify-between gap-2 pt-4 text-xs">
                <a
                  href={art.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={() => toggleReadArticle(art.url_key, true)}
                  className="inline-flex items-center gap-1 font-medium text-[var(--db-accent)] hover:underline"
                >
                  阅读原文
                  <ExternalLink className="h-3 w-3" />
                </a>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => toggleBookmark(art.url_key)}
                    className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 ${
                      saved ? "border-[var(--db-warn)] bg-[var(--db-warn-soft)] text-[var(--db-warn)]" : "border-[var(--db-line)] text-[var(--db-ink-muted)]"
                    }`}
                  >
                    <Bookmark className={`h-3 w-3 ${saved ? "fill-current" : ""}`} />
                    {saved ? "已收藏" : "收藏"}
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleReadArticle(art.url_key)}
                    className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 ${
                      read ? "border-[var(--db-ok)] bg-[var(--db-ok-soft)] text-[var(--db-ok)]" : "border-[var(--db-line)] text-[var(--db-ink-muted)]"
                    }`}
                  >
                    <Check className="h-3 w-3" />
                    {read ? "已读" : "标记已读"}
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
