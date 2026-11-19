import { useState } from "react";
import { Logo } from "../lib/branding";
import { MailIcon, ChevronLeftIcon } from "../lib/ui";
import { authApi, ApiError } from "../lib/api";

interface ForgotPasswordScreenProps {
  onBackToLogin: () => void;
  onHome?: () => void;
}

/**
 * Step 1 of the "forgot password" flow — collects an email and asks the
 * backend to send a reset link. Always shows the same success message
 * whether or not the email matched an account (see
 * app/services/auth_service.py's request_password_reset docstring) so this
 * screen can't be used to probe which emails have accounts.
 */
export default function ForgotPasswordScreen({ onBackToLogin, onHome }: ForgotPasswordScreenProps) {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  async function submit() {
    if (!email) {
      setError("Enter your email address.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await authApi.forgotPassword(email);
      setSent(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't reach the server. Try again.");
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
          {sent ? (
            <>
              <div className="w-11 h-11 rounded-full bg-primary-soft flex items-center justify-center mb-4">
                <MailIcon className="text-primary" />
              </div>
              <h2 className="text-xl font-semibold text-ink mb-1">Check your email</h2>
              <p className="text-ink-soft text-sm leading-relaxed mb-6">
                If an account exists for <span className="font-medium text-ink">{email}</span>, we've sent a
                password reset link. It expires in 30 minutes and can only be used once.
              </p>
              <button
                onClick={onBackToLogin}
                className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors"
              >
                Back to sign in
              </button>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-semibold text-ink mb-1">Forgot password?</h2>
              <p className="text-ink-soft text-sm mb-6">
                Enter the email on your account and we'll send you a link to reset your password.
              </p>

              <div className="mb-4">
                <label className="block text-xs font-medium text-ink-soft mb-1.5">Email</label>
                <input
                  type="email"
                  autoFocus
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && submit()}
                  placeholder="you@company.com"
                  className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary transition-all"
                />
              </div>

              {error && (
                <div className="mb-4 px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">
                  {error}
                </div>
              )}

              <button
                onClick={submit}
                disabled={loading}
                className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors mb-4 disabled:opacity-60"
              >
                {loading ? "Sending…" : "Send reset link"}
              </button>

              <button
                onClick={onBackToLogin}
                className="w-full flex items-center justify-center gap-1.5 text-xs text-ink-soft hover:text-primary transition-colors"
              >
                <ChevronLeftIcon size={14} />
                Back to sign in
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
