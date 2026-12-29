-- Daily Brief Cloudflare D1 schema (single-tenant default 'owner', multi-user ready)

CREATE TABLE IF NOT EXISTS daily_progress (
  user_id TEXT NOT NULL DEFAULT 'owner',
  study_date TEXT NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL,
  PRIMARY KEY (user_id, study_date, kind)
);

CREATE TABLE IF NOT EXISTS streak_dates (
  user_id TEXT NOT NULL DEFAULT 'owner',
  study_date TEXT NOT NULL,
  completed_at TEXT NOT NULL,
  PRIMARY KEY (user_id, study_date)
);

CREATE TABLE IF NOT EXISTS review_cards (
  user_id TEXT NOT NULL DEFAULT 'owner',
  id TEXT NOT NULL,
  kind TEXT NOT NULL,
  source_date TEXT NOT NULL DEFAULT '',
  prompt TEXT NOT NULL DEFAULT '',
  reference TEXT NOT NULL DEFAULT '',
  hint_note TEXT NOT NULL DEFAULT '',
  user_draft TEXT NOT NULL DEFAULT '',
  completed_date TEXT NOT NULL,
  next_review_date TEXT NOT NULL DEFAULT '',
  interval_days INTEGER NOT NULL DEFAULT 1,
  passed_count INTEGER NOT NULL DEFAULT 0,
  archived INTEGER NOT NULL DEFAULT 0,
  japanese_week INTEGER NOT NULL DEFAULT 0,
  japanese_level TEXT NOT NULL DEFAULT '',
  writing_mode TEXT NOT NULL DEFAULT '',
  scenario_text TEXT NOT NULL DEFAULT '',
  card_type TEXT,
  sub_kind TEXT,
  reference_kana TEXT,
  card_payload TEXT,
  fsrs_stability REAL NOT NULL DEFAULT 0,
  fsrs_difficulty REAL NOT NULL DEFAULT 0,
  fsrs_reps INTEGER NOT NULL DEFAULT 0,
  fsrs_lapses INTEGER NOT NULL DEFAULT 0,
  last_review_date TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  PRIMARY KEY (user_id, id)
);

CREATE INDEX IF NOT EXISTS idx_daily_progress_user_kind_date
  ON daily_progress (user_id, kind, study_date DESC);

CREATE INDEX IF NOT EXISTS idx_review_cards_due
  ON review_cards (user_id, archived, next_review_date);

CREATE INDEX IF NOT EXISTS idx_review_cards_completed
  ON review_cards (user_id, archived, completed_date, id);
