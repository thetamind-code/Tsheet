// Dictation button for the weekly summary.
//  * Live mode (Gemini): streams the microphone to the server as 16 kHz PCM over a
//    WebSocket and fills the box with words as they are recognised.
//  * Fallback (any provider): records a clip, then transcribes it when you stop.
// Renders nothing when the server has no speech provider configured or the
// browser can't record. The microphone needs HTTPS (or localhost).
import { useEffect, useRef, useState } from "react";
import { ApiError, speechApi, tokenStore } from "../lib/api";

const MAX_SECONDS = 120;
const TARGET_RATE = 16000;

// Collects ~100 ms of mono samples on the audio thread and posts them to the page.
const WORKLET_SRC = `
class PcmCapture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.size = options.processorOptions.chunk;
    this.buf = new Float32Array(this.size);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      for (let i = 0; i < ch.length; i++) {
        this.buf[this.n++] = ch[i];
        if (this.n === this.size) {
          this.port.postMessage(this.buf);
          this.buf = new Float32Array(this.size);
          this.n = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("pcm-capture", PcmCapture);
`;

/** Averages samples down to 16 kHz and converts to 16-bit little-endian PCM. */
function toPcm16(input: Float32Array, inputRate: number): ArrayBuffer {
  const ratio = inputRate / TARGET_RATE;
  const outLen = Math.floor(input.length / ratio);
  const out = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.max(start + 1, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end && j < input.length; j++) sum += input[j];
    const v = Math.max(-1, Math.min(1, sum / (end - start)));
    out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  return out.buffer;
}

function esc(text: string) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function join(...parts: string[]) {
  return parts.map((p) => p.trim()).filter(Boolean).join(" ");
}

function pickMime(): string {
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"]) {
    if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(m)) return m;
  }
  return "";
}

type Props = {
  /** Current text of the box. */
  value: string;
  onChange: (text: string) => void;
  /** Lets the page make the box read-only while words are streaming in. */
  onActiveChange?: (active: boolean) => void;
  /** The box holds HTML (formatted text): dictated words are escaped and the existing text kept as is. */
  asHtml?: boolean;
};

