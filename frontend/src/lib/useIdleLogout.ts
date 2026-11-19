// Idle timeout: after `timeoutMinutes` without any mouse / keyboard / touch / scroll activity (in any tab of this
// browser) the person is signed out. A warning is raised for the last minute so they can stay signed in.
// Background requests (the session check, auto-refresh) are not activity. `timeoutMinutes` null/0 = never.
import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "timeflow.last_activity";
const WARN_SECONDS = 60;
const EVENTS = ["mousemove", "mousedown", "keydown", "scroll", "touchstart", "wheel", "click"] as const;

function read(): number {
  try { return Number(localStorage.getItem(KEY)) || Date.now(); } catch { return Date.now(); }
}
function write(t: number) {
  try { localStorage.setItem(KEY, String(t)); } catch { /* storage blocked: this tab only */ }
}

export function useIdleLogout(timeoutMinutes: number | null, active: boolean, onTimeout: () => void) {
  const [warnSeconds, setWarnSeconds] = useState<number | null>(null);
  const cb = useRef(onTimeout);
  cb.current = onTimeout;
  const last = useRef(Date.now());

  const touch = useCallback(() => {
    last.current = Date.now();
    write(last.current);
    setWarnSeconds(null);
  }, []);

  useEffect(() => {
    if (!active || !timeoutMinutes || timeoutMinutes <= 0) { setWarnSeconds(null); return; }
    const limit = timeoutMinutes * 60_000;
    touch();
    let lastWrite = 0;
    const onActivity = () => {
      if (warnRef.current) return; // once the warning shows, only "Stay signed in" counts
      const now = Date.now();
      last.current = now;
      if (now - lastWrite > 5000) { lastWrite = now; write(now); }
    };
    const warnRef = { current: false };
    EVENTS.forEach((e) => window.addEventListener(e, onActivity, { passive: true }));
    const timer = window.setInterval(() => {
      const idle = Date.now() - Math.max(last.current, read());
      if (idle >= limit) { window.clearInterval(timer); warnRef.current = false; cb.current(); return; }
      const left = Math.ceil((limit - idle) / 1000);
      warnRef.current = left <= WARN_SECONDS;
      setWarnSeconds(left <= WARN_SECONDS ? left : null);
    }, 1000);
    return () => {
      EVENTS.forEach((e) => window.removeEventListener(e, onActivity));
      window.clearInterval(timer);
    };
  }, [timeoutMinutes, active, touch]);

  return { warnSeconds, stay: touch };
}
