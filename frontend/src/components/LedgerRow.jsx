export default function LedgerRow({ label, value, matched }) {
  return (
    <div
      className={`flex items-baseline gap-2 py-1.5 rounded-sm transition-colors ${
        matched === true
          ? "bg-emerald-50/70 -mx-2 px-2"
          : matched === false
          ? "bg-red-50/70 -mx-2 px-2"
          : ""
      }`}
    >
      <span className="text-xs text-ink-soft shrink-0">{label}</span>
      <span
        className="flex-1 border-b border-dotted border-line -translate-y-[3px]"
        aria-hidden="true"
      />
      <span
        className={`text-xs font-mono text-right ${
          matched === true
            ? "text-emerald-700 font-semibold"
            : matched === false
            ? "text-red-700 font-medium"
            : "text-ink"
        }`}
      >
        {value || "—"}
      </span>
    </div>
  );
}
