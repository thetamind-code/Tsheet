import { useEffect, useState } from "react";
import { tourApi, apiMessage, requestTourReplay } from "../lib/api";

/** True when a tour is set up for this user's role (the superuser never has one). */
function useTourAvailable(hidden: boolean) {
  const [state, setState] = useState<{ available: boolean; userEnabled: boolean } | null>(null);
  useEffect(() => {
    if (hidden) return;
    tourApi.me(true).then((t) => setState({ available: t.steps.length > 0, userEnabled: t.user_enabled })).catch(() => setState(null));
  }, [hidden]);
  return [state, setState] as const;
}

/**
 * Header button: anyone can run the tour again whenever they like, whatever their sign-in setting.
 * Hidden for the superuser and until a tour exists for the person's role.
 */
export function TourReplayButton({ hidden = false }: { hidden?: boolean }) {
  const [state] = useTourAvailable(hidden);
  if (hidden || !state?.available) return null;
  return (
    <button type="button" onClick={requestTourReplay} title="Take the product tour again"
      className="h-9 px-3 rounded-md border border-line text-xs font-medium text-ink-soft hover:bg-paper hover:text-ink transition-colors">
      Take the tour
    </button>
  );
}

/**
 * Profile / Preferences: "Show product tour when I sign in" (on by default; also turned off from the tour's own
 * "Don't show this again") plus a "Take the tour now" button. Not shown to the superuser.
 */
export default function TourPreferenceSwitch({ hidden = false }: { hidden?: boolean }) {
  const [state, setState] = useTourAvailable(hidden);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (hidden || state === null) return null;
  const on = state.userEnabled;

  async function toggle(next: boolean) {
    setBusy(true); setError("");
    try { const t = await tourApi.setMine(next); setState((s) => (s ? { ...s, userEnabled: t.user_enabled } : s)); }
    catch (e) { setError(apiMessage(e, "Couldn't save this setting.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="px-6 py-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-ink">Show product tour when I sign in</p>
          <p className="text-xs text-ink-soft mt-0.5">A short walkthrough of the menu. It appears each time you sign in until you turn it off.</p>
          {error && <p className="text-xs text-danger mt-1">{error}</p>}
        </div>
        <button
          type="button" role="switch" aria-checked={on} aria-label="Show product tour when I sign in" disabled={busy}
          onClick={() => toggle(!on)}
          className={`relative h-6 w-11 flex-shrink-0 rounded-full transition-colors disabled:opacity-60 ${on ? "bg-primary" : "bg-line"}`}
        >
          <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? "left-[22px]" : "left-0.5"}`} />
        </button>
      </div>
      {state.available && (
        <button type="button" onClick={requestTourReplay}
          className="mt-2 h-8 px-3 rounded-md border border-line text-xs font-medium text-ink hover:bg-paper">
          Take the tour now
        </button>
      )}
    </div>
  );
}
