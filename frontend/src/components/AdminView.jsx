import { useCallback, useEffect, useState } from "react";
import { changeUserRole, fetchAdminHistory, fetchAdminSummary, fetchAdminUsers } from "../lib/api";
import { useAuth } from "../auth/AuthContext";
import HistoryTable, { formatWhen } from "./HistoryTable";
import StatsPanel from "./StatsPanel";

const PAGE = 25;
const EMPTY_FILTERS = { verdict: "", doc_type: "", user_id: "", since: "", until: "" };
const selectClass =
  "rounded-md border border-line bg-white px-2.5 py-1.5 text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent/30";

function AuditLog({ users }) {
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [applied, setApplied] = useState(EMPTY_FILTERS);
  const [offset, setOffset] = useState(0);
  const [rows, setRows] = useState([]);
  const [state, setState] = useState("loading");
  const [search, setSearch] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setState("loading");
    fetchAdminHistory({ ...applied, limit: PAGE, offset }, { signal: controller.signal })
      .then((data) => {
        setRows(data);
        setState("ready");
      })
      .catch((err) => {
        if (err?.name !== "AbortError") setState("error");
      });
    return () => controller.abort();
  }, [applied, offset]);

  const set = (key) => (event) => setFilters((prev) => ({ ...prev, [key]: event.target.value }));
  const apply = (event) => {
    event.preventDefault();
    setOffset(0);
    setApplied(filters);
  };
  const clear = () => {
    setFilters(EMPTY_FILTERS);
    setOffset(0);
    setApplied(EMPTY_FILTERS);
  };

  return (
    <>
      <form onSubmit={apply} className="flex items-end gap-3 flex-wrap mb-5">
        <label className="text-xs text-ink-soft">
          <span className="block mb-1">Verdict</span>
          <select value={filters.verdict} onChange={set("verdict")} className={selectClass}>
            <option value="">Any</option>
            {["GENUINE", "SUSPICIOUS", "FAKE", "UNVERIFIED"].map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label className="text-xs text-ink-soft">
          <span className="block mb-1">Type</span>
          <select value={filters.doc_type} onChange={set("doc_type")} className={selectClass}>
            <option value="">Any</option>
            <option value="sslc">SSLC</option>
            <option value="hsc">HSC</option>
            <option value="nptel">NPTEL</option>
          </select>
        </label>
        <label className="text-xs text-ink-soft">
          <span className="block mb-1">User</span>
          <select value={filters.user_id} onChange={set("user_id")} className={selectClass}>
            <option value="">Everyone</option>
            {users.map((u) => (
              <option key={u.id} value={u.id}>{u.email}</option>
            ))}
          </select>
        </label>
        <label className="text-xs text-ink-soft">
          <span className="block mb-1">Search email (this page)</span>
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder="name@example.com" className={selectClass} />
        </label>
        <label className="text-xs text-ink-soft">
          <span className="block mb-1">From</span>
          <input type="date" value={filters.since} onChange={set("since")} className={selectClass} />
        </label>
        <label className="text-xs text-ink-soft">
          <span className="block mb-1">Until (excl.)</span>
          <input type="date" value={filters.until} onChange={set("until")} className={selectClass} />
        </label>
        <button type="submit" className="rounded-md bg-ink px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 cursor-pointer">
          Apply
        </button>
        <button type="button" onClick={clear} className="text-xs font-semibold text-ink-soft cursor-pointer">
          Clear
        </button>
      </form>

      {state === "error" ? (
        <p role="alert" className="text-sm text-seal">Couldn't load the audit log.</p>
      ) : state === "loading" && !rows.length ? (
        <p className="text-sm text-ink-soft py-8 text-center">Loading…</p>
      ) : (
        <HistoryTable
          rows={search.trim()
            ? rows.filter((r) => (r.profiles?.email || "").toLowerCase().includes(search.trim().toLowerCase()))
            : rows}
          showUser
        />
      )}

      <div className="flex justify-between mt-4">
        <button type="button" disabled={offset === 0 || state === "loading"}
          onClick={() => setOffset(Math.max(0, offset - PAGE))}
          className="text-xs font-semibold text-ink-soft disabled:opacity-40 cursor-pointer">
          ← Newer
        </button>
        <button type="button" disabled={rows.length < PAGE || state === "loading"}
          onClick={() => setOffset(offset + PAGE)}
          className="text-xs font-semibold text-ink-soft disabled:opacity-40 cursor-pointer">
          Older →
        </button>
      </div>
    </>
  );
}

