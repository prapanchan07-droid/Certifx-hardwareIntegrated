import { SCANNER_PROFILES } from "../lib/simulation";

const HEALTH_UI = {
  checking: {
    label: "Checking…",
    dot: "bg-amber-500 animate-pulse",
    pill: "bg-amber-50 border-amber-200 text-amber-800",
  },
  online: {
    label: "Ready",
    dot: "bg-emerald-600",
    pill: "bg-emerald-50 border-emerald-200 text-emerald-800",
  },
  proxy_unverified: {
    label: "Proxy",
    dot: "bg-blue-600",
    pill: "bg-blue-50 border-blue-200 text-blue-800",
  },
  offline: {
    label: "Offline",
    dot: "bg-red-600",
    pill: "bg-red-50 border-red-200 text-red-700",
  },
};

function RefreshIcon({ spinning }) {
  return (
    <svg
      width="13"
      height="13"
      viewBox="0 0 24 24"
      fill="none"
      className={spinning ? "animate-spin" : ""}
      aria-hidden="true"
    >
      <path
        d="M21 12a9 9 0 11-2.64-6.36M21 3v6h-6"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function ScannerIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M4 7V5a1 1 0 011-1h3M20 7V5a1 1 0 00-1-1h-3M4 17v2a1 1 0 001 1h3M20 17v2a1 1 0 01-1 1h-3M3 12h18"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export default function ScannerControls({
  scannerStatus,
  scannerProfile,
  onProfileChange,
  onConnect,
  onDisconnect,
  systemHealth,
  onRefreshHealth,
  realVerification,
}) {
  const health = HEALTH_UI[systemHealth.status] || HEALTH_UI.offline;
  const isConnectedOrScanning =
    scannerStatus === "connected" || scannerStatus === "scanning";
  const isConnecting = scannerStatus === "connecting";

  return (
    <section
      aria-label="System status and virtual scanner controls"
      className="bg-surface border border-line rounded-lg px-4 py-3 flex items-center justify-between gap-4 flex-wrap"
    >
      <div className="flex items-center gap-3 flex-wrap">
        {/* Non-interactive Backend status pill */}
        <span
          title={systemHealth.error || undefined}
          className={`select-none cursor-default inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full border ${health.pill}`}
        >
          <span className={`w-2 h-2 rounded-full ${health.dot}`} aria-hidden="true" />
          <span>Backend: {health.label}</span>
        </span>

        {/* Outlined Refresh button */}
        <button
          type="button"
          onClick={onRefreshHealth}
          disabled={systemHealth.status === "checking"}
          className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md border border-line bg-white text-ink hover:bg-slate-50 hover:border-slate-300 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          <RefreshIcon spinning={systemHealth.status === "checking"} />
          Refresh
        </button>

        <span className="h-4 w-px bg-line hidden sm:inline-block" aria-hidden="true" />

        {/* Virtual Scanner Controls */}
        {!isConnectedOrScanning ? (
          <button
            type="button"
            onClick={onConnect}
            disabled={isConnecting}
            className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md border border-line bg-white text-ink hover:bg-slate-50 hover:border-slate-300 disabled:opacity-60 disabled:cursor-not-allowed transition-colors"
          >
            <ScannerIcon />
            {isConnecting ? "Connecting…" : "Connect Scanner"}
          </button>
        ) : (
          <div className="flex items-center gap-2 flex-wrap">
            <span className="select-none cursor-default inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full border bg-amber-50 border-amber-200 text-amber-800">
              <span
                className={`w-2 h-2 rounded-full ${
                  scannerStatus === "scanning"
                    ? "bg-accent animate-pulse"
                    : "bg-amber-600"
                }`}
                aria-hidden="true"
              />
              {scannerStatus === "scanning"
                ? "Scanner: Scanning"
                : "Scanner: Connected"}
            </span>

            <select
              aria-label="Virtual scanner profile"
              value={scannerProfile}
              onChange={(e) => onProfileChange(e.target.value)}
              disabled={scannerStatus === "scanning"}
              className="cursor-pointer bg-white border border-line rounded-md px-2.5 py-1.5 text-xs text-ink font-medium hover:border-slate-300 disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {Object.values(SCANNER_PROFILES).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name.replace(" (Simulated)", "")} ({p.dpi})
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={onDisconnect}
              className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md border border-red-200 bg-white text-red-700 hover:bg-red-50 transition-colors"
            >
              {scannerStatus === "scanning" ? "Abort & Disconnect" : "Disconnect"}
            </button>
          </div>
        )}
      </div>

      {/* Subtle non-interactive mode indicator */}
      <span className="select-none cursor-default text-xs text-ink-soft font-medium">
        {realVerification.status === "running"
          ? `Verifying (${(realVerification.elapsedMs / 1000).toFixed(1)}s)`
          : scannerStatus === "scanning"
          ? "Running simulated scan…"
          : isConnectedOrScanning
          ? "Simulation + Live Check"
          : "Direct Verification"}
      </span>
    </section>
  );
}
