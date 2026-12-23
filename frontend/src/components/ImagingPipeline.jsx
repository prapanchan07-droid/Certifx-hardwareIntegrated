function StepBadge({ step, isLive }) {
  if (step.status === "completed") {
    return (
      <span className="select-none w-5 h-5 rounded-full bg-emerald-600 text-white flex items-center justify-center text-[11px] font-mono shrink-0">
        ✓
      </span>
    );
  }
  if (step.status === "error" || step.status === "cancelled") {
    return (
      <span className="select-none w-5 h-5 rounded-full bg-red-600 text-white flex items-center justify-center text-[11px] font-mono shrink-0">
        !
      </span>
    );
  }
  if (step.status === "running") {
    return (
      <span
        className={`select-none w-5 h-5 rounded-full text-white flex items-center justify-center text-[11px] font-mono shrink-0 animate-pulse ${
          isLive ? "bg-accent" : "bg-amber-600"
        }`}
      >
        {step.number}
      </span>
    );
  }
  return (
    <span className="select-none w-5 h-5 rounded-full border border-line bg-white text-ink-muted flex items-center justify-center text-[11px] font-mono shrink-0">
      {step.number}
    </span>
  );
}

export default function ImagingPipeline({ simSteps, realVerification }) {
  return (
    <section
      aria-label="Verification pipeline progress"
      className="bg-surface border border-line rounded-lg p-3.5"
    >
      <ol className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {simSteps.map((step) => {
          const isLive = step.kind === "LIVE_API";
          const isRunning = step.status === "running";
          const isDone = step.status === "completed";
          const isSkipped = step.status === "skipped";
          const isFailed = step.status === "error" || step.status === "cancelled";

          const barColor = isDone
            ? "bg-emerald-600"
            : isFailed
            ? "bg-red-600"
            : isRunning
            ? isLive
              ? "bg-accent"
              : "bg-amber-600"
            : "bg-line";

          let statusText = "Pending";
          let statusPillClass = "bg-white border-line text-ink-muted";
          if (isRunning && isLive && realVerification.status === "running") {
            statusText = `${(realVerification.elapsedMs / 1000).toFixed(1)}s`;
            statusPillClass = "bg-blue-50 border-blue-200 text-blue-700";
          } else if (isRunning) {
            statusText = `${step.progress}%`;
            statusPillClass = "bg-amber-50 border-amber-200 text-amber-800";
          } else if (isDone) {
            statusText =
              step.elapsedMs != null ? `${(step.elapsedMs / 1000).toFixed(1)}s` : "Done";
            statusPillClass = "bg-emerald-50 border-emerald-200 text-emerald-800";
          } else if (isSkipped) {
            statusText = "Skipped";
            statusPillClass = "bg-white border-line text-ink-muted";
          } else if (step.status === "error") {
            statusText = "Error";
            statusPillClass = "bg-red-50 border-red-200 text-red-700";
          } else if (step.status === "cancelled") {
            statusText = "Cancelled";
            statusPillClass = "bg-red-50 border-red-200 text-red-700";
          }

          return (
            <li
              key={step.id}
              className={`rounded-md border px-3.5 py-2.5 bg-white transition-colors ${
                isRunning
                  ? isLive
                    ? "border-accent/50"
                    : "border-amber-300"
                  : isDone
                  ? "border-emerald-200"
                  : "border-line"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <StepBadge step={step} isLive={isLive} />
                  <span className="text-xs font-semibold text-ink truncate">
                    {step.number}. {step.title}
                  </span>
                </div>
                <span
                  className={`select-none cursor-default text-[10px] font-mono px-2 py-0.5 rounded-full border shrink-0 ${
                    isLive
                      ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                      : "bg-amber-50 border-amber-200 text-amber-700"
                  }`}
                >
                  {isLive ? "Live" : "Simulated"}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2 mt-1.5 text-[11px]">
                <span className="text-ink-soft truncate">{step.subtitle}</span>
                <span
                  className={`select-none cursor-default text-[10px] font-mono px-2 py-0.5 rounded-full border shrink-0 ${statusPillClass}`}
                >
                  {statusText}
                </span>
              </div>

              <div className="h-1 bg-slate-100 rounded-full overflow-hidden mt-2">
                <div
                  className={`h-full rounded-full transition-all duration-200 ${barColor} ${
                    isRunning && isLive ? "animate-pulse" : ""
                  }`}
                  style={{ width: `${isDone ? 100 : step.progress}%` }}
                />
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
