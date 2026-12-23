import { useState, useRef } from "react";
import { motion } from "framer-motion";
import { MAX_SIZE_MB } from "../hooks/useVerificationWorkbench";

function UploadIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none"
      className="text-ink-muted" aria-hidden="true">
      <path d="M12 16V4M12 4l-4 4M12 4l4 4" stroke="currentColor"
        strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3"
        stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function PdfIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      className="text-ink-soft shrink-0" aria-hidden="true">
      <path d="M5 3h9l5 5v13a1 1 0 01-1 1H5a1 1 0 01-1-1V4a1 1 0 011-1z"
        stroke="currentColor" strokeWidth="1.5" />
      <path d="M14 3v5h5" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

function ArrowRightIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M5 12h14M13 6l6 6-6 6"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export default function FileUploader({
  docType,
  setDocType,
  stagedFile,
  validationError,
  onSelectFile,
  onRerun,
  onReset,
  onCancel,
  isBusy,
}) {
  const [isDragging, setIsDragging] = useState(false);
  const inputRef = useRef(null);

  const handleFilePick = (file) => {
    if (!file) return;
    if (inputRef.current) inputRef.current.value = "";
    onSelectFile(file);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    handleFilePick(e.dataTransfer.files[0]);
  };

  return (
    <div className="bg-white border border-line rounded-lg p-5 shadow-xs">
      <h2 className="font-display text-base font-semibold text-ink">
        Upload certificate
      </h2>
      <p className="text-xs text-ink-soft mt-1 mb-4">
        Choose certificate type and upload an image or PDF.
      </p>

      {/* Segmented Certificate Type Buttons */}
      <div
        role="group"
        aria-label="Certificate type"
        className="grid grid-cols-3 gap-1.5 bg-surface p-1 border border-line rounded-md mb-4"
      >
        {[["sslc", "10th SSLC"], ["hsc", "12th HSC"], ["nptel", "NPTEL"]].map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setDocType(id)}
            aria-pressed={docType === id}
            className={`cursor-pointer py-2 px-2 text-xs font-semibold rounded-sm transition-colors ${
              docType === id
                ? "bg-ink text-white shadow-xs"
                : "text-ink-soft hover:text-ink hover:bg-white"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <label
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center gap-2 h-40
          border-2 border-dashed rounded-md cursor-pointer transition-colors px-4 text-center
          ${isDragging
            ? "border-accent bg-accent/5"
            : "border-line bg-surface/60 hover:border-accent/60 hover:bg-surface"
          }`}
      >
        <UploadIcon />
        <span className="text-sm text-ink-soft">
          Drop certificate here, or{" "}
          <span className="text-accent font-semibold underline underline-offset-2">
            browse files
          </span>
        </span>
        <span className="text-xs text-ink-muted">
          JPG, PNG, WebP, or PDF · max {MAX_SIZE_MB} MB
        </span>
        <input
          ref={inputRef}
          type="file"
          className="hidden"
          onChange={(e) => handleFilePick(e.target.files[0])}
          accept="image/jpeg,image/png,image/webp,application/pdf"
        />
      </label>

      {validationError && (
        <p className="mt-3 text-xs font-medium text-red-700 bg-red-50 border border-red-200 rounded-md px-3 py-2" role="alert">
          {validationError}
        </p>
      )}

      {stagedFile && !validationError && (
        <motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          className="mt-4 pt-4 border-t border-line space-y-3"
        >
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="text-ink font-medium truncate">{stagedFile.name}</span>
            <div className="flex items-center gap-2 shrink-0">
              <span className="font-mono text-ink-muted">
                {(stagedFile.size / (1024 * 1024)).toFixed(2)} MB
              </span>
              <button
                type="button"
                onClick={onReset}
                className="cursor-pointer px-2 py-1 text-[11px] font-medium rounded border border-line bg-white text-ink-soft hover:text-ink hover:bg-surface transition-colors"
              >
                Clear
              </button>
            </div>
          </div>

          {stagedFile.previewUrl ? (
            <img
              src={stagedFile.previewUrl}
              alt={`Preview of ${stagedFile.name}`}
              className="w-full max-h-56 object-contain bg-surface rounded-md border border-line"
            />
          ) : (
            <div className="flex items-center gap-2 text-xs font-medium text-ink bg-surface rounded-md border border-line px-3 py-2.5 break-all">
              <PdfIcon />
              {stagedFile.name}
            </div>
          )}

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onRerun()}
              disabled={isBusy}
              className="cursor-pointer flex-1 py-2.5 px-4 text-xs font-semibold rounded-md bg-accent hover:bg-accent-hover text-white inline-flex items-center justify-center gap-2 shadow-xs disabled:opacity-60 disabled:cursor-not-allowed transition-colors"
            >
              <span>
                {isBusy ? "Verifying…" : `Verify Certificate (${docType.toUpperCase()})`}
              </span>
              {!isBusy && <ArrowRightIcon />}
            </button>
            {isBusy && (
              <button
                type="button"
                onClick={() => onCancel("Cancelled by user")}
                className="cursor-pointer py-2.5 px-3 text-xs font-semibold rounded-md border border-red-200 bg-white text-red-700 hover:bg-red-50 transition-colors"
              >
                Cancel
              </button>
            )}
          </div>
        </motion.div>
      )}
    </div>
  );
}
