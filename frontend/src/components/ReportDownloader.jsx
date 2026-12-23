import { useState, useRef, useEffect } from "react";
import {
  downloadReport,
  createLatestRequestController,
  isAbortError,
} from "../lib/api";

function DownloadIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M12 4v11m0 0l-4-4m4 4l4-4M4 17v2a1 1 0 001 1h14a1 1 0 001-1v-2"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export default function ReportDownloader({ results, compact = false }) {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState(null);
  const controllerRef = useRef(createLatestRequestController());

  useEffect(() => {
    const controller = controllerRef.current;
    return () => {
      controller.cancel();
    };
  }, []);

  const handleDownload = async () => {
    const req = controllerRef.current.begin();
    setDownloading(true);
    setError(null);

    try {
      const blob = await downloadReport(results, { signal: req.signal });
      if (!req.isCurrent()) return;

      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `verification-report-${
        results?.extracted_metadata?.roll_no ||
        results?.display_metadata?.roll_no ||
        "certificate"
      }.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      if (isAbortError(err) || !req.isCurrent()) return;
      setError("Couldn't generate PDF. Try again.");
    } finally {
      req.finish();
      if (req.isCurrent()) {
        setDownloading(false);
      }
    }
  };

  return (
    <div>
      <button
        type="button"
        onClick={handleDownload}
        disabled={downloading}
        className={`cursor-pointer inline-flex items-center justify-center gap-1.5 border border-line bg-white hover:bg-surface hover:border-slate-300 disabled:opacity-60 disabled:cursor-not-allowed text-ink font-medium rounded-md transition-colors ${
          compact ? "px-3.5 py-2 text-xs whitespace-nowrap" : "w-full py-2.5 text-sm"
        }`}
      >
        <DownloadIcon />
        <span>{downloading ? "Preparing PDF…" : "Download PDF"}</span>
      </button>
      {error && (
        <p className="text-xs text-red-700 mt-1.5" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
