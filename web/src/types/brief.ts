/**
 * Daily Brief v2 — Shared TypeScript contract mirroring engine/schema.py and real engine outputs.
 */

export type ThemeId = "paper-ink" | "warm-study" | "midnight" | "sakura-zen";
export type BriefMode = "live" | "demo" | "fallback";
export type DeployTarget = "github_pages" | "cloudflare_pages";
export type TrackKey = "english" | "japanese";
export type AppTab = "today" | "english" | "japanese" | "review" | "news" | "studio";

export interface ScoreScale {
  enabled: boolean;
  label: string;
  min: number;
  max: number;
  target: string;
}

export interface EnglishPresetMeta {
  id: string;
  name: string;
  name_zh: string;
  level: string;
  score_scale: ScoreScale;
  writing_rubric_label: string;
  task_labels: Record<string, string>;
}

export interface JapanesePresetMeta {
  id: string;
  tier: "N5" | "N4" | "N3";
  legacy_level: string;
  name: string;
  name_zh: string;
  supports_weeks: boolean;
  reading_char_range: string;
  task_labels: Record<string, string>;
}

export interface StarterPresetMeta {
  id: string;
  name: string;
  name_zh: string;
  description: string;
  description_zh: string;
  daily_minutes: number;
  patch: Record<string, unknown>;
}

export interface PresetsManifest {
  english: EnglishPresetMeta[];
  japanese: JapanesePresetMeta[];
  starters: StarterPresetMeta[];
  default_categories: NewsCategory[];
  default_sources: FeedSourceDef[];
}

export interface FeedSourceDef {
  name: string;
  url: string;
  category: string;
  limit?: number;
  enabled?: boolean;
  include_keywords?: string[];
  exclude_keywords?: string[];
}

export interface NewsCategory {
  id: string;
  label: string;
  label_en: string;
}

export interface ExternalVocabMeta {
  label: string;
  title: string;
  desc: string;
}

export interface EnglishSubModules {
  reading: boolean;
  word_completion: boolean;
  listening: boolean;
  sentence_builder: boolean;
  writing: boolean;
  speaking: boolean;
  external_vocab: boolean;
}

export interface JapaneseSubModules {
  vocab_reading: boolean;
  grammar_builder: boolean;
  drill_translation: boolean;
  listening_phonetics: boolean;
  external_vocab: boolean;
}

export interface PublicConfig {
  version: number;
  site: {
    title: string;
    tagline: string;
    theme: ThemeId;
    locale: string;
  };
  tracks: {
    english: {
      enabled: boolean;
      preset: string;
      daily_minutes: number;
      modules: EnglishSubModules;
      external_vocab: ExternalVocabMeta;
      preset_meta: EnglishPresetMeta | null;
    };
    japanese: {
      enabled: boolean;
      preset: string;
      week: number;
      modules: JapaneseSubModules;
      external_vocab: ExternalVocabMeta;
      preset_meta: JapanesePresetMeta | null;
    };
    review: {
      enabled: boolean;
    };
    news: {
      enabled: boolean;
      max_items_per_category: number;
      market_ticker: boolean;
      categories: NewsCategory[];
    };
  };
  audio: {
    enabled: boolean;
  };
  deploy: {
    target: DeployTarget;
    timezone: string;
  };
}

export interface BriefMeta {
  build_sha: string;
  content_signature: string;
  study_source: string;
  validation_status: string;
}

export interface DailyTaskDef {
  key: string;
  track: TrackKey;
  label: string;
  desc?: string;
  tab: string;
  subtab: string;
  external: boolean;
}

export interface QuizQuestion {
  question_type?: string;
  question: string;
  options: string[];
  answer_index: number;
  answer_letter?: string;
  paragraph_ref?: string;
  evidence_quote?: string;
  explanation_cn: string;
}

export interface ReadingPassage {
  task_type?: string;
  title: string;
  topic_cn?: string;
  paragraphs?: string[];
  texts?: Array<{
    id?: string;
    kind_label?: string;
    title?: string;
    meta?: string;
    body: string;
  }>;
}

export interface WordCompletionSegment {
  type: "text" | "blank";
  text?: string;
  id?: number;
  prefix?: string;
  answer?: string;
  full_word?: string;
  length?: number;
}

export interface WordCompletionDrill {
  title_cn: string;
  instruction_cn: string;
  segments: WordCompletionSegment[];
  total_blanks: number;
}

