from __future__ import annotations

from html import escape
from typing import Any

from .helpers import TASK_JUMP_TARGETS, _svg_icon


DAILY_TASKS = (
    ("en_reading", "英语阅读 + 补全单词"),
    ("en_listen", "英语听力精练（4题）"),
    ("en_output", "英语连词成句 + 写作输出"),
    ("en_speaking", "英语口语跟读 / 面试"),
    ("en_vocab", "英语核心词汇 15 新词（≤15分钟）"),
    ("jp_read", "日语词汇·读解"),
    ("jp_grammar", "日语语法·拼句（拼句 + 助词）"),
    ("jp_output", "日语变形·造句（变形 + 造句）"),
    ("jp_listen", "日语听解·辨音"),
    ("jp_vocab", "日语核心词汇 + 汉字巩固（≤25分钟）"),
)


def _today_panel_html(
    run_date: str,
    study_pack: dict[str, Any],
    yesterday_pack: dict[str, Any] | None = None,
) -> str:
    del yesterday_pack  # Review queue is strictly driven by real client-side study history.
    en_keys = ("en_reading", "en_listen", "en_output", "en_speaking", "en_vocab")
    jp_keys = ("jp_read", "jp_grammar", "jp_output", "jp_listen", "jp_vocab")

    def _task_row(key: str, label: str) -> str:
        jump = TASK_JUMP_TARGETS.get(key)
        if jump:
            target_attr = (
                f' data-jump-target="{escape(jump[3], quote=True)}"'
                if len(jump) > 3 and jump[3]
                else ""
            )
            action_html = (
                f'<button class="task-jump-btn" type="button" '
                f'data-jump-tab="{escape(jump[0], quote=True)}" '
                f'data-jump-subtab="{escape(jump[1], quote=True)}"{target_attr}>{escape(jump[2])} →</button>'
            )
        else:
            action_html = '<span class="track-ext-tag">App 自检</span>'
        sub_progress_html = (
            f'<small class="task-sub-progress" data-task-progress="{escape(key, quote=True)}"></small>'
            if key in TASK_JUMP_TARGETS
            else ""
        )
        return f"""
        <div class="check-card" data-task-card="{escape(key, quote=True)}">
          <label class="check-item">
            <input type="checkbox" class="daily-check" data-task-key="{escape(key, quote=True)}">
            <span class="check-text-wrap"><span class="check-title">{escape(label)}</span>{sub_progress_html}</span>
          </label>
          {action_html}
        </div>
        """

    task_map = dict(DAILY_TASKS)
    en_rows = "".join(_task_row(k, task_map[k]) for k in en_keys if k in task_map)
    jp_rows = "".join(_task_row(k, task_map[k]) for k in jp_keys if k in task_map)
    en_count = sum(1 for k in en_keys if k in task_map)
    jp_count = sum(1 for k in jp_keys if k in task_map)
    total_count = en_count + jp_count

    return f"""
    <section class="today-stage">
      <div class="today-stage-left">
        <div class="stage-meta-row">
          <span class="stage-pill">{_svg_icon("spark", 14)}<span>{escape(run_date)} 学习动线</span></span>
          <span class="badge-tag">{escape(str(study_pack.get('japanese_level', 'N5-starter')))}</span>
        </div>
        <h2>今日 {total_count} 项核心打卡</h2>
        <div id="next-action-wrap" class="next-action-card">
          <div class="next-action-info">
            <strong id="next-action-title">英语阅读 + 补全单词</strong>
            <p id="next-action-desc">按 2026 托福考试顺序，先完成短文阅读与 10 空补全单词，迅速进入状态。</p>
          </div>
          <button class="stage-primary-link" type="button" id="next-action-btn"
                  data-jump-tab="english" data-jump-subtab="reading">去阅读 →</button>
        </div>
      </div>
      <div class="today-stats-panel">
        <div class="streak-box">
          <strong id="streak-count" class="data-number">0 天</strong>
          <span>连续完成</span>
          <small id="streak-hint" class="streak-hint">勾满 {total_count} 项即计入</small>
        </div>
        <div class="progress-track-wrap">
          <div class="progress-meta">
            <span id="progress-label" class="data-number">今日进度 0 / {total_count}</span>
          </div>
          <div class="progress-track"><div id="progress-fill" class="progress-fill" style="width:0%"></div></div>
        </div>
      </div>
    </section>

    <div class="tracks-grid">
      <section class="track-card track-en">
        <div class="track-head">
          <h3>English 英语输入输出</h3>
          <span class="track-count">{en_count} 项任务</span>
        </div>
        <div class="track-list">{en_rows}</div>
      </section>
      <section class="track-card track-jp">
        <div class="track-head">
          <h3>Japanese 日语辨音造句</h3>
          <span class="track-count">{jp_count} 项任务</span>
        </div>
        <div class="track-list">{jp_rows}</div>
      </section>
    </div>

    <section class="toefl-profile-card" id="toefl-profile-card">
      <div class="toefl-profile-head">
        <div>
          <h3>2026 托福 1.0–6.0 四科能力画像</h3>
          <p class="scene-sub" id="toefl-profile-meta">近 14 天真实做题数据自动汇总，持续追踪进步节奏。</p>
        </div>
        <div class="toefl-overall-pill">
          <strong id="toefl-overall-band" class="data-number">--</strong>
          <span id="toefl-overall-cefr">待积累</span>
        </div>
      </div>
      <div class="toefl-band-grid">
        <div class="toefl-band-tile"><span>Reading</span><strong id="toefl-band-reading" class="data-number">--</strong><small id="toefl-acc-reading">尚无记录</small></div>
        <div class="toefl-band-tile"><span>Listening</span><strong id="toefl-band-listening" class="data-number">--</strong><small id="toefl-acc-listening">尚无记录</small></div>
        <div class="toefl-band-tile"><span>Writing</span><strong id="toefl-band-writing" class="data-number">--</strong><small id="toefl-acc-writing">尚无记录</small></div>
        <div class="toefl-band-tile"><span>Speaking</span><strong id="toefl-band-speaking" class="data-number">--</strong><small id="toefl-acc-speaking">尚无记录</small></div>
      </div>
      <details class="reveal-box" id="toefl-weak-drawer" style="margin-top:10px;">
        <summary>查看近 14 天高频弱项与错词（自动反哺次日 AI 出题）</summary>
        <div id="toefl-weak-summary" class="toefl-weak-summary">
          <p class="muted-note">完成今日听读、补全单词、写作或口语评测后，这里会自动沉淀错题型与易错词。</p>
        </div>
      </details>
    </section>

    <section class="review-teaser" id="today-review-summary">
      <div>
        <h3>FSRS 智能回译复习队列</h3>
        <p class="scene-sub" id="today-review-text">今日暂无待复习内容，完成任意句子输出后将自动排入明日复习。</p>
      </div>
      <button class="copy-btn" type="button" data-jump-tab="review">进入 Review 页 →</button>
    </section>
    """