export default function VoiceInputButton({ value, onChange, onActiveChange, asHtml }: Props) {
  const [status, setStatus] = useState<{ enabled: boolean; live: boolean } | null>(null);
  const [state, setState] = useState<"idle" | "connecting" | "recording" | "working">("idle");
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState(0); // 0..1, live microphone loudness
  const peakRef = useRef(0); // loudest moment of this recording

  const valueRef = useRef(value);
  valueRef.current = value;
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const timer = useRef<number | null>(null);
  const cleanup = useRef<() => void>(() => {});
  const stopRef = useRef<() => void>(() => {});

  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    speechApi.status().then(setStatus).catch(() => setStatus(null));
    return () => cleanup.current();
  }, []);

  useEffect(() => {
    onActiveChange?.(state === "connecting" || state === "recording" || state === "working");
  }, [state, onActiveChange]);

  function noteLevel(peak: number) {
    if (peak > peakRef.current) peakRef.current = peak;
    setLevel(Math.min(1, peak * 4));
  }
  const SILENT = 0.01;
  const SILENT_MSG = "No sound from your microphone. Check the input device in your browser or system settings.";

  function startTimer() {
    peakRef.current = 0;
    setLevel(0);
    setSeconds(0);
    timer.current = window.setInterval(() => {
      setSeconds((s) => {
        if (s + 1 >= MAX_SECONDS) stopRef.current();
        return s + 1;
      });
    }, 1000);
  }
  function stopTimer() {
    if (timer.current) window.clearInterval(timer.current);
    timer.current = null;
    setLevel(0);
  }

  // ------------------------------------------------------------ live mode ---
  async function startLive() {
    setError(null);
    setState("connecting");
    let stream: MediaStream | null = null;
    let ctx: AudioContext | null = null;
    let ws: WebSocket | null = null;
    let stage = "microphone";
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
      });
      await speechApi.status(); // refreshes an expired login before the socket opens
      stage = "audio";
      ctx = new AudioContext();
      const url = URL.createObjectURL(new Blob([WORKLET_SRC], { type: "application/javascript" }));
      await ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);

      stage = "connection";
      const base = valueRef.current ?? "";
      let finals = "";
      let interim = "";
      const socket = new WebSocket(speechApi.liveUrl());
      ws = socket;
      socket.binaryType = "arraybuffer";

      let finished = false;
      const finish = () => {
        if (finished) return;
        finished = true;
        stopTimer();
        stream?.getTracks().forEach((t) => t.stop());
        ctx?.close().catch(() => {});
        setState("idle");
      };
      cleanup.current = () => {
        finish();
        try {
          socket.close();
        } catch {
          /* already closed */
        }
      };

      socket.onmessage = (ev) => {
        let msg: { type: string; text?: string; message?: string };
        try {
          msg = JSON.parse(ev.data as string);
        } catch {
          return;
        }
        if (msg.type === "interim") {
          interim = msg.text ?? "";
        } else if (msg.type === "final") {
          finals = join(finals, msg.text ?? "");
          interim = "";
        } else if (msg.type === "error") {
          setError(msg.message ?? "Live dictation failed.");
          return;
        } else if (msg.type === "done") {
          finish();
          return;
        }
        try {
          onChangeRef.current(asHtml ? join(base, esc(finals), esc(interim)) : join(base, finals, interim));
        } catch (e) {
          // Most likely MyTimesheet.tsx and this file are from different versions (props don't match).
          console.error("Dictation couldn't update the text box:", e);
          setError("Dictation couldn't update the text box. Check that MyTimesheet.tsx is the latest version.");
        }
      };
      socket.onerror = () => setError("Couldn't reach live dictation.");
      socket.onclose = (ev) => {
        if (ev.code === 4401) setError("Your session expired. Reload the page and sign in again.");
        finish();
      };

      await new Promise<void>((resolve, reject) => {
        // Authenticate with the first message (a token in the URL would end up in server logs).
        socket.onopen = () => {
          socket.send(JSON.stringify({ token: tokenStore.getAccess() ?? "" }));
          resolve();
        };
        const prevErr = socket.onerror;
        socket.onerror = (e) => {
          prevErr?.call(socket, e);
          reject(new Error("socket"));
        };
      });
      socket.onerror = () => setError("The live connection dropped.");

      const source = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, "pcm-capture", {
        processorOptions: { chunk: Math.round(ctx.sampleRate * 0.1) },
      });
      const rate = ctx.sampleRate;
      node.port.onmessage = (e) => {
        const chunk = e.data as Float32Array;
        let peak = 0;
        for (let i = 0; i < chunk.length; i++) peak = Math.max(peak, Math.abs(chunk[i]));
        noteLevel(peak);
        if (socket.readyState === WebSocket.OPEN) socket.send(toPcm16(chunk, rate));
      };
      source.connect(node); // the node has no output; the graph is pulled by the source

      stopRef.current = () => {
        // Stop capturing, then ask the server to flush the last words.
        node.port.onmessage = null;
        source.disconnect();
        stream?.getTracks().forEach((t) => t.stop());
        stopTimer();
        setState("working");
        if (peakRef.current < SILENT) setError(SILENT_MSG);
        if (socket.readyState === WebSocket.OPEN) socket.send("end");
        else finish();
      };
      setState("recording");
      startTimer();
    } catch (e) {
      console.error(`Live dictation failed at the ${stage} step:`, e);
      stream?.getTracks().forEach((t) => t.stop());
      ctx?.close().catch(() => {});
      try {
        ws?.close();
      } catch {
        /* ignore */
      }
      stopTimer();
      setState("idle");
      setError(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "Microphone unavailable. Allow access in your browser."
          : e instanceof ApiError
            ? e.message
            : stage === "connection"
              ? "Couldn't open the live connection to the server (WebSocket blocked or not proxied)."
              : stage === "audio"
                ? "Your browser couldn't start audio capture for live dictation."
                : "Couldn't start live dictation.",
      );
    }
  }

  // -------------------------------------------------------- fallback mode ---
  async function startClip() {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = pickMime();
      const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const chunks: Blob[] = [];
      // Watch the loudness so a dead/muted microphone is reported as that, not as "no speech".
      const meterCtx = new AudioContext();
      const analyser = meterCtx.createAnalyser();
      analyser.fftSize = 1024;
      meterCtx.createMediaStreamSource(stream).connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      const meter = window.setInterval(() => {
        analyser.getFloatTimeDomainData(samples);
        let peak = 0;
        for (let i = 0; i < samples.length; i++) peak = Math.max(peak, Math.abs(samples[i]));
        noteLevel(peak);
      }, 100);
      rec.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
      rec.onstop = async () => {
        window.clearInterval(meter);
        meterCtx.close().catch(() => {});
        stream.getTracks().forEach((t) => t.stop());
        const type = rec.mimeType || mime || "audio/webm";
        const blob = new Blob(chunks, { type });
        if (blob.size === 0) return setState("idle");
        if (peakRef.current < SILENT) {
          setError(SILENT_MSG);
          return setState("idle");
        }
        setState("working");
        try {
          const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
          const { text } = await speechApi.transcribe(blob, `speech.${ext}`);
          if (text) onChangeRef.current(join(valueRef.current, asHtml ? esc(text) : text));
          else setError("Didn't catch any speech.");
        } catch (e) {
          setError(e instanceof ApiError ? e.message : "Couldn't transcribe that.");
        } finally {
          setState("idle");
        }
      };
      cleanup.current = () => {
        stopTimer();
        if (rec.state !== "inactive") rec.stop();
        stream.getTracks().forEach((t) => t.stop());
      };
      stopRef.current = () => {
        stopTimer();
        if (rec.state !== "inactive") rec.stop();
      };
      rec.start();
      setState("recording");
      startTimer();
    } catch {
      setError("Microphone unavailable. Allow access in your browser.");
      setState("idle");
    }
  }

  if (!status?.enabled) return null;
  const live = status.live && typeof AudioWorkletNode !== "undefined" && typeof WebSocket !== "undefined";
  if (!live && typeof MediaRecorder === "undefined") return null;

  const busy = state === "connecting" || state === "working";
  return (
    <div className="flex items-center gap-2">
      {error && <span className="text-xs text-danger">{error}</span>}
      {state === "recording" && (
        <span className="w-16 h-1.5 rounded-full bg-paper overflow-hidden" title="Microphone level">
          <span className="block h-full bg-success transition-all" style={{ width: `${Math.round(level * 100)}%` }} />
        </span>
      )}
      <button
        type="button"
        onClick={state === "recording" ? () => stopRef.current() : live ? startLive : startClip}
        disabled={busy}
        className={`h-8 px-3 rounded-md border text-xs font-medium transition-colors disabled:opacity-60 ${
          state === "recording"
            ? "border-danger text-danger bg-danger-bg"
            : state === "idle"
              ? "border-line text-brass hover:text-primary hover:bg-paper"
              : "border-line text-ink-soft hover:bg-paper"
        }`}
        aria-label={state === "recording" ? "Stop dictation" : "Start dictation"}
        title={state === "idle" ? (live ? "Dictate (live)" : "Dictate") : undefined}
      >
        {state === "recording"
          ? `● Stop · ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`
          : state === "connecting"
            ? "Connecting…"
            : state === "working"
              ? live
                ? "Finishing…"
                : "Transcribing…"
              : <MicIcon />}
      </button>
    </div>
  );
}

/** Outline microphone: burnt (brass) at rest, theme blue on hover - colour comes from the button's text colour. */
function MicIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
      <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
      <path d="M12 19v3" />
    </svg>
  );
}
