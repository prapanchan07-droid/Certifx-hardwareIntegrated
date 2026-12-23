import { useState } from "react";
import SealMark from "./SealMark";
import { useAuth } from "../auth/AuthContext";

function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 8 3l5.7-5.7C34 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.6-.4-3.9z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 8 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z" />
    </svg>
  );
}

const inputClass =
  "w-full rounded-md border border-line bg-white px-3 py-2.5 text-sm text-ink placeholder:text-ink-muted " +
  "focus:outline-none focus:ring-2 focus:ring-accent/30 focus:border-accent disabled:opacity-60";

export default function LoginCard() {
  const { configured, error: authError, status, signInWithPassword, signUp, signInWithGoogle } =
    useAuth();
  const [mode, setMode] = useState("signin"); // signin | signup
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null); // { tone: "error" | "info", text }

  const run = async (action) => {
    setBusy(true);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setMessage({ tone: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const submit = (event) => {
    event.preventDefault();
    run(async () => {
      if (mode === "signin") {
        await signInWithPassword(email.trim(), password);
      } else {
        const { needsConfirmation } = await signUp(email.trim(), password);
        if (needsConfirmation) {
          setMessage({ tone: "info", text: "Check your email to confirm your account, then sign in." });
        }
      }
    });
  };

  const isSignIn = mode === "signin";

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm bg-white border border-line rounded-xl shadow-sm p-8">
        <div className="flex flex-col items-center text-center mb-6">
          <SealMark />
          <h1 className="font-display text-xl font-bold text-ink mt-3">
            {isSignIn ? "Welcome back" : "Create your account"}
          </h1>
          <p className="text-sm text-ink-soft mt-1">
            {isSignIn
              ? "Sign in to verify SSLC, HSC & NPTEL certificates"
              : "Sign up to start verifying certificates"}
          </p>
        </div>

        {!configured ? (
          <p role="alert" className="text-sm text-caution bg-amber-50 border border-amber-200 rounded-md px-3 py-2.5">
            Sign-in isn't configured. Set <span className="font-mono">VITE_SUPABASE_URL</span> and{" "}
            <span className="font-mono">VITE_SUPABASE_ANON_KEY</span> in <span className="font-mono">frontend/.env</span>,
            then restart the dev server.
          </p>
        ) : (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={() => run(signInWithGoogle)}
              className="w-full inline-flex items-center justify-center gap-2.5 rounded-md border border-line bg-white px-3 py-2.5 text-sm font-semibold text-ink hover:bg-surface transition-colors disabled:opacity-60 cursor-pointer"
            >
              <GoogleIcon />
              Continue with Google
            </button>

            <div className="flex items-center gap-3 my-5" aria-hidden="true">
              <span className="h-px flex-1 bg-line" />
              <span className="text-xs text-ink-muted">or</span>
              <span className="h-px flex-1 bg-line" />
            </div>

            <form onSubmit={submit} className="space-y-3.5">
              <label className="block">
                <span className="block text-xs font-semibold text-ink mb-1.5">Email</span>
                <input
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={busy}
                  className={inputClass}
                />
              </label>
              <label className="block">
                <span className="block text-xs font-semibold text-ink mb-1.5">Password</span>
                <input
                  type="password"
                  required
                  minLength={isSignIn ? undefined : 8}
                  autoComplete={isSignIn ? "current-password" : "new-password"}
                  placeholder={isSignIn ? "Your password" : "At least 8 characters"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={busy}
                  className={inputClass}
                />
              </label>

              {(message || authError) && (
                <p
                  role="alert"
                  className={`text-sm rounded-md px-3 py-2 border ${
                    message?.tone === "info"
                      ? "text-registrar bg-teal-50 border-teal-200"
                      : "text-seal bg-red-50 border-red-200"
                  }`}
                >
                  {message?.text || authError}
                </p>
              )}

              <button
                type="submit"
                disabled={busy || status === "loading"}
                className="w-full rounded-md bg-ink px-3 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 transition-colors disabled:opacity-60 cursor-pointer"
              >
                {busy ? "Please wait…" : isSignIn ? "Sign in" : "Create account"}
              </button>
            </form>

            <p className="text-sm text-ink-soft text-center mt-5">
              {isSignIn ? "New to CertifyX?" : "Already have an account?"}{" "}
              <button
                type="button"
                onClick={() => {
                  setMode(isSignIn ? "signup" : "signin");
                  setMessage(null);
                }}
                className="font-semibold text-accent hover:text-accent-hover cursor-pointer"
              >
                {isSignIn ? "Create an account" : "Sign in"}
              </button>
            </p>
          </>
        )}
      </div>
    </div>
  );
}