def _review_panel_html(run_date: str) -> str:
    return f"""
    <section class="panel-stage stage-review">
      <div class="stage-heading-row">
        <div>
          <h2>FSRS 智能回译复习</h2>
          <p class="stage-sub">{escape(run_date)} · 按 FSRS-5 记忆稳定性动态调度，复现你近期写过的英/日文输出句。</p>
        </div>
        <span class="stage-count-pill" id="review-count-pill">0 题待复习</span>
      </div>
    </section>

    <section class="section-band">
      <div id="review-queue-list" class="review-queue-list"></div>

      <div id="review-empty-state" class="empty-state-box">
        <div class="empty-mark">{_svg_icon("check", 26)}</div>
        <p class="empty-title">当前没有到期的复习任务</p>
        <p class="muted-note">完成「English → 句子输出」或「Japanese → 助词造句」并提交后，明天会自动出现在这里。</p>
        <div class="action-row" style="justify-content:center;">
          <button class="copy-btn btn-en" type="button" data-jump-tab="english" data-jump-subtab="en_output">去练中译英 →</button>
          <button class="copy-btn btn-jp" type="button" data-jump-tab="japanese" data-jump-subtab="jp_output">去练中译日 →</button>
        </div>
      </div>

      <details class="reveal-box" id="review-history-box" style="margin-top:18px;">
        <summary>已收录的复习卡片（<span id="review-history-count">0</span> 条）</summary>
        <div id="review-history-list" class="review-history-list"></div>
      </details>

      <div class="backup-bar">
        <div class="backup-info">
          <strong>数据防丢、双端迁移与 Anki 导出</strong>
          <span>日常做题临时缓存每 14 天自动清理；FSRS 复习记录与打卡长期保留。</span>
        </div>
        <div class="action-row" style="margin-top:0;">
          <button class="tool-toggle" type="button" id="export-study-data">导出学习备份 (.json)</button>
          <button class="tool-toggle" type="button" id="export-anki-tsv">导出 Anki (.tsv)</button>
          <button class="tool-toggle" type="button" id="import-study-data">导入恢复备份</button>
          <input type="file" id="import-study-file" accept=".json,application/json" hidden>
          <span class="copy-status" id="backup-status"></span>
        </div>
      </div>
    </section>
    """
