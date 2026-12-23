import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

const COLORS = { genuine: "#0F766E", review: "#B45309", fake: "#DC2626", accent: "#1A5CFF" };

/** SUSPICIOUS and UNVERIFIED both need a human look, so they share one bucket. */
export function bucketVerdicts(byVerdict = {}) {
  return {
    genuine: byVerdict.GENUINE || 0,
    review: (byVerdict.SUSPICIOUS || 0) + (byVerdict.UNVERIFIED || 0),
    fake: byVerdict.FAKE || 0,
  };
}

function Kpi({ label, value, tone }) {
  return (
    <div className="bg-white border border-line rounded-lg px-4 py-3">
      <p className="text-xs text-ink-muted">{label}</p>
      <p className="font-display text-2xl font-bold mt-1" style={{ color: tone || "#0C0F14" }}>
        {value}
      </p>
    </div>
  );
}

function Card({ title, children }) {
  return (
    <div className="bg-white border border-line rounded-lg p-4">
      <h3 className="text-sm font-semibold text-ink mb-3">{title}</h3>
      {children}
    </div>
  );
}

const tooltipStyle = { fontSize: 12, borderRadius: 6, border: "1px solid #E2E8F0" };

/** KPI cards and charts for a /summary response. */
export default function StatsPanel({ summary, scope = "your" }) {
  if (!summary) return null;
  const { genuine, review, fake } = bucketVerdicts(summary.by_verdict);
  const donut = [
    { name: "Genuine", value: genuine, color: COLORS.genuine },
    { name: "Suspicious / review", value: review, color: COLORS.review },
    { name: "Fake / tampered", value: fake, color: COLORS.fake },
  ].filter((d) => d.value > 0);
  const byDay = (summary.by_day || []).slice(-30).map((d) => ({
    ...d, label: d.date.slice(5),
  }));
  const byType = [
    { name: "SSLC", count: summary.by_doc_type?.sslc || 0 },
    { name: "HSC", count: summary.by_doc_type?.hsc || 0 },
    { name: "NPTEL", count: summary.by_doc_type?.nptel || 0 },
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <Kpi label="Total verifications" value={summary.total} />
        <Kpi label="Genuine" value={genuine} tone={COLORS.genuine} />
        <Kpi label="Suspicious / needs review" value={review} tone={COLORS.review} />
        <Kpi label="Fake / tampered" value={fake} tone={COLORS.fake} />
        <Kpi label="Average confidence" value={`${summary.average_confidence}%`} />
      </div>
      {summary.truncated && (
        <p className="text-xs text-ink-muted">Totals cover the most recent 5,000 verifications.</p>
      )}

      {summary.total === 0 ? (
        <p className="text-sm text-ink-soft py-6 text-center bg-white border border-line rounded-lg">
          No verifications yet, so there is nothing to chart for {scope} account.
        </p>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <Card title="Verdict breakdown">
            <div className="h-52" role="img"
              aria-label={`Verdicts: ${genuine} genuine, ${review} suspicious or needing review, ${fake} fake`}>
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={donut} dataKey="value" nameKey="name" innerRadius={48}
                    outerRadius={76} paddingAngle={2} stroke="none">
                    {donut.map((d) => <Cell key={d.name} fill={d.color} />)}
                  </Pie>
                  <Tooltip contentStyle={tooltipStyle} />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <ul className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-xs text-ink-soft">
              {donut.map((d) => (
                <li key={d.name} className="flex items-center gap-1.5">
                  <span className="inline-block w-2.5 h-2.5 rounded-sm" style={{ background: d.color }} />
                  {d.name} · {d.value}
                </li>
              ))}
            </ul>
          </Card>

          <Card title="Verifications over time (last 30 days with activity)">
            <div className="h-52" role="img" aria-label="Verifications per day">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={byDay} margin={{ left: -20, right: 8, top: 4 }}>
                  <CartesianGrid stroke="#E2E8F0" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={tooltipStyle} labelFormatter={(l) => `Day ${l}`} />
                  <Area type="monotone" dataKey="count" name="Verifications"
                    stroke={COLORS.accent} fill={COLORS.accent} fillOpacity={0.12} strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card title="By certificate type">
            <div className="h-52" role="img"
              aria-label={byType.map((t) => `${t.name} ${t.count}`).join(", ")}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byType} margin={{ left: -20, right: 8, top: 4 }}>
                  <CartesianGrid stroke="#E2E8F0" vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748B" }} tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "#F1F5F9" }} />
                  <Bar dataKey="count" name="Verifications" fill={COLORS.accent} radius={[4, 4, 0, 0]} maxBarSize={56} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
