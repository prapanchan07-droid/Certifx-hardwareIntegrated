import { useCallback, useEffect, useState } from "react";
import { clearMyHistory, deleteHistoryRecord, fetchMyHistory } from "../lib/api";
import HistoryTable from "./HistoryTable";

const PAGE = 25;

export default function HistoryView({ active, onHistoryChanged }) {
  const [rows, setRows] = useState([]);
  const [offset, setOffset] = useState(0);
  const [state, setState] = useState("loading"); // loading | ready | error
  const [message, setMessage] = useState("");
  const [deletingId, setDeletingId] = useState(null);
  const [clearing, setClearing] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const [feedback, setFeedback] = useState(null); // { kind: "success" | "error", text: string }

  const load = useCallback((nextOffset, signal) => {
    setState("loading");
    return fetchMyHistory({ limit: PAGE, offset: nextOffset }, { signal })
      .then((data) => {
        setRows(data);
        setOffset(nextOffset);
        setState("ready");
      })
      .catch((err) => {
        if (err?.name === "AbortError") return;
        setMessage(
          err?.status === 503
            ? "History isn't set up on the server yet."
            : "Couldn't load your history."
        );
        setState("error");
      });
  }, []);

  // Refetch every time the tab is opened so new verifications appear.
  useEffect(() => {
    if (!active) return undefined;
    const controller = new AbortController();
    setConfirmClear(false);
    setFeedback(null);
    load(0, controller.signal);
    return () => controller.abort();
  }, [active, load]);

  const busy = state === "loading" || deletingId !== null || clearing;

  const handleDeleteRow = async (row) => {
    setDeletingId(row.id);
    setFeedback(null);
    setConfirmClear(false);
    try {
      await deleteHistoryRecord(row.id);
      const nextOffset = rows.length === 1 && offset > 0 ? Math.max(0, offset - PAGE) : offset;
      await load(nextOffset);
      onHistoryChanged?.();
      setFeedback({
        kind: "success",
        text: `Deleted "${row.filename || `${row.doc_type.toUpperCase()} verification`}".`,
      });
    } catch (err) {
      const errorText =
        err?.status === 404
          ? "That record was already deleted or not found."
          : err?.status === 403
          ? "You don't have permission to delete that record."
          : err?.status === 503
          ? "History storage is currently unavailable."
          : "Couldn't delete that verification record.";
      setFeedback({ kind: "error", text: errorText });
    } finally {
      setDeletingId(null);
    }
  };

  const handleClearAll = async () => {
    setClearing(true);
    setFeedback(null);
    try {
      const res = await clearMyHistory();
      setConfirmClear(false);
      await load(0);
      onHistoryChanged?.();
      const count = typeof res?.deleted === "number" ? res.deleted : null;
      setFeedback({
        kind: "success",
        text:
          count !== null
            ? `Cleared ${count} verification ${count === 1 ? "record" : "records"}.`
            : "Verification history cleared.",
      });
    } catch (err) {
      const errorText =
        err?.status === 403
          ? "You don't have permission to clear history."
          : err?.status === 503
          ? "History storage is currently unavailable."
          : "Couldn't clear your history.";
      setFeedback({ kind: "error", text: errorText });
    } finally {
      setClearing(false);
    }
  };

  return (
    <section aria-label="My history" className="bg-white border border-line rounded-lg p-6">
      <div className="flex items-center justify-between gap-3 mb-4 flex-wrap">
        <h2 className="font-display text-lg font-semibold text-ink">My History</h2>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setFeedback(null);
              load(offset);
            }}
            disabled={busy}
            className="cursor-pointer text-xs font-medium px-3 py-1.5 rounded-md border border-line bg-white text-ink hover:bg-surface hover:border-slate-300 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setFeedback(null);
              setConfirmClear((prev) => !prev);
            }}
            disabled={busy || (rows.length === 0 && offset === 0)}
            className="cursor-pointer text-xs font-medium px-3 py-1.5 rounded-md border border-red-200 bg-white text-red-700 hover:bg-red-50 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            Clear History
          </button>
        </div>
      </div>

      {confirmClear && (
        <div
          role="region"
          aria-label="Confirm clear history"
          className="mb-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 flex items-center justify-between gap-3 flex-wrap"
        >
          <p className="text-xs font-medium text-red-800">
            Clear all of your verification history? This cannot be undone.
          </p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={clearing}
              onClick={handleClearAll}
              className="cursor-pointer text-xs font-semibold px-3 py-1.5 rounded-md bg-red-600 text-white hover:bg-red-700 disabled:opacity-60 disabled:cursor-not-allowed transition-colors"
            >
              {clearing ? "Clearing…" : "Confirm Clear"}
            </button>
            <button
              type="button"
              disabled={clearing}
              onClick={() => setConfirmClear(false)}
              className="cursor-pointer text-xs font-medium px-3 py-1.5 rounded-md border border-line bg-white text-ink hover:bg-surface disabled:opacity-60 disabled:cursor-not-allowed transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {feedback && (
        <div
          role={feedback.kind === "error" ? "alert" : "status"}
          className={`mb-4 rounded-md border px-4 py-2.5 flex items-center justify-between gap-3 text-xs font-medium ${
            feedback.kind === "error"
              ? "border-red-200 bg-red-50 text-red-700"
              : "border-emerald-200 bg-emerald-50 text-emerald-800"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="cursor-pointer text-[11px] underline underline-offset-2 opacity-80 hover:opacity-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {state === "error" ? (
        <p role="alert" className="text-sm text-seal">{message}</p>
      ) : state === "loading" && !rows.length ? (
        <p className="text-sm text-ink-soft py-8 text-center">Loading…</p>
      ) : (
        <HistoryTable
          rows={rows}
          onDelete={handleDeleteRow}
          deletingId={deletingId}
          busy={busy}
        />
      )}

      <div className="flex justify-between mt-4">
        <button
          type="button"
          disabled={offset === 0 || busy}
          onClick={() => load(Math.max(0, offset - PAGE))}
          className="text-xs font-semibold text-ink-soft disabled:opacity-40 cursor-pointer"
        >
          ← Newer
        </button>
        <button
          type="button"
          disabled={rows.length < PAGE || busy}
          onClick={() => load(offset + PAGE)}
          className="text-xs font-semibold text-ink-soft disabled:opacity-40 cursor-pointer"
        >
          Older →
        </button>
      </div>
    </section>
  );
}
