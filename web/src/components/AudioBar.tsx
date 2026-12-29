import { useEffect, useRef, useState } from "react";
import { Pause, Play, RotateCcw, Volume2 } from "lucide-react";
import { audioHub } from "../lib/audio";

interface AudioBarProps {
  src?: string;
  label?: string;
  compact?: boolean;
}

function fmtTime(sec: number): string {
  if (!Number.isFinite(sec) || sec <= 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function AudioBar({ src, label, compact = false }: AudioBarProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [rate, setRate] = useState(1);
  const [err, setErr] = useState(false);

  useEffect(() => {
    const el = audioRef.current;
    return () => {
      if (el) audioHub.clearAudio(el);
    };
  }, []);

  if (!src) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-dashed border-[var(--db-line-strong)] bg-[var(--db-surface-2)]/60 px-3 py-2 text-xs text-[var(--db-ink-muted)]">
        <Volume2 className="h-3.5 w-3.5 shrink-0" />
        <span>{label ? `${label} · ` : ""}当前离线预览未含音频（运行完整生成即可自动配免费神经网络人声）</span>
      </div>
    );
  }

  const togglePlay = () => {
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause();
      setPlaying(false);
      audioHub.clearAudio(el);
      return;
    }
    const gen = audioHub.registerAudio(el, () => setPlaying(false));
    el.playbackRate = rate;
    el.play()
      .then(() => {
        if (audioHub.getGeneration() === gen) {
          setPlaying(true);
          setErr(false);
        }
      })
      .catch(() => {
        setPlaying(false);
        setErr(true);
      });
  };

  const cycleRate = () => {
    const next = rate === 1 ? 1.2 : rate === 1.2 ? 0.8 : 1;
    setRate(next);
    if (audioRef.current) audioRef.current.playbackRate = next;
  };

  const rewind = () => {
    if (audioRef.current) {
      audioRef.current.currentTime = Math.max(0, audioRef.current.currentTime - 5);
    }
  };

  const seek = (value: number) => {
    if (audioRef.current && duration > 0) {
      audioRef.current.currentTime = value;
      setCurrent(value);
    }
  };

  return (
    <div
      className={`flex flex-wrap items-center gap-2 rounded-xl border border-[var(--db-line)] bg-[var(--db-surface-2)]/65 ${
        compact ? "px-2.5 py-1.5" : "px-3.5 py-2.5"
      }`}
    >
      <audio
        ref={audioRef}
        src={`./${src.replace(/^\.?\//, "")}`}
        preload="none"
        onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
        onEnded={() => {
          setPlaying(false);
          setCurrent(0);
          if (audioRef.current) audioHub.clearAudio(audioRef.current);
        }}
        onError={() => {
          setErr(true);
          setPlaying(false);
        }}
      />
      <button
        type="button"
        onClick={togglePlay}
        aria-label={playing ? "暂停音频" : "播放音频"}
        className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--db-accent)] text-white transition hover:opacity-90"
      >
        {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="ml-0.5 h-3.5 w-3.5" />}
      </button>

      {!compact && (
        <button
          type="button"
          onClick={rewind}
          title="后退 5 秒"
          className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--db-line)] bg-[var(--db-surface)] text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
        >
          <RotateCcw className="h-3.5 w-3.5" />
        </button>
      )}

      <div className="min-w-[110px] flex-1">
        {label && !compact && (
          <div className="mb-0.5 truncate text-[11px] font-medium text-[var(--db-ink-muted)]">{label}</div>
        )}
        <div className="flex items-center gap-2">
          <input
            type="range"
            min={0}
            max={duration || 100}
            step={0.1}
            value={duration ? current : 0}
            onChange={(e) => seek(Number(e.target.value))}
            aria-label="音频进度"
            className="h-1.5 flex-1 cursor-pointer accent-[var(--db-accent)]"
          />
          <span className="shrink-0 font-mono text-[11px] tabular-nums text-[var(--db-ink-muted)]">
            {fmtTime(current)} / {fmtTime(duration)}
          </span>
        </div>
      </div>

      <button
        type="button"
        onClick={cycleRate}
        className="rounded-md border border-[var(--db-line)] bg-[var(--db-surface)] px-2 py-1 font-mono text-[11px] font-medium text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
      >
        {rate.toFixed(1)}×
      </button>
      {err && <span className="text-[11px] text-[var(--db-err)]">音频加载失败</span>}
    </div>
  );
}
