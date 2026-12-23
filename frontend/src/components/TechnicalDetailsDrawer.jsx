import { useState } from "react";

const SIMULATED_CHANNEL_FILTERS = {
  rgb: {
    label: "White-Light RGB",
    filterClass: "",
  },
  uv: {
    label: "UV-365nm",
    filterClass: "contrast-150 saturate-150 hue-rotate-180 brightness-90",
  },
  ir: {
    label: "IR-850nm",
    filterClass: "grayscale contrast-150 brightness-110",
  },
};

function ChevronIcon({ open }) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      className={`transition-transform duration-200 ${open ? "rotate-180" : ""}`}
      aria-hidden="true"
    >
      <path
        d="M6 9l6 6 6-6"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

const STATUS_PILL = {
  idle: { label: "Pending", cls: "bg-white border-line text-ink-muted" },
  running: { label: "Running", cls: "bg-amber-50 border-amber-200 text-amber-800" },
  completed: { label: "Done", cls: "bg-emerald-50 border-emerald-200 text-emerald-800" },
  skipped: { label: "Skipped", cls: "bg-white border-line text-ink-muted" },
  cancelled: { label: "Cancelled", cls: "bg-red-50 border-red-200 text-red-700" },
  error: { label: "Error", cls: "bg-red-50 border-red-200 text-red-700" },
};

export default function TechnicalDetailsDrawer({ simSteps, stagedFile }) {
  const [isOpen, setIsOpen] = useState(false);
  const [simChannel, setSimChannel] = useState("rgb");

  const channelCfg =
    SIMULATED_CHANNEL_FILTERS[simChannel] || SIMULATED_CHANNEL_FILTERS.rgb;

  return (
    <section
      aria-label="Simulation preview and step summary"
      className="bg-surface border border-line rounded-lg p-4"
    >
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-ink">
            Optical &amp; Multispectral Simulation
          </span>
          <span className="select-none cursor-default text-[10px] font-mono px-2 py-0.5 rounded-full border bg-amber-50 border-amber-200 text-amber-700">
            Simulated
          </span>
        </div>

        <button
          type="button"
          onClick={() => setIsOpen((prev) => !prev)}
          aria-expanded={isOpen}
          className="cursor-pointer inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md border border-line bg-white text-ink hover:bg-slate-50 hover:border-slate-300 transition-colors"
        >
          <span>{isOpen ? "Hide Simulation" : "Show Simulation"}</span>
          <ChevronIcon open={isOpen} />
        </button>
      </div>

      {isOpen && (
        <div className="mt-4 pt-4 border-t border-line grid grid-cols-1 md:grid-cols-2 gap-5">
          {/* Short Step Status Summary */}
          <div className="space-y-2">
            <h3 className="text-xs font-semibold text-ink uppercase tracking-wider">
              Step Summary
            </h3>
            <ul className="space-y-2">
              {simSteps.map((step) => {
                const isLive = step.kind === "LIVE_API";
                const pill = STATUS_PILL[step.status] || STATUS_PILL.idle;
                return (
                  <li
                    key={step.id}
                    className="bg-white border border-line rounded-md px-3 py-2 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-ink truncate">
                        {step.number}. {step.title}
                      </p>
                      <p className="text-[11px] text-ink-soft truncate">
                        {step.subtitle}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span
                        className={`select-none cursor-default text-[10px] font-mono px-2 py-0.5 rounded-full border ${
                          isLive
                            ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                            : "bg-amber-50 border-amber-200 text-amber-700"
                        }`}
                      >
                        {isLive ? "Live" : "Simulated"}
                      </span>
                      <span
                        className={`select-none cursor-default text-[10px] font-mono px-2 py-0.5 rounded-full border ${pill.cls}`}
                      >
                        {step.elapsedMs != null && step.status === "completed"
                          ? `${(step.elapsedMs / 1000).toFixed(1)}s`
                          : pill.label}
                      </span>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>

          {/* Compact RGB / UV / IR Channel Switcher */}
          <div className="space-y-2.5">
            <h3 className="text-xs font-semibold text-ink uppercase tracking-wider">
              Channel View
            </h3>

            <div className="flex items-center gap-1.5 flex-wrap">
              {Object.entries(SIMULATED_CHANNEL_FILTERS).map(([key, cfg]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setSimChannel(key)}
                  className={`cursor-pointer text-xs font-medium px-3 py-1.5 rounded-md border transition-colors ${
                    simChannel === key
                      ? "bg-ink text-white border-ink"
                      : "bg-white text-ink border-line hover:bg-slate-50 hover:border-slate-300"
                  }`}
                >
                  {cfg.label}
                </button>
              ))}
            </div>

            {stagedFile?.previewUrl ? (
              <div className="relative h-36 bg-white border border-line rounded-md overflow-hidden">
                <img
                  src={stagedFile.previewUrl}
                  alt={`${channelCfg.label} simulated view of ${stagedFile.name}`}
                  className={`w-full h-full object-contain transition-all duration-300 ${channelCfg.filterClass}`}
                />
                <span className="select-none cursor-default absolute bottom-2 right-2 text-[10px] font-mono px-2 py-0.5 rounded-full bg-ink/85 text-white">
                  {channelCfg.label} · Simulated
                </span>
              </div>
            ) : (
              <div className="h-36 bg-white border border-dashed border-line rounded-md flex items-center justify-center px-4 text-center">
                <p className="text-xs text-ink-muted">
                  Upload a certificate image to preview simulated RGB, UV, and IR channels.
                </p>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
