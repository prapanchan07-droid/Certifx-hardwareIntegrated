import { useEffect, useState } from "react";
import SealMark from "./SealMark";
import { VerdictPill } from "./HistoryTable";
import { fetchMyHistory } from "../lib/api";

const ICONS = {
  verify: "M12 5v14M5 12h14",
  dashboard: "M4 13h6V4H4zM14 20h6V4h-6zM4 20h6v-4H4z",
  history: "M12 7v5l3 2M3 12a9 9 0 1 0 3-6.7M3 4v4h4",
  admin: "M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6z",
  panel: "M4 5h16v14H4zM9 5v14",
  out: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
};

function Icon({ name }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      <path d={ICONS[name]} />
    </svg>
  );
}

function NavItem({ id, label, icon, current, collapsed, onSelect }) {
  const on = current === id;
  return (
    <button type="button" onClick={() => onSelect(id)} title={collapsed ? label : undefined}
      aria-current={on ? "page" : undefined}
      className={`w-full flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium cursor-pointer transition-colors ${
        on ? "bg-accent/10 text-accent" : "text-ink-soft hover:bg-surface hover:text-ink"
      } ${collapsed ? "justify-center px-0" : ""}`}>
      <Icon name={icon} />
      {!collapsed && <span className="truncate">{label}</span>}
    </button>
  );
}

export default function Sidebar({ collapsed, onToggle, view, onSelect, user, isAdmin, onSignOut, historyVersion = 0 }) {
  const [recent, setRecent] = useState([]);

  // Refreshed whenever the user moves between screens or deletes history.
  useEffect(() => {
    const controller = new AbortController();
    fetchMyHistory({ limit: 6 }, { signal: controller.signal })
      .then(setRecent)
      .catch(() => {});
    return () => controller.abort();
  }, [view, historyVersion]);

  const email = user?.email || "";
  const name = email.split("@")[0] || "Account";

  return (
    <aside aria-label="Main navigation"
      className={`fixed inset-y-0 left-0 z-30 flex flex-col bg-white border-r border-line transition-[width] duration-200 ${
        collapsed ? "w-16" : "w-64"
      }`}>
      <div className={`flex items-center gap-2 px-3 py-4 ${collapsed ? "flex-col" : "justify-between"}`}>
        <div className="flex items-center gap-2 min-w-0">
          <SealMark />
          {!collapsed && <span className="font-display text-lg font-bold text-ink truncate">CertifyX</span>}
        </div>
        <button type="button" onClick={onToggle}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed}
          className="p-1.5 rounded-md text-ink-soft hover:bg-surface cursor-pointer">
          <Icon name="panel" />
        </button>
      </div>

      <nav className="px-2 space-y-1">
        <NavItem id="verify" label="New Verification" icon="verify" current={view} collapsed={collapsed} onSelect={onSelect} />
        <NavItem id="dashboard" label="Dashboard" icon="dashboard" current={view} collapsed={collapsed} onSelect={onSelect} />
        <NavItem id="history" label="My History" icon="history" current={view} collapsed={collapsed} onSelect={onSelect} />
      </nav>

      {isAdmin && (
        <nav className="px-2 mt-4" aria-label="Admin">
          {!collapsed && <p className="px-3 mb-1 text-[11px] font-semibold uppercase tracking-wide text-ink-muted">Admin</p>}
          <NavItem id="admin" label="Admin Overview" icon="admin" current={view} collapsed={collapsed} onSelect={onSelect} />
        </nav>
      )}

      <div className="flex-1 min-h-0 mt-4 px-2 overflow-y-auto">
        {!collapsed && recent.length > 0 && (
          <>
            <p className="px-3 mb-1 text-[11px] font-semibold uppercase tracking-wide text-ink-muted">Recent verifications</p>
            <ul>
              {recent.map((row) => (
                <li key={row.id}>
                  <button type="button" onClick={() => onSelect("history")}
                    title={`${row.filename || "Untitled"} · ${row.verdict}`}
                    className="w-full flex items-center justify-between gap-2 rounded-lg px-3 py-1.5 text-left text-xs text-ink-soft hover:bg-surface cursor-pointer">
                    <span className="truncate">{row.filename || `${row.doc_type.toUpperCase()} certificate`}</span>
                    <span className="shrink-0 scale-90 origin-right"><VerdictPill verdict={row.verdict} /></span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>

      <div className={`border-t border-line p-3 ${collapsed ? "flex flex-col items-center gap-2" : ""}`}>
        <div className={`flex items-center gap-2.5 ${collapsed ? "justify-center" : ""}`}>
          <span title={collapsed ? email : undefined} aria-hidden="true"
            className="shrink-0 w-8 h-8 rounded-full bg-ink text-white text-sm font-semibold flex items-center justify-center uppercase">
            {name[0] || "?"}
          </span>
          {!collapsed && (
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-ink truncate">{name}</p>
              <p className="text-xs text-ink-muted truncate" title={email}>{email}</p>
            </div>
          )}
          {!collapsed && (
            <span className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full border ${
              isAdmin ? "border-accent/30 bg-accent/10 text-accent" : "border-line bg-surface text-ink-soft"
            }`}>
              {isAdmin ? "admin" : "user"}
            </span>
          )}
        </div>
        <button type="button" onClick={onSignOut} title="Sign out"
          className={`mt-2 flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-ink-soft hover:bg-surface hover:text-ink cursor-pointer ${
            collapsed ? "mt-0 px-2" : "w-full"
          }`}>
          <Icon name="out" />
          {!collapsed && <span>Sign out</span>}
        </button>
      </div>
    </aside>
  );
}
