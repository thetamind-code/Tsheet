import { useState } from "react";
import { Logo } from "../lib/branding";
import { CheckIcon } from "../lib/ui";
import { authApi, tokenStore, oauthStartUrl, ApiError, type User } from "../lib/api";

interface LoginScreenProps {
  onLogin: (user: User) => void;
  onForgotPassword: () => void;
  /** Clicking the logo returns to the landing page. */
  onHome?: () => void;
  /** Set by App.tsx when a Google/Microsoft redirect comes back with an error. */
  initialError?: string | null;
}

// Social sign-in (Google / Microsoft / Apple) is hidden for now. Set to true to bring the buttons back.
const SHOW_SOCIAL_LOGIN = false;

const features = [
  "Track hours across multiple projects",
  "One-click manager approvals",
  "Real-time status for every timesheet",
];

export default function LoginScreen({ onLogin, onForgotPassword, onHome, initialError }: LoginScreenProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(initialError ?? null);

  async function submit() {
    if (!email || !password) {
      setError("Enter your email and password.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const tokens = await authApi.login(email, password);
      tokenStore.set(tokens);
      onLogin(tokens.user);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't sign in. Check the API server is running.");
    } finally {
      setLoading(false);
    }
  }

  function handleGoogleSignIn() {
    // Real top-level navigation — the backend redirects to Google's actual
    // consent screen, then back to this app (see App.tsx's bootstrap effect).
    window.location.href = oauthStartUrl("google");
  }

  function handleAppleSignIn() {
    // Real top-level navigation, same as Google: the backend sends the browser to Apple's sign-in page, Apple
    // POSTs back to the backend, and the backend redirects here with the tokens in the URL fragment.
    window.location.href = oauthStartUrl("apple");
  }

  function handleOAuthPlaceholder(provider: string) {
    setError(`${provider} sign-in requires real OAuth credentials — use email/password with a demo account instead.`);
  }

  return (
    <div className="min-h-screen flex bg-paper">
      {/* Left branding panel */}
      <div
        className="hidden lg:flex lg:w-1/2 flex-col justify-between p-12 relative overflow-hidden bg-sidebar"
      >
        <div
          className="absolute inset-0 opacity-[0.06]"
          style={{
            backgroundImage:
              "linear-gradient(rgba(244,245,241,.5) 1px, transparent 1px), linear-gradient(90deg, rgba(244,245,241,.5) 1px, transparent 1px)",
            backgroundSize: "40px 40px",
          }}
        />
        <div className="relative z-10">
          <div className="mb-16">
            <button type="button" onClick={onHome} title="Back to the home page" aria-label="Back to the home page" className="cursor-pointer rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"><Logo height={55} chip={false} /></button>
          </div>
          <h1 className="text-4xl font-semibold text-sidebar-fg leading-tight mb-4 max-w-md">
            Tsheet - Unlock More Value
          </h1>
          <p className="text-sidebar-fg-muted text-base leading-relaxed max-w-sm">
            Log hours, route approvals, and see where every hour on a project
            went — without the spreadsheet.
          </p>
        </div>

        <div className="relative z-10 space-y-4">
          {features.map((feature) => (
            <div key={feature} className="flex items-center gap-3 text-sidebar-fg-muted">
              <div className="w-5 h-5 rounded-full bg-sidebar-active flex items-center justify-center flex-shrink-0 text-brass">
                <CheckIcon size={10} />
              </div>
              <span className="text-sm">{feature}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Right login panel */}
      <div className="flex-1 flex items-center justify-center p-8">
        <div className="w-full max-w-[400px]">
          <div className="mb-8 lg:hidden">
            <button type="button" onClick={onHome} title="Back to the home page" aria-label="Back to the home page" className="cursor-pointer rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-primary"><Logo height={44} /></button>
          </div>

          <div className="bg-surface border border-line rounded-lg p-8">
            <h2 className="text-2xl font-semibold text-ink mb-1">Welcome back</h2>
            <p className="text-ink-soft text-sm mb-8">Sign in to manage your timesheets</p>

            {SHOW_SOCIAL_LOGIN && (
              <>
                {/* Google is wired to real OAuth (see GOOGLE_CLIENT_ID in backend/.env).
                    Apple is wired to real OAuth too (APPLE_* in backend/.env).
                    Microsoft stays a placeholder until real credentials are configured. */}
                <div className="space-y-3 mb-6">
                  <button
                    onClick={handleGoogleSignIn}
                    className="w-full flex items-center justify-center gap-3 h-10 rounded-md border border-line bg-surface text-ink text-sm font-medium hover:bg-paper transition-colors"
                  >
                    <svg width="18" height="18" viewBox="0 0 18 18">
                      <path d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844a4.14 4.14 0 01-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z" fill="#4285F4" />
                      <path d="M9 18c2.43 0 4.467-.806 5.956-2.184l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 009 18z" fill="#34A853" />
                      <path d="M3.964 10.71A5.41 5.41 0 013.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 000 9c0 1.452.348 2.827.957 4.042l3.007-2.332z" fill="#FBBC05" />
                      <path d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 00.957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58z" fill="#EA4335" />
                    </svg>
                    Continue with Google
                  </button>
                  <button
                    onClick={() => handleOAuthPlaceholder("Microsoft")}
                    className="w-full flex items-center justify-center gap-3 h-10 rounded-md border border-line bg-surface text-ink text-sm font-medium hover:bg-paper transition-colors"
                  >
                    <svg width="18" height="18" viewBox="0 0 21 21" fill="none">
                      <path d="M0 0h10v10H0V0zm11 0h10v10H11V0zM0 11h10v10H0V11zm11 0h10v10H11V11z" fill="#00A4EF" />
                      <path d="M0 0h10v10H0V0z" fill="#F25022" />
                      <path d="M11 0h10v10H11V0z" fill="#7FBA00" />
                      <path d="M0 11h10v10H0V11z" fill="#00A4EF" />
                      <path d="M11 11h10v10H11V11z" fill="#FFB900" />
                    </svg>
                    Continue with Microsoft
                  </button>
                  <button
                    onClick={handleAppleSignIn}
                    className="w-full flex items-center justify-center gap-3 h-10 rounded-md border border-line bg-surface text-ink text-sm font-medium hover:bg-paper transition-colors"
                  >
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                      <path d="M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701" />
                    </svg>
                    Continue with Apple
                  </button>
                </div>

                <div className="flex items-center gap-3 mb-6">
                  <div className="flex-1 h-px bg-line" />
                  <span className="text-xs text-ink-soft font-medium">or sign in with email</span>
                  <div className="flex-1 h-px bg-line" />
                </div>
              </>
            )}

            {/* Email/password form — POSTs to /api/v1/auth/login, returns a JWT pair */}
            <div className="space-y-4 mb-6">
              <div>
                <label className="block text-xs font-medium text-ink-soft mb-1.5">Email</label>
                <input
                  type="email"
                  autoComplete="username"
                  placeholder="you@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && submit()}
                  className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary transition-all"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-ink-soft mb-1.5">Password</label>
                <div className="relative">
                  <input
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && submit()}
                    className="w-full h-10 pl-3 pr-10 rounded-md border border-line text-sm text-ink bg-surface focus:outline-none focus:border-primary transition-all"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                    title={showPassword ? "Hide password" : "Show password"}
                    className="absolute inset-y-0 right-0 w-10 flex items-center justify-center text-ink-soft hover:text-ink focus:outline-none focus-visible:text-primary"
                  >
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
                      <circle cx="12" cy="12" r="3" />
                      {showPassword && <path d="M4 4l16 16" />}
                    </svg>
                  </button>
                </div>
              </div>
            </div>

            {error && (
              <div className="mb-4 px-3 py-2.5 rounded-md bg-danger-bg text-danger text-xs leading-relaxed">
                {error}
              </div>
            )}

            <button
              onClick={submit}
              disabled={loading}
              className="w-full h-10 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors mb-3 disabled:opacity-60"
            >
              {loading ? "Signing in…" : "Sign in"}
            </button>

            <div className="flex items-center justify-between mt-4 text-xs text-ink-soft">
              <button onClick={onForgotPassword} className="hover:text-primary transition-colors">
                Forgot password?
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
