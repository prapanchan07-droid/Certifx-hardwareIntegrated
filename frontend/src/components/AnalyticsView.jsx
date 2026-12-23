import { useEffect, useState } from "react";
import { fetchMyHistory, fetchMySummary } from "../lib/api";
import HistoryTable from "./HistoryTable";
import StatsPanel from "./StatsPanel";

export default function AnalyticsView({ active }) {
  const [summary, setSummary] = useState(null);
  const [recent, setRecent] = useState([]);
  const [state, setState] = useState("loading");

  useEffect(() => {
    if (!active) return undefined;
    const controller = new AbortController();
    const options = { signal: controller.signal };
    setState("loading");
    Promise.all([fetchMySummary(options), fetchMyHistory({ limit: 8 }, options)])
      .then(([s, r]) => {
        setSummary(s);
        setRecent(r);
        setState("ready");
      })
      .catch((err) => {
        if (err?.name !== "AbortError") setState(err?.status === 503 ? "unconfigured" : "error");
      });
    return () => controller.abort();
  }, [active]);

  return (
    <section aria-label="Dashboard" className="space-y-5">
      <h2 className="font-display text-lg font-semibold text-ink">Dashboard</h2>
      {state === "loading" && <p className="text-sm text-ink-soft py-8 text-center">Loading…</p>}
      {state === "unconfigured" && (
        <p role="alert" className="text-sm text-seal">History isn't set up on the server yet.</p>
      )}
      {state === "error" && <p role="alert" className="text-sm text-seal">Couldn't load your dashboard.</p>}
      {state === "ready" && (
        <>
          <StatsPanel summary={summary} scope="your" />
          <div className="bg-white border border-line rounded-lg p-5">
            <h3 className="text-sm font-semibold text-ink mb-3">Recent activity</h3>
            <HistoryTable rows={recent} />
          </div>
        </>
      )}
    </section>
  );
}
