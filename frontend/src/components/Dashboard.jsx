import { motion } from "framer-motion";
import VerdictStamp from "./VerdictStamp";
import LedgerRow from "./LedgerRow";
import ReportDownloader from "./ReportDownloader";

const CHECK_LABELS = {
  roll_no_match: "Roll number",
  reg_no_match: "Register number",
  candidate_name_match: "Candidate name",
  total_marks_match: "Total marks",
  institution_match: "Issuing institution",
};

const VERDICT_MESSAGES = {
  GENUINE: "This certificate matches the official record.",
  SUSPICIOUS: "Some details don't match the official record.",
  FAKE: "This certificate doesn't match the official record.",
  UNVERIFIED: "We couldn't reach the official record to verify this certificate.",
};

const VERDICT_BADGE_STYLES = {
  GENUINE: "bg-emerald-50 border-emerald-200 text-emerald-800",
  SUSPICIOUS: "bg-amber-50 border-amber-200 text-amber-800",
  FAKE: "bg-red-50 border-red-200 text-red-700",
  UNVERIFIED: "bg-amber-50 border-amber-200 text-amber-800",
};

function CheckMark({ ok }) {
  return ok ? (
    <svg width="15" height="15" viewBox="0 0 16 16"
      className="text-emerald-600 shrink-0" aria-hidden="true">
      <path d="M3 8.5l3 3 7-7" stroke="currentColor" strokeWidth="2"
        fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ) : (
    <svg width="15" height="15" viewBox="0 0 16 16"
      className="text-red-500 shrink-0" aria-hidden="true">
      <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="2"
        fill="none" strokeLinecap="round" />
    </svg>
  );
}

function LoadingState({ phaseLabel, phaseSublabel }) {
  return (
    <div
      className="bg-surface border border-line rounded-lg h-[260px] flex flex-col items-center justify-center gap-3 text-center px-6"
      role="status"
      aria-live="polite"
    >
      <div className="w-12 h-12 rounded-full border-2 border-line border-t-accent animate-spin" />
      <div className="space-y-1">
        <p className="text-sm font-semibold text-ink">{phaseLabel}</p>
        {phaseSublabel && <p className="text-xs text-ink-soft">{phaseSublabel}</p>}
      </div>
    </div>
  );
}

function EmptyState({ cancelled }) {
  return (
    <div className="bg-surface/60 border border-dashed border-line rounded-lg h-[260px] flex flex-col items-center justify-center gap-2.5 text-center px-8">
      <svg width="32" height="32" viewBox="0 0 24 24" fill="none"
        className="text-ink-muted" aria-hidden="true">
        <path d="M5 3h9l5 5v13a1 1 0 01-1 1H5a1 1 0 01-1-1V4a1 1 0 011-1z"
          stroke="currentColor" strokeWidth="1.4" />
        <path d="M14 3v5h5" stroke="currentColor" strokeWidth="1.4" />
      </svg>
      <p className="text-sm text-ink-soft max-w-[34ch]">
        {cancelled
          ? "Verification cancelled. Upload a certificate or click Verify Certificate to retry."
          : "Upload an SSLC, HSC or NPTEL certificate on the left to view its verification report."}
      </p>
    </div>
  );
}

const NPTEL_CHECK_LABELS = {
  roll_format: "Roll number has the NPTEL format",
  roll_matches_session_year: "Roll number year matches the session",
  session_is_valid: "Course session is a real NPTEL session",
  score_ranges: "Assignment and exam scores are in range",
  score_adds_up: "Scores add up to the consolidated score",
  qr_matches_roll: "QR link names the same roll number",
};

const PORTAL_LABELS = {
  roll_no_match: "Roll number",
  candidate_name_match: "Candidate name",
  course_title_match: "Course title",
  total_marks_match: "Consolidated score",
  institution_match: "Institution",
};
const PORTAL_FIELD = {
  roll_no_match: "roll_no",
  candidate_name_match: "candidate_name",
  course_title_match: "course_title",
  total_marks_match: "total_marks",
  institution_match: "institution",
};
const SOURCE_LABELS = {
  pdf_text: "Portal PDF (text)",
  pdf_ocr: "Portal PDF (OCR)",
  unavailable: "Not available",
  blocked: "Blocked",
};

