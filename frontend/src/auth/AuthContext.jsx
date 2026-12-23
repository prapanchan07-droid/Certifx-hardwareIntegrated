import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { fetchMe, setAuthHandlers } from "../lib/api";
import { isSupabaseConfigured, supabase } from "../lib/supabase";

const AuthContext = createContext(null);

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}

/**
 * status: "loading" | "signedOut" | "ready" | "error"
 * The role is whatever the backend reports for the token (GET /api/me), so the
 * UI never decides on its own who is an admin.
 */
export function AuthProvider({ children }) {
  const [status, setStatus] = useState(isSupabaseConfigured ? "loading" : "signedOut");
  const [session, setSession] = useState(undefined); // undefined = not read yet
  const [profile, setProfile] = useState(null); // { id, email, role }
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!supabase) return undefined;
    setAuthHandlers({
      getToken: async () => (await supabase.auth.getSession()).data.session?.access_token ?? null,
      onUnauthorized: () => {
        supabase.auth.signOut();
      },
    });
    supabase.auth.getSession().then(({ data }) => setSession(data.session ?? null));
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next ?? null));
    return () => data.subscription.unsubscribe();
  }, []);

  const accessToken = session?.access_token ?? null;
  const sessionKnown = session !== undefined;
  useEffect(() => {
    if (!isSupabaseConfigured) return undefined;
    if (!accessToken) {
      setProfile(null);
      setStatus(sessionKnown ? "signedOut" : "loading");
      return undefined;
    }
    const controller = new AbortController();
    // A silent token refresh must not blank the screen and unmount a running verification.
    setStatus((current) => (current === "ready" ? current : "loading"));
    fetchMe({ signal: controller.signal })
      .then((me) => {
        setProfile(me);
        setError(null);
        setStatus("ready");
      })
      .catch((err) => {
        if (err?.name === "AbortError") return;
        if (err?.status === 401) return; // handled by onUnauthorized -> signed out
        setProfile(null);
        setError(
          err?.status === 503
            ? "The server's sign-in service is not configured yet."
            : "Couldn't reach the verification server."
        );
        setStatus("error");
      });
    return () => controller.abort();
  }, [accessToken, sessionKnown]);

  const signInWithPassword = useCallback(async (email, password) => {
    const { error: err } = await supabase.auth.signInWithPassword({ email, password });
    if (err) throw new Error("Incorrect email or password.");
  }, []);

  const signUp = useCallback(async (email, password) => {
    const { data, error: err } = await supabase.auth.signUp({ email, password });
    if (err) throw new Error(err.message || "Couldn't create the account.");
    return { needsConfirmation: !data.session };
  }, []);

  const signInWithGoogle = useCallback(async () => {
    const { error: err } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: window.location.origin },
    });
    if (err) throw new Error("Google sign-in is not available right now.");
  }, []);

  const signOut = useCallback(async () => {
    await supabase?.auth.signOut();
  }, []);

  const value = useMemo(
    () => ({
      status,
      error,
      user: profile,
      isAdmin: profile?.role === "admin",
      configured: isSupabaseConfigured,
      signInWithPassword,
      signUp,
      signInWithGoogle,
      signOut,
    }),
    [status, error, profile, signInWithPassword, signUp, signInWithGoogle, signOut]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