export interface SentenceBuilderItem {
  context_en?: string;
  prompt_en?: string;
  context_cn?: string;
  fixed_prefix?: string;
  fixed_suffix?: string;
  punctuation?: string;
  chunks: string[];
  distractor?: string;
  answer: string[];
  explanation_cn: string;
}

export interface WritingTask {
  task_type?: string;
  topic?: string;
  email_scenario?: {
    recipient?: string;
    subject_cn?: string;
    goals_cn?: string[];
  };
  cn_prompt: string;
  hints?: string[];
  vocab_hints?: string[];
  reference_en: string;
  skeleton_patterns?: string[];
  lego_blocks?: Array<string | Record<string, string>>;
  pitfalls_cn?: string;
}

export interface SpeakingInterviewQuestion {
  id: number | string;
  question_en?: string;
  question?: string;
  intent_cn?: string;
  sample_points_cn?: string[];
  audio_path?: string;
}

export interface SpeakingInterview {
  topic_en: string;
  topic_cn: string;
  questions: SpeakingInterviewQuestion[];
}

export interface SpeakingRepeatItem {
  id: number | string;
  text: string;
  wc?: number;
  audio_path?: string;
}

export interface EnglishListeningData {
  part?: string;
  part_label?: string;
  title: string;
  scenario_cn?: string;
  audio_path?: string;
  speakers?: Array<{ id: string; name: string; gender: string }>;
  accent_summary?: string;
  keywords?: string[];
  lines: Array<{ speaker: string; text: string; pause_after?: string }>;
}

export interface ExtensiveItem {
  title: string;
  source: string;
  level?: string;
  minutes?: number;
  url: string;
  media_type?: string;
  summary?: string;
}

export interface EnglishModuleData {
  reading_passage?: ReadingPassage;
  reading_quiz?: QuizQuestion[];
  reading_word_completion?: WordCompletionDrill;
  writing_blocks?: Array<{ pattern: string; meaning_cn: string; example: string }>;
  listening?: EnglishListeningData;
  listening_quiz?: QuizQuestion[];
  listening_collocations?: Array<{ chunk: string; meaning_cn: string; example: string }>;
  sentence_builder?: SentenceBuilderItem[];
  writing?: WritingTask;
  speaking_interview?: SpeakingInterview;
  speaking_repeat?: SpeakingRepeatItem[];
  extensive_listening?: ExtensiveItem[];
  extensive_reading?: ExtensiveItem[];
}

export interface RubySegment {
  text: string;
  ruby?: string;
}

export interface JpVocabItem {
  kind: string;
  sentence_jp: string;
  target_word: string;
  options: string[];
  answer_index: number;
  answer_letter?: string;
  explanation_cn: string;
}

export interface JpReadingData {
  task_type?: string;
  title: string;
  scene_cn?: string;
  body_jp: string;
  segments?: RubySegment[];
  info_rows?: Array<{ label: string; value: string }>;
  translation_cn?: string;
  questions: QuizQuestion[];
}

export interface JpBuilderItem {
  cn_prompt: string;
  prefix_jp: string;
  chunks: string[];
  suffix_jp: string;
  star_index: number;
  accepted_orders?: string[][];
  valid_orders_note_cn?: string;
  grammar_tip_cn?: string;
  options?: string[];
  answer_index: number;
}

export interface JpClozeBlank {
  options: string[];
  answer: string;
  answer_index?: number;
  answer_letter?: string;
  image_tip_cn?: string;
}

export interface JpClozeItem {
  cn_prompt: string;
  template_jp: string;
  blanks: JpClozeBlank[];
}

export interface JpTranslationItem {
  cn_prompt: string;
  hints?: string[];
  polite_jp: string;
  polite_kana?: string;
  casual_jp?: string;
  particle_breakdown_cn?: string;
  audio_path?: string;
}

export interface JpDialogueLine {
  speaker: string;
  jp_plain: string;
  segments?: RubySegment[];
  cn?: string;
  note_cn?: string;
  audio_path?: string;
}

export interface JpDialogueData {
  title: string;
  scene_cn?: string;
  level?: string;
  audio_path?: string;
  lines: JpDialogueLine[];
  questions: QuizQuestion[];
  particles?: Array<{ particle: string; tip_cn: string }>;
}

