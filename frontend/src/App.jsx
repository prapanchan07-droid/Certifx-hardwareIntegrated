import { useEffect, useState } from "react";
import { useAuth } from "./auth/AuthContext";
import LoginCard from "./components/LoginCard";
import Sidebar from "./components/Sidebar";
import Workbench from "./components/Workbench";
import AnalyticsView from "./components/AnalyticsView";
import HistoryView from "./components/HistoryView";
import AdminView from "./components/AdminView";

function Splash({ children }) {
  return (
    <div className="min-h-screen bg-surface flex items-center justify-center px-4 text-center">
      <div className="text-sm text-ink-soft max-w-sm space-y-3">{children}</div>
    </div>
  );
}

const SIDEBAR_KEY = "certifyx.sidebar.collapsed";

function initialCollapsed() {
  try {
    const saved = window.localStorage.getItem(SIDEBAR_KEY);
    if (saved !== null) return saved === "1";
  } catch {
    /* storage unavailable */
  }
  return window.innerWidth < 768;
}

export default function App() {
  const { status, error, user, isAdmin, signOut } = useAuth();
  const [view, setView] = useState("verify"); // verify | dashboard | history | admin
  const [workbenchKey, setWorkbenchKey] = useState(0);
  const [collapsed, setCollapsed] = useState(initialCollapsed);
  const [historyVersion, setHistoryVersion] = useState(0);

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
    } catch {
      /* storage unavailable */
    }
  }, [collapsed]);

  if (status === "loading") return <Splash>Loading…</Splash>;
  if (status === "signedOut") return <LoginCard />;
  if (status === "error") {
    return (
      <Splash>
        <p role="alert" className="text-seal">{error}</p>
        <button type="button" onClick={signOut}
          className="font-semibold text-accent hover:text-accent-hover cursor-pointer">
          Sign out
        </button>
      </Splash>
    );
  }

  // A role downgrade must not leave the Admin screen open.
  const current = view === "admin" && !isAdmin ? "verify" : view;

  const select = (id) => {
    // Choosing "New Verification" while already on it starts a fresh run.
    if (id === "verify" && current === "verify") setWorkbenchKey((k) => k + 1);
    setView(id);
  };

  return (
    <div className="min-h-screen bg-canvas">
      <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)}
        view={current} onSelect={select} user={user} isAdmin={isAdmin} onSignOut={signOut}
        historyVersion={historyVersion} />

      <div className={`transition-[padding] duration-200 ${collapsed ? "pl-16" : "pl-64"}`}>
        {/* The workbench stays mounted so a running verification survives screen switches. */}
        <div hidden={current !== "verify"}><Workbench key={workbenchKey} onVerified={() => setHistoryVersion((v) => v + 1)} /></div>
        {current !== "verify" && (
          <main className="max-w-7xl mx-auto px-6 py-6">
            {current === "dashboard" && <AnalyticsView active />}
            {current === "history" && (
              <HistoryView active onHistoryChanged={() => setHistoryVersion((v) => v + 1)} />
            )}
            {current === "admin" && <AdminView active />}
          </main>
        )}
      </div>
    </div>
  );
}
