import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, AlertTriangle, CalendarClock, FileText, FolderKanban, Gauge, ShieldAlert, Timer } from "lucide-react";
import { useLive } from "../lib/live";
import { api, fmtDate, pct } from "../lib/api";
import { ComplianceBadge, Empty, PageHeader, RiskBar, Spinner, Stat, TYPE_LABELS } from "../components/ui";

// Validated dark-mode steps from the reference data-viz palette.
const SERIES = "#338ced";
const STATUS = { PASS: "#0aac23", WARN: "#fbb315", FAIL: "#dc3c3d" };
const axis = { stroke: "#64748b", fontSize: 11, tickLine: false, axisLine: false };
const tooltipStyle = { background: "#0f172a", border: "1px solid rgba(255,255,255,0.1)", borderRadius: 12, fontSize: 12, color: "#e2e8f0" };

function ChartCard({ title, children, className = "" }) {
  return <div className={`card p-5 ${className}`}><div className="mb-4 text-sm font-medium text-slate-300">{title}</div>{children}</div>;
}

export default function Dashboard() {
  const [data, setData] = useState(null);
  const [deadlines, setDeadlines] = useState([]);
  const [feed, setFeed] = useState([]);
  const refresh = () => { api("/analytics/overview").then(setData); api("/analytics/deadlines").then(setDeadlines); };
  useEffect(refresh, []);
  useLive((event, d) => {
    if (event === "activity") setFeed((f) => [{ action: d.action, detail: d.detail, at: new Date(d.ts * 1000).toISOString() }, ...f].slice(0, 8));
    if (event === "document.done") refresh();
  });
  if (!data) return <Spinner />;
  const t = data.totals;
  if (!t.documents) return (
    <>
      <PageHeader title="Dashboard" />
      <Empty icon={FileText} title="No documents yet">Create a case and upload documents to see analytics. <Link className="text-indigo-300" to="/cases">Go to cases</Link></Empty>
    </>
  );

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Processing, compliance and privacy across your workspace" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-6">
        <Stat icon={FolderKanban} label="Cases" value={t.cases} />
        <Stat icon={FileText} label="Documents" value={t.documents} hint={`${t.processed} processed`} tone="violet" />
        <Stat icon={AlertTriangle} label="Flagged" value={t.flagged} hint="WARN or FAIL" tone="amber" />
        <Stat icon={ShieldAlert} label="Contain PII" value={t.pii_documents} tone="rose" />
        <Stat icon={Gauge} label="Field confidence" value={pct(t.avg_field_confidence)} hint="avg over extracted fields" tone="emerald" />
        <Stat icon={Timer} label="Avg pipeline" value={t.avg_processing_ms ? `${Math.round(t.avg_processing_ms)} ms` : "-"} hint="per document" />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <ChartCard title="Documents uploaded per day (last 14 days)" className="lg:col-span-2">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={data.timeline} margin={{ left: -20, right: 8 }}>
              <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
              <XAxis dataKey="date" {...axis} tickFormatter={(d) => d.slice(5)} />
              <YAxis {...axis} allowDecimals={false} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
              <Bar dataKey="documents" name="Documents" fill={SERIES} radius={[4, 4, 0, 0]} maxBarSize={28} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
        <ChartCard title="Compliance outcome">
          <div className="space-y-4 pt-2">
            {["PASS", "WARN", "FAIL"].map((s) => {
              const count = data.by_compliance.find((x) => x.status === s)?.count || 0;
              const share = t.processed ? count / t.processed : 0;
              return (
                <div key={s} title={`${s}: ${count} documents`}>
                  <div className="mb-1 flex items-center justify-between text-sm"><ComplianceBadge status={s} /><span className="tabular-nums text-slate-300">{count} <span className="text-slate-500">({pct(share)})</span></span></div>
                  <div className="h-2 overflow-hidden rounded-full bg-white/5"><div className="h-full rounded-full" style={{ width: `${share * 100}%`, background: STATUS[s] }} /></div>
                </div>
              );
            })}
            <div className="pt-2 text-xs text-slate-500">Average risk score: <span className="text-slate-300">{t.avg_risk ?? "-"}</span> / 100</div>
          </div>
        </ChartCard>
      </div>

      {deadlines.length > 0 && (
        <div className="card mt-4 p-5">
          <div className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-300"><CalendarClock size={16} /> Upcoming deadlines</div>
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">{deadlines.map((d, i) => (
            <Link key={i} to={`/documents/${d.document_id}`} className="flex items-center justify-between rounded-xl bg-white/5 p-3 hover:bg-white/10">
              <div className="min-w-0"><div className="truncate text-sm text-slate-200">{d.filename}</div><div className="text-xs text-slate-500">{d.kind}{d.amount ? ` · ${d.amount}` : ""} · {d.date}</div></div>
              <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${d.overdue ? "bg-rose-500/15 text-rose-300" : d.days_left <= 7 ? "bg-amber-500/15 text-amber-300" : "bg-slate-500/15 text-slate-300"}`}>
                {d.overdue ? `${-d.days_left}d overdue` : d.days_left === 0 ? "today" : `in ${d.days_left}d`}</span>
            </Link>))}</div>
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <ChartCard title="Documents by type">
          <ResponsiveContainer width="100%" height={Math.max(160, data.by_type.length * 34)}>
            <BarChart data={data.by_type} layout="vertical" margin={{ left: 10, right: 16 }}>
              <XAxis type="number" hide allowDecimals={false} />
              <YAxis type="category" dataKey="label" {...axis} width={110} stroke="#94a3b8" />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
              <Bar dataKey="count" name="Documents" fill={SERIES} radius={[0, 4, 4, 0]} barSize={14} label={{ position: "right", fill: "#cbd5e1", fontSize: 11 }} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
        <ChartCard title="Highest-risk documents">
          <div className="divide-y divide-white/5">
            {data.high_risk.map((d) => (
              <Link key={d.id} to={`/documents/${d.id}`} className="flex items-center justify-between gap-2 py-2.5 hover:text-white">
                <div className="min-w-0"><div className="truncate text-sm text-slate-200">{d.filename}</div><ComplianceBadge status={d.compliance_status} /></div>
                <RiskBar score={d.risk_score} />
              </Link>
            ))}
          </div>
        </ChartCard>
        <ChartCard title="Personal data detected">
          {data.pii.length ? (
            <div className="flex flex-wrap gap-2">
              {data.pii.map((p) => <span key={p.label} className="rounded-xl bg-white/5 px-3 py-2 text-sm ring-1 ring-white/10"><span className="text-slate-400">{p.label}</span> <span className="ml-1 font-semibold text-white tabular-nums">{p.count}</span></span>)}
            </div>
          ) : <div className="text-sm text-slate-500">No PII found.</div>}
          <div className="mt-5 mb-2 flex items-center gap-1 text-sm font-medium text-slate-300"><Activity size={14} /> Recent activity <span className="ml-1 h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" title="live" /></div>
          <ul className="space-y-1.5 text-xs text-slate-400">
            {[...feed, ...data.recent_activity].slice(0, 6).map((a, i) => <li key={i} className="flex justify-between gap-2"><span className="truncate">{a.action}{a.detail ? ` · ${a.detail}` : ""}</span><span className="shrink-0 text-slate-500">{fmtDate(a.at)}</span></li>)}
          </ul>
        </ChartCard>
      </div>
    </>
  );
}