export interface JpPhoneticItem {
  pair_type: string;
  target_word: string;
  target_kana: string;
  target_meaning: string;
  distractor_word: string;
  distractor_kana: string;
  distractor_meaning: string;
  sample_sentence?: string;
  sample_word?: string;
  sample_cn?: string;
  tip_cn?: string;
  target_audio_path?: string;
  distractor_audio_path?: string;
  sample_audio_path?: string;
  audio_path?: string;
}

export interface JpQuickResponseItem {
  speaker_gender?: string;
  prompt_jp: string;
  prompt_kana?: string;
  prompt_cn?: string;
  options: string[];
  options_kana?: string[];
  answer_index: number;
  answer_letter?: string;
  explanation_cn?: string;
  audio_path?: string;
  option_audio_paths?: string[];
}

export interface JapaneseModuleData {
  stage?: {
    tier?: string;
    week?: number;
    label?: string;
    focus_cn?: string;
    [key: string]: unknown;
  };
  listening_mode?: string;
  vocab?: JpVocabItem[];
  reading?: JpReadingData;
  builder?: JpBuilderItem[];
  particle_cloze?: JpClozeItem[];
  translation?: JpTranslationItem[];
  dialogue?: JpDialogueData;
  phonetics?: JpPhoneticItem[];
  quick_response?: JpQuickResponseItem[];
}

export interface JpVerbEntry {
  dict: string;
  kana: string;
  cn: string;
  grp: string | number;
  masu: string;
  masen: string;
  mashita: string;
  te: string;
  nai: string;
  ta: string;
  potential?: string;
  volitional?: string;
  ba?: string;
  passive?: string;
  causative?: string;
}

export interface JpAdjEntry {
  word: string;
  cn: string;
  kind: string;
  pres: string;
  neg: string;
  past: string;
  pastNeg: string;
}

export interface JpBanksData {
  verbs: JpVerbEntry[];
  adjectives: JpAdjEntry[];
}

export interface NewsArticle {
  id: number;
  url_key: string;
  title_key?: string;
  category: string;
  source: string;
  url: string;
  published_at: string;
  title: string;
  original_title?: string;
  display_title: string;
  translated_title?: string;
  summary: string;
  original_summary?: string;
  display_summary: string;
  translated_summary?: string;
  why_it_matters?: string;
  key_terms?: string[];
}

export interface MacroTickerItem {
  label: string;
  price: number;
  change_percent: number;
}

export interface MacroMarketSnapshot {
  as_of: string;
  macro: Record<string, MacroTickerItem>;
}

export interface NewsModuleData {
  categories: NewsCategory[];
  articles: NewsArticle[];
  market: MacroMarketSnapshot | null;
}

export interface BriefPayload {
  schema_version: 2;
  date: string;
  generated_at: string;
  mode: BriefMode;
  config: PublicConfig;
  meta: BriefMeta;
  today: {
    tasks: DailyTaskDef[];
    takeaways: string[];
  };
  english?: EnglishModuleData;
  japanese?: JapaneseModuleData;
  news?: NewsModuleData;
}

export interface FSRSState {
  fsrs_stability: number;
  fsrs_difficulty: number;
  fsrs_reps: number;
  fsrs_lapses: number;
  last_review_date: string;
}

export interface ReviewCardPayload {
  type: "mcq" | "builder" | "cloze" | "cw" | "drill" | "flashcard";
  options?: string[];
  answer?: string;
  prefix?: string;
  suffix?: string;
  chunks?: string[];
  star_index?: number;
  blanks?: Array<{ options: string[]; answer: string }>;
  template_jp?: string;
}

export interface ReviewCard {
  id: string;
  kind: "english" | "japanese" | "news";
  source_date: string;
  prompt: string;
  reference: string;
  reference_kana?: string;
  hint_note?: string;
  user_draft?: string;
  completed_date: string;
  next_review_date: string;
  interval_days: number;
  passed_count: number;
  archived: boolean;
  card_type?: string;
  sub_kind?: string;
  card_payload?: ReviewCardPayload;
  fsrs_stability: number;
  fsrs_difficulty: number;
  fsrs_reps: number;
  fsrs_lapses: number;
  last_review_date: string;
  updated_at: string;
}

export interface SyncState {
  mode: "local" | "cloud";
  status: "idle" | "syncing" | "synced" | "error";
  last_synced_at?: string;
}
