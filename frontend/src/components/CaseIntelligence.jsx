import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarDays, Fingerprint, GitCompareArrows, Network } from "lucide-react";
import { api } from "../lib/api";
import { Badge, ComplianceBadge, Empty, RiskBar, Spinner, TYPE_LABELS } from "./ui";

const KIND = { person: ["Person", "violet"], organisation: ["Organisation", "indigo"], id: ["Identifier", "amber"] };

export default function CaseIntelligence({ caseId, refreshKey }) {
  const [data, setData] = useState(null);
  useEffect(() => { api(`/cases/${caseId}/intelligence`).then(setData); }, [caseId, refreshKey]);
  if (!data) return <Spinner label="Linking facts across documents" />;
  if (data.documents < 2) return <Empty icon={Network} title="Add at least two processed documents">Case intelligence cross-checks names, dates, amounts and identifiers between documents.</Empty>;

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="card p-5 lg:col-span-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><div className="text-sm font-medium text-white">Case risk</div><div className="text-xs text-slate-500">Highest document risk plus cross-document inconsistencies</div></div>
          <RiskBar score={data.case_risk} />
        </div>
      </div>

      <div className="card p-5">
        <div className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-200"><GitCompareArrows size={16} /> Consistency checks</div>
        {data.consistency.length === 0 ? <div className="text-sm text-slate-500">No comparable fields between these document types yet.</div> : (
          <div className="space-y-3">{data.consistency.map((c, i) => (
            <div key={i} className="rounded-xl bg-white/5 p-3">
              <div className="mb-1 flex items-center gap-2"><ComplianceBadge status={c.status} /><span className="text-sm font-medium text-slate-200">{c.check}</span></div>
              <div className="text-xs text-slate-400">{c.message}</div>
            </div>))}</div>
        )}
      </div>

      <div className="card p-5">
        <div className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-200"><Fingerprint size={16} /> Linked entities <span className="text-xs text-slate-500">(appear in 2+ documents)</span></div>
        {data.linked_entities.length === 0 ? <div className="text-sm text-slate-500">No shared people, organisations or identifiers found.</div> : (
          <div className="space-y-2">{data.linked_entities.map((e, i) => (
            <div key={i} className="rounded-xl bg-white/5 p-3">
              <div className="flex items-center gap-2"><Badge tone={KIND[e.kind][1]}>{KIND[e.kind][0]}</Badge><span className="text-sm text-white">{e.value}</span></div>
              <div className="mt-1 flex flex-wrap gap-1">{e.mentions.map((m, j) => (
                <Link key={j} to={`/documents/${m.document_id}`} className="rounded-md bg-slate-950/60 px-2 py-0.5 text-[11px] text-slate-400 hover:text-indigo-300">{m.role} · {m.filename}</Link>))}</div>
            </div>))}</div>
        )}
      </div>

      <div className="card p-5 lg:col-span-2">
        <div className="mb-4 flex items-center gap-2 text-sm font-medium text-slate-200"><CalendarDays size={16} /> Case timeline</div>
        <ol className="relative ml-2 border-l border-white/10">
          {data.timeline.map((t, i) => (
            <li key={i} className="mb-4 ml-5">
              <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-indigo-400 ring-4 ring-slate-950" />
              <div className="text-xs tabular-nums text-slate-500">{new Date(t.date).toLocaleDateString(undefined, { dateStyle: "medium" })}</div>
              <div className="text-sm text-slate-200">{t.event}</div>
              <Link to={`/documents/${t.document_id}`} className="text-xs text-indigo-300 hover:underline">{TYPE_LABELS[t.doc_type] || t.doc_type} · {t.filename}</Link>
            </li>))}
        </ol>
      </div>
    </div>
  );
}
