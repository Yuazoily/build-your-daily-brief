from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from .util import to_utc_iso, utc_now

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_key TEXT NOT NULL UNIQUE,
    title_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    category TEXT NOT NULL,
    published_at TEXT,
    translated_title TEXT NOT NULL DEFAULT '',
    translated_summary TEXT NOT NULL DEFAULT '',
    translation_provider TEXT NOT NULL DEFAULT '',
    last_shown_date TEXT NOT NULL DEFAULT '',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_articles_category_published
ON articles(category, published_at DESC);

CREATE TABLE IF NOT EXISTS site_runs (
    run_date TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    article_count INTEGER NOT NULL DEFAULT 0,
    refreshed_at TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    published INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS learning_history (
    url_key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    selected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_packs (
    run_date TEXT PRIMARY KEY,
    pack_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_snapshots (
    run_date TEXT PRIMARY KEY,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Storage:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(db_path, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        cols = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(articles)").fetchall()
        }
        for col, stmt in (
            ("translated_title", "ALTER TABLE articles ADD COLUMN translated_title TEXT NOT NULL DEFAULT ''"),
            ("translated_summary", "ALTER TABLE articles ADD COLUMN translated_summary TEXT NOT NULL DEFAULT ''"),
            ("translation_provider", "ALTER TABLE articles ADD COLUMN translation_provider TEXT NOT NULL DEFAULT ''"),
            ("last_shown_date", "ALTER TABLE articles ADD COLUMN last_shown_date TEXT NOT NULL DEFAULT ''"),
        ):
            if col not in cols:
                self.connection.execute(stmt)
        self.connection.commit()

    def close(self) -> None:
        try:
            self.connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        self.connection.close()

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def upsert_article(self, article: dict[str, Any], *, commit: bool = True) -> bool:
        now = to_utc_iso(utc_now())
        existing = self.connection.execute(
            """
            SELECT id, title, summary, translated_title, translated_summary, translation_provider
            FROM articles WHERE url_key = ? OR title_key = ? LIMIT 1
            """,
            (article["url_key"], article["title_key"]),
        ).fetchone()
        if existing:
            changed = existing["title"] != article["title"] or existing["summary"] != article["summary"]
            self.connection.execute(
                """
                UPDATE articles
                SET title = ?, url = ?, summary = ?, source = ?, category = ?,
                    published_at = COALESCE(published_at, ?),
                    translated_title = ?, translated_summary = ?, translation_provider = ?,
                    last_seen_at = ?
                WHERE id = ?
                """,
                (
                    article["title"],
                    article["url"],
                    article["summary"],
                    article["source"],
                    article["category"],
                    article.get("published_at"),
                    "" if changed else existing["translated_title"],
                    "" if changed else existing["translated_summary"],
                    "" if changed else existing["translation_provider"],
                    now,
                    existing["id"],
                ),
            )
            if commit:
                self.connection.commit()
            return False
        try:
            self.connection.execute(
                """
                INSERT INTO articles (
                    url_key, title_key, title, url, summary, source,
                    category, published_at, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    article["url_key"],
                    article["title_key"],
                    article["title"],
                    article["url"],
                    article["summary"],
                    article["source"],
                    article["category"],
                    article.get("published_at"),
                    now,
                    now,
                ),
            )
            if commit:
                self.connection.commit()
            return True
        except sqlite3.IntegrityError:
            if commit:
                self.connection.commit()
            return False

    def store_articles(self, articles: Iterable[dict[str, Any]]) -> int:
        inserted = 0
        with self.connection:
            for article in articles:
                if self.upsert_article(article, commit=False):
                    inserted += 1
        return inserted

    def prune_old_articles(self, cutoff: datetime) -> int:
        with self.connection:
            return self.connection.execute(
                "DELETE FROM articles WHERE COALESCE(published_at, first_seen_at) < ?",
                (to_utc_iso(cutoff),),
            ).rowcount

    def latest_articles(
        self,
        cutoff: datetime,
        max_per_category: int,
        *,
        categories: Sequence[str] = (),
        run_date: str = "",
        exclude_shown_since: str = "",
        extra_excluded_url_keys: Iterable[str] = (),
        min_per_category: int = 2,
    ) -> list[dict[str, Any]]:
        """Select latest articles ordered dynamically by the caller's configured category IDs."""
        if max_per_category <= 0:
            return []
        excluded_keys = {str(k).strip() for k in (extra_excluded_url_keys or ()) if str(k).strip()}
        allowed_cats = list(categories)
        cat_rank = {cid: idx for idx, cid in enumerate(allowed_cats)}

        rows = self.connection.execute(
            """
            SELECT * FROM articles
            WHERE published_at IS NULL OR published_at >= ?
            ORDER BY COALESCE(published_at, first_seen_at) DESC, id DESC
            """,
            (to_utc_iso(cutoff),),
        ).fetchall()

        cat_fresh: dict[str, list[dict[str, Any]]] = {}
        cat_recent: dict[str, list[dict[str, Any]]] = {}
        discovered_order: list[str] = []
        for row in rows:
            item = dict(row)
            cat = str(item.get("category") or "").strip()
            if not cat:
                continue
            if allowed_cats and cat not in cat_rank:
                continue
            if cat not in cat_fresh:
                cat_fresh[cat] = []
                cat_recent[cat] = []
                discovered_order.append(cat)
            shown = str(item.get("last_shown_date") or "").strip()
            recently_shown = (
                str(item.get("url_key") or "") in excluded_keys
                or (bool(exclude_shown_since) and bool(shown) and shown >= exclude_shown_since and shown != run_date)
            )
            (cat_recent[cat] if recently_shown else cat_fresh[cat]).append(item)

        ordered_cats = (
            [c for c in allowed_cats if c in cat_fresh]
            if allowed_cats
            else discovered_order
        )
        selected: list[dict[str, Any]] = []
        for cat in ordered_cats:
            bucket = list(cat_fresh[cat][: int(max_per_category)])
            if len(bucket) < min_per_category and cat_recent[cat]:
                need = min(min_per_category - len(bucket), len(cat_recent[cat]))
                bucket.extend(cat_recent[cat][:need])
            selected.extend(bucket)
        return selected

    def mark_articles_shown(self, article_ids: Iterable[int], run_date: str) -> None:
        ids = [int(aid) for aid in article_ids if aid is not None]
        if not ids or not run_date:
            return
        with self.connection:
            self.connection.executemany(
                "UPDATE articles SET last_shown_date = ? WHERE id = ?",
                ((run_date, aid) for aid in ids),
            )

    def update_translations_batch(self, updates: Iterable[tuple[int, str, str, str]]) -> None:
        rows = [(t, s, p, aid) for aid, t, s, p in updates]
        if not rows:
            return
        with self.connection:
            self.connection.executemany(
                "UPDATE articles SET translated_title = ?, translated_summary = ?, translation_provider = ? WHERE id = ?",
                rows,
            )

    def mark_site_run(
        self,
        run_date: str,
        status: str,
        article_count: int = 0,
        published: bool = False,
        error: str = "",
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO site_runs (run_date, status, article_count, refreshed_at, error, published)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_date) DO UPDATE SET
                    status = excluded.status,
                    article_count = excluded.article_count,
                    refreshed_at = excluded.refreshed_at,
                    error = excluded.error,
                    published = excluded.published
                """,
                (run_date, status, article_count, to_utc_iso(utc_now()), error[:1000], 1 if published else 0),
            )

    def mark_site_published(self, run_date: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE site_runs SET status = 'refreshed', published = 1, error = '' WHERE run_date = ?",
                (run_date,),
            )

    def stats(self) -> dict[str, Any]:
        article_count = self.connection.execute("SELECT COUNT(*) AS count FROM articles").fetchone()["count"]
        latest_runs = self.connection.execute(
            "SELECT run_date, status, article_count, refreshed_at, error, published FROM site_runs ORDER BY refreshed_at DESC LIMIT 8"
        ).fetchall()
        return {"article_count": article_count, "latest_runs": [dict(r) for r in latest_runs]}

    def learning_seen_keys(self) -> set[str]:
        return {str(r["url_key"]) for r in self.connection.execute("SELECT url_key FROM learning_history").fetchall()}

    def mark_learning_used(self, items: Iterable[dict[str, Any]]) -> None:
        now = to_utc_iso(utc_now())
        with self.connection:
            self.connection.executemany(
                "INSERT OR IGNORE INTO learning_history (url_key, title, source, kind, selected_at) VALUES (?, ?, ?, ?, ?)",
                ((str(i["url_key"]), str(i.get("title", "")), str(i.get("source", "")), str(i.get("kind", "")), now) for i in items),
            )

    def save_study_pack(self, run_date: str, pack: dict[str, Any]) -> None:
        now = to_utc_iso(utc_now())
        payload = json.dumps(pack, ensure_ascii=False)
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO study_packs (run_date, pack_json, created_at) VALUES (?, ?, ?)
                ON CONFLICT(run_date) DO UPDATE SET pack_json = excluded.pack_json, created_at = excluded.created_at
                """,
                (run_date, payload, now),
            )

    def recent_study_packs(self, before_date: str, days: int = 14) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT pack_json FROM study_packs WHERE run_date < ? ORDER BY run_date DESC LIMIT ?",
            (before_date, max(1, int(days))),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                loaded = json.loads(str(row["pack_json"]))
                if isinstance(loaded, dict):
                    out.append(loaded)
            except json.JSONDecodeError:
                continue
        return out

    def save_daily_snapshot(self, run_date: str, snapshot: dict[str, Any]) -> None:
        now = to_utc_iso(utc_now())
        payload = json.dumps(snapshot, ensure_ascii=False)
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO daily_snapshots (run_date, snapshot_json, created_at) VALUES (?, ?, ?)
                ON CONFLICT(run_date) DO UPDATE SET snapshot_json = excluded.snapshot_json, created_at = excluded.created_at
                """,
                (run_date, payload, now),
            )

    def load_daily_snapshot(self, run_date: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT snapshot_json FROM daily_snapshots WHERE run_date = ?",
            (run_date,),
        ).fetchone()
        if not row:
            return None
        try:
            loaded = json.loads(str(row["snapshot_json"]))
            return loaded if isinstance(loaded, dict) else None
        except json.JSONDecodeError:
            return None

    def prune_old_study_packs(self, before_date: str) -> int:
        with self.connection:
            return self.connection.execute("DELETE FROM study_packs WHERE run_date < ?", (before_date,)).rowcount

    def prune_old_daily_snapshots(self, before_date: str) -> int:
        with self.connection:
            return self.connection.execute("DELETE FROM daily_snapshots WHERE run_date < ?", (before_date,)).rowcount

    def prune_old_learning_history(self, cutoff: datetime) -> int:
        with self.connection:
            return self.connection.execute("DELETE FROM learning_history WHERE selected_at < ?", (to_utc_iso(cutoff),)).rowcount
