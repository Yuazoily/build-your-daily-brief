import { useCallback, useEffect, useRef, useState } from "react";
import { Mic, Play, Sparkles, Square, Volume2 } from "lucide-react";
import { evaluatePronunciation, type PronunciationResult } from "../lib/api";
import { audioHub } from "../lib/audio";

interface ShadowRecorderProps {
  referenceText: string;
  originalAudioSrc?: string;
  mode: "en_repeat" | "en_interview" | "jp_shadowing";
  isDemo: boolean;
  maxSeconds?: number;
}

export function ShadowRecorder({
  referenceText,
  originalAudioSrc,
  mode,
  isDemo,
  maxSeconds = 30,
}: ShadowRecorderProps) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [evalRes, setEvalRes] = useState<PronunciationResult | null>(null);
  const [evaluating, setEvaluating] = useState(false);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const localAudioRef = useRef<HTMLAudioElement | null>(null);

  const stopRecordingInternal = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      try {
        recorderRef.current.stop();
      } catch {
        // ignore
      }
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setRecording(false);
  }, []);

  useEffect(() => {
    return () => {
      stopRecordingInternal();
      audioHub.clearRecorder(stopRecordingInternal);
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [blobUrl, stopRecordingInternal]);

  const startRecording = async () => {
    setStatusMsg("");
    setEvalRes(null);
    if (typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setStatusMsg("当前浏览器不支持录音，可直接播放原声跟读。");
      return;
    }
    try {
      audioHub.registerRecorder(stopRecordingInternal);
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      chunksRef.current = [];
      const mr = new MediaRecorder(stream);
      recorderRef.current = mr;
      mr.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      mr.onstop = () => {
        const nextBlob = new Blob(chunksRef.current, { type: mr.mimeType || "audio/webm" });
        if (blobUrl) URL.revokeObjectURL(blobUrl);
        setBlob(nextBlob);
        setBlobUrl(URL.createObjectURL(nextBlob));
        audioHub.clearRecorder(stopRecordingInternal);
      };
      mr.start();
      setRecording(true);
      setSeconds(0);
      timerRef.current = window.setInterval(() => {
        setSeconds((s) => {
          if (s + 1 >= maxSeconds) {
            stopRecordingInternal();
            return maxSeconds;
          }
          return s + 1;
        });
      }, 1000);
    } catch {
      setStatusMsg("未获得麦克风权限，已优雅降级为原声跟读模式。");
      audioHub.clearRecorder(stopRecordingInternal);
    }
  };

  const playUrl = (url: string) => {
    const el = localAudioRef.current;
    if (!el) return;
    el.src = url;
    audioHub.registerAudio(el, () => {});
    el.play().catch(() => {});
  };

  const runEval = async () => {
    if (!blob) return;
    setEvaluating(true);
    const res = await evaluatePronunciation(blob, referenceText, mode, isDemo);
    setEvalRes(res);
    setEvaluating(false);
  };

  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <audio ref={localAudioRef} className="hidden" />
      {!recording ? (
        <button
          type="button"
          onClick={() => void startRecording()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--db-line-strong)] bg-[var(--db-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--db-ink)] hover:border-[var(--db-accent)] hover:text-[var(--db-accent)]"
        >
          <Mic className="h-3.5 w-3.5" />
          跟读录音
        </button>
      ) : (
        <button
          type="button"
          onClick={stopRecordingInternal}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--db-err)] bg-[var(--db-err-soft)] px-2.5 py-1.5 text-xs font-medium text-[var(--db-err)]"
        >
          <Square className="h-3 w-3 fill-current" />
          停止 ({seconds}s/{maxSeconds}s)
        </button>
      )}

      {blobUrl && (
        <>
          <button
            type="button"
            onClick={() => playUrl(blobUrl)}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line)] bg-[var(--db-surface-2)] px-2.5 py-1.5 text-xs font-medium text-[var(--db-ink)]"
          >
            <Play className="h-3 w-3" />
            回听我的
          </button>
          {originalAudioSrc && (
            <button
              type="button"
              onClick={() => playUrl(`./${originalAudioSrc.replace(/^\.?\//, "")}`)}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-line)] bg-[var(--db-surface-2)] px-2.5 py-1.5 text-xs font-medium text-[var(--db-ink-muted)] hover:text-[var(--db-ink)]"
            >
              <Volume2 className="h-3 w-3" />
              对比原声
            </button>
          )}
          <button
            type="button"
            disabled={evaluating}
            onClick={() => void runEval()}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--db-accent)]/40 bg-[var(--db-accent-soft)] px-2.5 py-1.5 text-xs font-medium text-[var(--db-accent-ink)] disabled:opacity-60"
          >
            <Sparkles className="h-3 w-3" />
            {evaluating ? "评测中..." : "AI 发音诊错"}
          </button>
        </>
      )}

      {statusMsg && <span className="text-[11px] text-[var(--db-ink-muted)]">{statusMsg}</span>}
      {evalRes && (
        <div className="w-full rounded-lg border border-[var(--db-line)] bg-[var(--db-surface-2)]/70 px-3 py-2 text-xs text-[var(--db-ink)]">
          {evalRes.available ? (
            <>
              {typeof evalRes.score === "number" && (
                <span className="mr-2 inline-flex rounded bg-[var(--db-accent-soft)] px-1.5 py-0.5 font-mono font-semibold text-[var(--db-accent-ink)]">
                  {evalRes.score}/100
                </span>
              )}
              <span>{evalRes.feedback_cn || "评测完成。"}</span>
            </>
          ) : (
            <span className="text-[var(--db-ink-muted)]">{evalRes.message}</span>
          )}
        </div>
      )}
    </div>
  );
}
