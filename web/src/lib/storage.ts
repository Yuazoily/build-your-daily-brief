import type { ReviewCard, ThemeId } from "../types/brief";

export interface LocalStoreData {
  version: 2;
  theme?: ThemeId;
  tasksByDate: Record<string, Record<string, boolean>>;
  streakDates: string[];
  quizAnswers: Record<string, Record<string, number>>;
  cwAnswers: Record<string, Record<string, string>>;
  cwChecked: Record<string, boolean>;
  enBuilderDone: Record<string, Record<string, boolean>>;
  jpBuilderDone: Record<string, Record<string, boolean>>;
  jpClozeDone: Record<string, Record<string, boolean>>;
  phonAnswers: Record<string, Record<string, number>>;
  drafts: Record<string, string>;
  transDone: Record<string, Record<string, boolean>>;
  reviewCards: ReviewCard[];
  bookmarks: Record<string, boolean>;
  readArticles: Record<string, boolean>;
  updatedAt: string;
}

const STORAGE_KEY = "daily_brief_v2_state";

export function createEmptyLocalStore(): LocalStoreData {
  return {
    version: 2,
    tasksByDate: {},
    streakDates: [],
    quizAnswers: {},
    cwAnswers: {},
    cwChecked: {},
    enBuilderDone: {},
    jpBuilderDone: {},
    jpClozeDone: {},
    phonAnswers: {},
    drafts: {},
    transDone: {},
    reviewCards: [],
    bookmarks: {},
    readArticles: {},
    updatedAt: new Date().toISOString(),
  };
}

export function loadLocalStore(): LocalStoreData {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return createEmptyLocalStore();
    const parsed = JSON.parse(raw) as Partial<LocalStoreData>;
    if (!parsed || typeof parsed !== "object") return createEmptyLocalStore();
    return {
      ...createEmptyLocalStore(),
      ...parsed,
      version: 2,
      reviewCards: Array.isArray(parsed.reviewCards) ? parsed.reviewCards : [],
      streakDates: Array.isArray(parsed.streakDates) ? parsed.streakDates : [],
    };
  } catch {
    return createEmptyLocalStore();
  }
}

export function saveLocalStore(data: LocalStoreData): void {
  try {
    const stamped = { ...data, updatedAt: new Date().toISOString() };
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(stamped));
  } catch {
    // ignore storage quota errors gracefully
  }
}

export function exportBackupJson(data: LocalStoreData): string {
  return JSON.stringify(data, null, 2);
}

export function parseBackupJson(rawText: string): LocalStoreData | null {
  try {
    const parsed = JSON.parse(rawText) as Partial<LocalStoreData>;
    if (!parsed || typeof parsed !== "object" || parsed.version !== 2) return null;
    return {
      ...createEmptyLocalStore(),
      ...parsed,
      version: 2,
      reviewCards: Array.isArray(parsed.reviewCards) ? parsed.reviewCards : [],
      streakDates: Array.isArray(parsed.streakDates) ? parsed.streakDates : [],
    };
  } catch {
    return null;
  }
}

export function downloadTextFile(filename: string, content: string, mime = "text/plain;charset=utf-8"): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 500);
}
