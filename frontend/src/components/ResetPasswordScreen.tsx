import { useState } from "react";
import { Logo } from "../lib/branding";
import { LockIcon, CheckIcon, PasswordRulesChecklist, passwordMeetsClientRules } from "../lib/ui";
import { authApi, ApiError } from "../lib/api";

interface ResetPasswordScreenProps {
  token: string;
  onHome?: () => void;
  /** Called after a successful reset, or if the person gives up and wants
   *  the plain login screen back (e.g. an expired-link dead end). */
  onDone: () => void;
}

/**
 * Step 2 of the "forgot password" flow — reached via the reset_token
 * carried in the URL fragment of the emailed link (see App.tsx's bootstrap
 * effect, which extracts it the same way it already does for OAuth
 * tokens, and auth_service.py's _password_reset_link for why a fragment).
 */
export default function ResetPasswordScreen({ token, onDone, onHome }: ResetPasswordScreenProps) {
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const rulesMet = passwordMeetsClientRules(newPassword);
  const passwordsMatch = newPassword.length > 0 && newPassword === confirmPassword;

  async function submit() {
    if (!rulesMet) {
      setError("Your new password doesn't meet the requirements below yet.");
      return;
    }
    if (!passwordsMatch) {
      setError("New password and confirmation don't match.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await authApi.resetPassword(token, newPassword);
      setDone(true);
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.message
          : "Couldn't reach the server. Try again."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-paper p-8">
      <div className="w-full max-w-[400px]">
        <div className="flex justify-center mb-8">
          <button type="button" onClick={onHome} title="Back to the home page" aria-label="Back to the home page" className="cursor-pointer rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"><Logo height={40} /></button>
        </div>

        <div className="bg-surface border border-line rounded-lg p-8">
          {done ? (
            <>
              <div className="w-11 h-11 rounded-full bg-success-bg flex items-center justify-center mb-4">
                <CheckIcon size={18} />
              </div>
              <h2 className="text-xl font-semibold text-ink mb-1">Password updated</h2>
              <p className="text-ink-soft text-sm leading-relaxed mb-6">
                Your password has been changed. Any other devices you were signed in on have been signed out, for
                safety — sign in again with your new password.
              </p>
              <button
                onClick={onDone}
                className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
              >
                Go to sign in
              </button>
            </>
          ) : (
            <>
              <div className="w-11 h-11 rounded-full bg-primary-soft flex items-center justify-center mb-4">
                <LockIcon className="text-primary" />
              </div>
              <h2 className="text-2xl font-semibold text-ink mb-1">Choose a new password</h2>
              <p className="text-ink-soft text-sm mb-6">Make it something you haven't used here before.</p>

              <div className="mb-1">
                <label className="block text-xs font-medium text-ink-soft mb-1.5">New password</label>
                <input
                  type="password"
                  autoFocus
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary transition-all"
                />
              </div>
              <PasswordRulesChecklist password={newPassword} />

              <div className="mt-4 mb-4">
                <label className="block text-xs font-medium text-ink-soft mb-1.5">Confirm new password</label>
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && submit()}
                  className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary transition-all"
                />
                {confirmPassword.length > 0 && !passwordsMatch && (
                  <p className="text-xs text-danger mt-1.5">Passwords don't match.</p>
                )}
              </div>

              {error && (
                <div className="mb-4 px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">
                  {error}
                  {error.toLowerCase().includes("expired") || error.toLowerCase().includes("invalid") ? (
                    <>
                      {" "}
                      <button onClick={onDone} className="underline font-medium hover:no-underline">
                        Request a new link
                      </button>
                      .
                    </>
                  ) : null}
                </div>
              )}

              <button
                onClick={submit}
                disabled={loading || !rulesMet || !passwordsMatch}
                className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60"
              >
                {loading ? "Updating…" : "Update password"}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
