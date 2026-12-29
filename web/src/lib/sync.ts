import type { SyncState } from "../types/brief";
import type { LocalStoreData } from "./storage";

/**
 * Optional Cloudflare D1 cloud sync probe & graceful local fallback.
 * On pure GitHub Pages deployments (Tier 1), /api/sync returns 404 — we silently stay in local mode.
 */
export async function probeCloudSync(isDemo: boolean): Promise<SyncState> {
  if (isDemo) {
    return { mode: "local", status: "idle" };
  }
  try {
    const resp = await fetch("./api/sync?probe=1", { method: "GET" });
    const ct = resp.headers.get("content-type") || "";
    if (!resp.ok || !ct.includes("application/json")) {
      return { mode: "local", status: "idle" };
    }
    return {
      mode: "cloud",
      status: "synced",
      last_synced_at: new Date().toISOString(),
    };
  } catch {
    return { mode: "local", status: "idle" };
  }
}

export async function pushCloudSync(store: LocalStoreData, date: string): Promise<boolean> {
  try {
    const resp = await fetch("./api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        date,
        tasks: store.tasksByDate[date] ?? {},
        review_cards: store.reviewCards,
        bookmarks: store.bookmarks,
        read_articles: store.readArticles,
      }),
    });
    return resp.ok;
  } catch {
    return false;
  }
}
