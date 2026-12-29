import { describe, expect, it } from "vitest";
import yaml from "js-yaml";
import { buildAnkiTsv, createReviewCard, previewFsrsIntervals, scheduleFsrsCard } from "../fsrs";
import { buildBriefConfigYaml, computeUtcCron, type StudioConfigState } from "../configYaml";

describe("FSRS-5 scheduler & Anki export", () => {
  it("computes increasing monotonic intervals for a new card", () => {
    const card = createReviewCard({
      id: "c1",
      kind: "english",
      source_date: "2026-12-29",
      prompt: "active recall",
      reference: "主动回忆",
    });
    const p = previewFsrsIntervals(card, "2026-12-29");
    expect(p[1].interval_days).toBe(1);
    expect(p[2].interval_days).toBeGreaterThanOrEqual(1);
    expect(p[3].interval_days).toBeGreaterThanOrEqual(p[2].interval_days);
    expect(p[4].interval_days).toBeGreaterThanOrEqual(p[3].interval_days);

    const rated = scheduleFsrsCard(card, 3, "2026-12-29");
    expect(rated.fsrs_reps).toBe(1);
    expect(rated.fsrs_stability).toBeGreaterThan(0);
    expect(rated.passed_count).toBe(1);
  });

  it("exports valid Anki TSV ignoring archived cards", () => {
    const active = createReviewCard({
      id: "a1",
      kind: "japanese",
      source_date: "2026-12-29",
      prompt: "毎日",
      reference: "まいにち",
      hint_note: "每天",
    });
    const archived = { ...active, id: "a2", archived: true };
    const { tsv, count } = buildAnkiTsv([active, archived]);
    expect(count).toBe(1);
    expect(tsv).toContain("毎日\tまいにち");
    expect(tsv).toContain("daily-brief japanese");
  });
});

describe("Studio YAML generator", () => {
  it("computes UTC cron correctly across timezones", () => {
    expect(computeUtcCron("Asia/Shanghai", 7)).toBe("0 23 * * *");
    expect(computeUtcCron("Asia/Tokyo", 8)).toBe("0 23 * * *");
    expect(computeUtcCron("UTC", 7)).toBe("0 7 * * *");
  });

  it("emits valid v2 brief.config.yaml matching Python schema", () => {
    const state: StudioConfigState = {
      title: "My Prep Hub",
      tagline: "Click to study",
      theme: "warm-study",
      englishEnabled: true,
      englishPreset: "ielts",
      englishMinutes: 30,
      englishModules: {
        reading: true,
        word_completion: true,
        listening: true,
        sentence_builder: true,
        writing: true,
        speaking: false,
        external_vocab: true,
      },
      japaneseEnabled: false,
      japanesePreset: "jlpt-n5",
      japaneseWeek: 1,
      japaneseModules: {
        vocab_reading: true,
        grammar_builder: true,
        drill_translation: true,
        listening_phonetics: true,
        external_vocab: true,
      },
      reviewEnabled: true,
      newsEnabled: true,
      maxItemsPerCategory: 4,
      marketTicker: false,
      categories: [{ id: "medicine", label: "临床医学", label_en: "Medicine" }],
      sources: [
        { name: "Med Feed", url: "https://example.com/med.xml", category: "medicine" },
        { name: "Orphan Feed", url: "https://example.com/old.xml", category: "removed-cat" },
      ],
      llmProvider: "openai_compatible",
      llmModel: "gpt-4o-mini",
      llmBaseUrl: "https://openrouter.ai/api/v1",
      audioEnabled: true,
      deployTarget: "github_pages",
      timezone: "Asia/Shanghai",
      refreshHour: 7,
      cloudflareProject: "my-daily-brief",
    };
    const yamlText = buildBriefConfigYaml(state);
    const parsed = yaml.load(yamlText) as Record<string, any>;
    expect(parsed.version).toBe(2);
    expect(parsed.tracks.english.preset).toBe("ielts");
    expect(parsed.tracks.japanese.enabled).toBe(false);
    expect(parsed.tracks.news.sources).toHaveLength(1);
    expect(parsed.tracks.news.sources[0].category).toBe("medicine");
    expect(parsed.llm.provider).toBe("openai_compatible");
  });
});