function UserRoles({ users, perUser, onChanged }) {
  const { user: me } = useAuth();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(null);

  const change = async (target, role) => {
    if (role === target.role) return;
    if (!window.confirm(`Make ${target.email} ${role === "admin" ? "an admin" : "a regular user"}?`)) return;
    setPending(target.id);
    setError("");
    try {
      await changeUserRole(target.id, role);
      await onChanged();
    } catch (err) {
      setError(err?.status === 400 ? "You can't change your own role." : "Couldn't change that role.");
    } finally {
      setPending(null);
    }
  };

  return (
    <>
      {error && <p role="alert" className="text-sm text-seal mb-3">{error}</p>}
      <table className="w-full text-sm text-left">
        <thead>
          <tr className="text-xs uppercase tracking-wide text-ink-muted border-b border-line">
            <th className="py-2 pr-4 font-semibold">Email</th>
            <th className="py-2 pr-4 font-semibold">Joined</th>
            <th className="py-2 pr-4 font-semibold">Verifications</th>
            <th className="py-2 pr-4 font-semibold">Last active</th>
            <th className="py-2 font-semibold">Role</th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id} className="border-b border-line/70 last:border-0">
              <td className="py-2.5 pr-4 text-ink">{u.email}{u.id === me?.id && <span className="ml-2 text-xs text-ink-muted">(you)</span>}</td>
              <td className="py-2.5 pr-4 text-ink-soft whitespace-nowrap">{formatWhen(u.created_at)}</td>
              <td className="py-2.5 pr-4 font-mono text-xs">{perUser?.[u.id]?.count ?? 0}</td>
              <td className="py-2.5 pr-4 text-ink-soft whitespace-nowrap">
                {perUser?.[u.id] ? formatWhen(perUser[u.id].last_active) : "—"}
              </td>
              <td className="py-2.5">
                <select
                  value={u.role}
                  disabled={u.id === me?.id || pending === u.id}
                  onChange={(e) => change(u, e.target.value)}
                  aria-label={`Role for ${u.email}`}
                  className={`${selectClass} disabled:opacity-60`}
                >
                  <option value="user">user</option>
                  <option value="admin">admin</option>
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

export default function AdminView({ active }) {
  const { isAdmin } = useAuth();
  const [users, setUsers] = useState([]);
  const [summary, setSummary] = useState(null);
  const [state, setState] = useState("loading");

  const load = useCallback(async (signal) => {
    try {
      const [u, s] = await Promise.all([fetchAdminUsers({ signal }), fetchAdminSummary({ signal })]);
      setUsers(u);
      setSummary(s);
      setState("ready");
    } catch (err) {
      if (err?.name !== "AbortError") setState("error");
    }
  }, []);

  useEffect(() => {
    if (!active || !isAdmin) return undefined;
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [active, isAdmin, load]);

  // The server enforces this too; this only keeps the screen empty for non-admins.
  if (!isAdmin) return null;

  return (
    <section aria-label="Admin overview" className="space-y-5">
      <h2 className="font-display text-lg font-semibold text-ink">Admin Overview</h2>
      {state === "error" ? (
        <p role="alert" className="text-sm text-seal">Couldn't load admin data. History may not be set up on the server.</p>
      ) : state === "loading" ? (
        <p className="text-sm text-ink-soft py-8 text-center">Loading…</p>
      ) : (
        <>
          <StatsPanel summary={summary} scope="the system" />
          <div className="bg-white border border-line rounded-lg p-5 overflow-x-auto">
            <h3 className="text-sm font-semibold text-ink mb-3">Users</h3>
            <UserRoles users={users} perUser={summary?.per_user} onChanged={() => load()} />
          </div>
          <div className="bg-white border border-line rounded-lg p-5">
            <h3 className="text-sm font-semibold text-ink mb-3">All verifications</h3>
            <AuditLog users={users} />
          </div>
        </>
      )}
    </section>
  );
}