function Result({ value }) {
  const tone = value === true ? "text-registrar" : value === false ? "text-seal" : "text-ink-muted";
  return (
    <span className={`font-semibold shrink-0 ${tone}`}>
      {value === true ? "Match" : value === false ? "Differs" : "Not compared"}
    </span>
  );
}

function NptelChecks({ nptel }) {
  const lookup = nptel.official_lookup;
  const cmp = nptel.official_comparison;
  const compared = cmp && (cmp.source === "pdf_text" || cmp.source === "pdf_ocr");
  return (
    <div className="bg-white border border-line rounded-lg p-5 space-y-4">
      <div>
        <h3 className="font-display text-sm font-semibold text-ink pb-2.5 mb-3 border-b border-line">
          NPTEL consistency checks
        </h3>
        <ul className="space-y-1.5 text-xs">
          {Object.entries(NPTEL_CHECK_LABELS).map(([key, label]) => {
            const value = nptel.checks?.[key];
            const tone = value === true ? "text-registrar" : value === false ? "text-seal" : "text-ink-muted";
            const mark = value === true ? "Pass" : value === false ? "Fail" : "Not checked";
            return (
              <li key={key} className="flex justify-between gap-3">
                <span className="text-ink-soft">{label}</span>
                <span className={`font-semibold shrink-0 ${tone}`}>{mark}</span>
              </li>
            );
          })}
        </ul>
      </div>

      <div>
        <div className="flex items-baseline justify-between gap-2 flex-wrap pb-2.5 mb-3 border-b border-line">
          <h3 className="font-display text-sm font-semibold text-ink">NPTEL portal comparison</h3>
          <span className="text-[11px] font-mono text-ink-soft">
            {SOURCE_LABELS[cmp?.source] || "Not performed"}
            {compared && ` · ${cmp.score}/100`}
          </span>
        </div>
        {compared ? (
          <ul className="space-y-1.5 text-xs">
            {Object.entries(PORTAL_LABELS).map(([key, label]) => {
              const value = cmp.checks?.[key];
              const field = PORTAL_FIELD[key];
              return (
                <li key={key}>
                  <div className="flex justify-between gap-3">
                    <span className="text-ink-soft">{label}</span>
                    <Result value={value} />
                  </div>
                  {value === false && (
                    <p className="text-[11px] font-mono text-seal mt-0.5 pl-1">
                      Uploaded: {String(nptel.fields?.[field] ?? "—")} · Portal: {String(cmp.portal_fields?.[field] ?? "—")}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-xs text-ink-soft">
            {lookup?.error || cmp?.error || "Portal comparison was not performed."}
          </p>
        )}
        {compared && cmp.notes?.length > 0 && (
          <p className="text-[11px] text-caution mt-2">
            Some fields on your image read poorly (
            {cmp.notes.map((note) => note.replace(/_ocr_noisy?/, "").replace(/_/g, " ")).join(", ")}
            ). A sharper or tighter crop allows a full comparison.
          </p>
        )}
        <ForensicSummary summary={nptel?.forensic_summary} />
        <StructuralFlags flags={nptel?.structural_flags} />
        <TamperNote analysis={nptel?.tamper_analysis} />
      </div>
    </div>
  );
}

const FLAG_STYLES = {
  critical: "border-seal/40 bg-seal/5 text-seal",
  warning: "border-caution/40 bg-caution/5 text-caution",
  info: "border-line bg-surface text-ink-soft",
};

function StructuralFlags({ flags }) {
  if (!Array.isArray(flags) || flags.length === 0) return null;
  return (
    <div className="mt-3 pt-2.5 border-t border-line">
      <span className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">Layout checks</span>
      <ul className="mt-1.5 space-y-1.5">
        {flags.map((flag) => (
          <li key={flag.code}
            className={`text-[11px] rounded-md border px-2 py-1.5 ${FLAG_STYLES[flag.severity] || FLAG_STYLES.info}`}>
            <span className="font-semibold uppercase tracking-wide mr-1.5">{flag.severity}</span>
            {flag.detail || flag.code.replace(/_/g, " ")}
          </li>
        ))}
      </ul>
    </div>
  );
}

const RISK_TEXT = { low: "Low", review: "Worth a look", elevated: "Elevated" };

function ForensicSummary({ summary }) {
  if (!summary) return null;
  const tone = summary.risk_level === "elevated" ? "text-seal"
    : summary.risk_level === "review" ? "text-caution" : "text-ink";
  return (
    <div className="mt-3 pt-2.5 border-t border-line">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">Forensic summary</span>
        <span className={`text-xs font-semibold ${tone}`}>{RISK_TEXT[summary.risk_level] || summary.risk_level}</span>
      </div>
      <p className="text-[11px] text-ink-muted mt-1">{summary.summary}</p>
    </div>
  );
}

const TAMPER_STATUS_TEXT = {
  telemetry: "Below the review threshold. Shown for information; it does not change the verdict.",
  telemetry_overridden_by_portal:
    "Above the review threshold, but the NPTEL portal confirmed this certificate, so the verdict is unchanged. " +
    "Image forensics is sensitive to compression (for example WhatsApp copies).",
  escalated: "At or above the review threshold while the portal could not confirm the certificate, so the result was raised to Suspicious.",
};

function TamperNote({ analysis }) {
  const hasScore = analysis && typeof analysis === "object" && typeof analysis.probability === "number";
  if (!hasScore) {
    return (
      <p className="text-[11px] text-ink-muted mt-3 pt-2.5 border-t border-line">
        Image tamper analysis is not enabled for NPTEL on this server.
      </p>
    );
  }
  const pct = Math.round(analysis.probability * 100);
  const thr = Math.round((analysis.threshold ?? 0.74) * 100);
  const tone = analysis.status === "escalated" ? "text-seal"
    : analysis.flagged ? "text-caution" : "text-ink";
  return (
    <div className="mt-3 pt-2.5 border-t border-line">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">Image tamper analysis</span>
        <span className={`font-mono text-xs ${tone}`}>
          {pct}% <span className="text-ink-muted">vs {thr}% threshold</span>
        </span>
      </div>
      <p className="text-[11px] text-ink-muted mt-1">
        {TAMPER_STATUS_TEXT[analysis.status] || TAMPER_STATUS_TEXT.telemetry}
      </p>
    </div>
  );
}

function DetailsCard({ displayMetadata, extractedMetadata, checks, hasOfficialData, nptel }) {
  const fromOfficial = displayMetadata?.source === "official_record";
  const nf = nptel?.fields || {};

  const fields = [
    { label: "Candidate", key: "candidate_name", checkKey: "candidate_name_match" },
    { label: "Roll number", key: "roll_no", checkKey: "roll_no_match" },
    { label: "Register number", key: "reg_no", checkKey: "reg_no_match" },
    { label: "Total marks", key: "total_marks", checkKey: "total_marks_match" },
    { label: "Institution", key: "institution", checkKey: "institution_match" },
  ].filter((f) => !(nptel && f.key === "reg_no"));
  const nptelRows = nptel
    ? [
        ["Course", nf.course_title],
        ["Session", nf.session],
        ["Assignments / exam", nf.assignment_score != null && nf.exam_score != null
          ? `${nf.assignment_score}/25 · ${nf.exam_score}/75` : null],
        ["Credits recommended", nf.credits],
      ]
    : [];

  return (
    <div className="bg-white border border-line rounded-lg p-5">
      <div className="flex items-center justify-between pb-2.5 mb-3 border-b border-line gap-2 flex-wrap">
        <h3 className="font-display text-sm font-semibold text-ink">
          Verified certificate details
        </h3>
        {fromOfficial ? (
          <span className="select-none cursor-default text-[11px] font-medium text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full inline-flex items-center gap-1">
            <svg width="10" height="10" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path d="M3 8.5l3 3 7-7" stroke="currentColor" strokeWidth="2.5"
                strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            Official record
          </span>
        ) : (
          <span className="select-none cursor-default text-[11px] font-medium text-amber-800 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full">
            OCR extracted
          </span>
        )}
      </div>

      <div>
        {fields.map(({ label, key, checkKey }) => {
          const matched = hasOfficialData
            ? checks[checkKey] === true
              ? true
              : checks[checkKey] === false
              ? false
              : undefined
            : undefined;
          const officialVal = displayMetadata?.[key];
          const ocrVal = extractedMetadata?.[key];
          const showOcrDiff =
            hasOfficialData &&
            matched === false &&
            ocrVal &&
            String(ocrVal) !== String(officialVal || "");

          return (
            <div key={key}>
              <LedgerRow label={label} value={officialVal} matched={matched} />
              {showOcrDiff && (
                <p className="text-[11px] font-mono text-red-700 -mt-0.5 mb-1.5 pl-1">
                  OCR read: {ocrVal}
                </p>
              )}
            </div>
          );
        })}
        {nptelRows.map(([label, value]) => (
          <LedgerRow key={label} label={label} value={value} matched={undefined} />
        ))}
      </div>

      {!fromOfficial && (
        <p className="text-xs text-ink-muted mt-3 pt-2.5 border-t border-line">
          {displayMetadata
            ? "Extracted via OCR (official record unavailable or QR absent)."
            : "No details could be extracted from this certificate."}
        </p>
      )}
    </div>
  );
}

export default function Dashboard({
  results,
  loading,
  simulating = false,
  cancelled = false,
}) {
  if (simulating) {
    return (
      <LoadingState
        phaseLabel="Running simulated capture"
        phaseSublabel="Optical & multispectral scan before live verification."
      />
    );
  }
  if (loading) {
    return (
      <LoadingState
        phaseLabel="Verifying certificate"
        phaseSublabel="Checking QR code, OCR fields, official board record, and AI models."
      />
    );
  }
  if (!results) return <EmptyState cancelled={cancelled} />;

  const {
    final_decision,
    confidence_score,
    extracted_metadata,
    display_metadata,
    qr_verification,
    official_verification,
    ml_verification,
  } = results;

  if (final_decision === "ERROR") {
    const errorMsg = extracted_metadata?.error || "";
    const isServerError =
      results.error_type === "SERVER_ERROR" ||
      (results.http_status != null && results.http_status >= 500) ||
      /server returned http 5\d\d|failed \(5\d\d\)|step [123] failed \(5\d\d\)|no verification payload|tesseract|ocr encode failed/i.test(
        errorMsg
      );
    const isNetworkError =
      !isServerError &&
      (results.error_type === "NETWORK_ERROR" ||
        /failed to fetch|networkerror|load failed|couldn't reach|unreachable/i.test(
          errorMsg
        ));

    const stampVerdict = isServerError
      ? "SERVER_ERROR"
      : isNetworkError
      ? "NETWORK_ERROR"
      : "ERROR";

    const heading = isServerError
      ? "Server error"
      : isNetworkError
      ? "Verification server unreachable"
      : "We couldn't read this file";

    return (
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        className="bg-white border border-line rounded-lg p-8 flex flex-col items-center text-center gap-4"
      >
        <VerdictStamp verdict={stampVerdict} confidence={confidence_score} />
        <div>
          <h2 className="font-display text-lg font-semibold text-ink mb-1">
            {heading}
          </h2>
          <p className="text-sm text-ink-soft max-w-md">
            {isServerError ? (
              <>
                {errorMsg || "The verification server encountered an internal error."}{" "}
                Check backend logs and try again shortly.
              </>
            ) : isNetworkError ? (
              <>
                {errorMsg || "Couldn't reach the verification server."}{" "}
                Ensure the backend is running and reachable, then retry.
              </>
            ) : (
              <>
                {errorMsg || "Something went wrong while processing this certificate."}{" "}
                Try a clearer photo, or upload it as a PDF.
              </>
            )}
          </p>
        </div>
      </motion.div>
    );
  }

  const officialStatus = official_verification?.status;
  const checks = official_verification?.checks || {};
  const hasOfficialData = officialStatus === "MATCHED";
  const matchCount = Object.values(checks).filter(Boolean).length;
  const totalChecks = Object.keys(CHECK_LABELS).length;
  const verdictMessage = VERDICT_MESSAGES[final_decision] ?? "Result inconclusive.";
  const verdictPillClass =
    VERDICT_BADGE_STYLES[final_decision] ||
    "bg-slate-100 border-line text-ink-soft";

  const shownData = display_metadata || {
    candidate_name: extracted_metadata?.candidate_name,
    roll_no: extracted_metadata?.roll_no,
    reg_no: extracted_metadata?.reg_no,
    total_marks: extracted_metadata?.total_marks,
    institution: extracted_metadata?.institution,
    source: "ocr_extraction",
  };

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="space-y-5">
      {/* 1. Primary Verdict Card + PDF Download */}
      <div className="bg-white border border-line rounded-lg p-6 flex items-center gap-6 flex-wrap shadow-xs">
        <VerdictStamp verdict={final_decision} confidence={confidence_score} />
        <div className="flex-1 min-w-[210px] space-y-2">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2">
              <span
                className={`select-none cursor-default text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${verdictPillClass}`}
              >
                {final_decision}
              </span>
              {results.doc_type_used && (
                <span className="select-none cursor-default text-[11px] font-mono px-2 py-0.5 rounded-full border border-line bg-surface text-ink-soft">
                  {results.doc_type_used}
                </span>
              )}
            </div>
            <ReportDownloader results={results} compact />
          </div>

          <p className="font-display text-xl font-semibold text-ink leading-snug">
            {verdictMessage}
          </p>

          <div className="flex items-baseline gap-4 flex-wrap text-xs text-ink-soft">
            <span>
              Confidence:{" "}
              <span className="font-mono text-ink font-semibold">
                {confidence_score}%
              </span>
            </span>
            {(results.decision_reason || ml_verification?.explanation) && (
              <span>{results.decision_reason || ml_verification?.explanation}</span>
            )}
          </div>

          {ml_verification?.override_applied && (
            <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-md px-3 py-1.5">
              {ml_verification.override_applied}
            </p>
          )}
        </div>
      </div>

      {/* 2. Verified Certificate Details + Board Check & QR */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <DetailsCard
          displayMetadata={shownData}
          extractedMetadata={extracted_metadata}
          checks={checks}
          hasOfficialData={hasOfficialData}
          nptel={results.nptel_verification}
        />

        <div className="space-y-5">
          {results.nptel_verification && <NptelChecks nptel={results.nptel_verification} />}
          {!results.nptel_verification && (
          <div className="bg-white border border-line rounded-lg p-5">
            <div className="flex items-baseline justify-between mb-3 gap-2 flex-wrap border-b border-line pb-2.5">
              <h3 className="font-display text-sm font-semibold text-ink">
                Issuing board check
              </h3>
              {hasOfficialData && (
                <span className="select-none cursor-default text-[11px] font-mono text-ink-soft">
                  {matchCount}/{totalChecks} match ({official_verification?.score ?? 0}/100)
                </span>
              )}
            </div>

            {hasOfficialData ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2">
                {Object.entries(CHECK_LABELS).map(([key, label]) => (
                  <div key={key} className="flex items-center gap-2 text-xs">
                    <CheckMark ok={Boolean(checks[key])} />
                    <span className="text-ink">{label}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-ink-soft">
                {officialStatus === "UNAVAILABLE"
                  ? "QR found, but the issuing board's record could not be reached."
                  : qr_verification?.data
                  ? "QR found, but the official record check was skipped."
                  : "No QR code found — board cross-check unavailable."}
              </p>
            )}
          </div>
          )}

          <div className="bg-white border border-line rounded-lg p-5">
            <h3 className="font-display text-sm font-semibold text-ink border-b border-line pb-2.5 mb-3">
              QR code
            </h3>
            {qr_verification?.status === "SCANNED" ? (
              <div className="space-y-1.5">
                <LedgerRow label="Domain" value={qr_verification.domain} />
                <LedgerRow label="HTTPS" value={qr_verification.is_secure ? "Yes" : "No"} />
                <LedgerRow
                  label="Official domain"
                  value={qr_verification.domain_authenticity ? "Yes" : "No"}
                />
                <p className="text-[11px] text-ink-muted break-all font-mono mt-2 bg-surface border border-line rounded-md p-2">
                  {qr_verification.data}
                </p>
              </div>
            ) : (
              <p className="text-xs text-ink-soft">
                No QR code detected on this certificate.
              </p>
            )}
          </div>
        </div>
      </div>
    </motion.div>
  );
}
