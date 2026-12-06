import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Cpu, Download, Eye, EyeOff, RefreshCw, Save, Trash2 } from "lucide-react";
import { api, download, fmtDate, pct } from "../lib/api";
import { STEP_LABELS, useLive } from "../lib/live";
import { Badge, ComplianceBadge, ErrorNote, RiskBar, Spinner, StatusBadge, TYPE_LABELS } from "../components/ui";
import MediaPanel, { VerifyButton } from "../components/MediaPanel";

const TABS = ["Fields", "Line items", "Compliance", "Entities & PII", "Summary", "Raw text", "Pipeline"];
const SEVERITY = { high: "red", medium: "amber", low: "slate" };

function confTone(c) { return c >= 0.8 ? "green" : c >= 0.5 ? "amber" : "red"; }

function Highlighted({ text, entities, redact }) {
  const parts = [];
  let cursor = 0;
  [...entities].sort((a, b) => a.start - b.start).forEach((e, i) => {
    if (e.start < cursor) return;
    parts.push(text.slice(cursor, e.start));
    const shown = redact && e.pii ? "•".repeat(Math.max(0, e.text.length - 4)) + e.text.slice(-4) : e.text;
    parts.push(
      <mark key={i} title={e.label} className={`ent ${e.pii ? "bg-rose-300" : "bg-sky-300"}`}>
        {shown}<sup className="ml-0.5 text-[9px] font-semibold text-slate-800">{e.label}</sup>
      </mark>);
    cursor = e.end;
  });
  parts.push(text.slice(cursor));
  return <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-xl bg-slate-950/60 p-4 font-mono text-xs leading-6 text-slate-300">{parts}</pre>;
}

export default function DocumentDetail() {
  const { id } = useParams();
  const [doc, setDoc] = useState(null);
  const [tab, setTab] = useState(null);
  const [edits, setEdits] = useState({});
  const [redact, setRedact] = useState(true);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);

  const [step, setStep] = useState(null);
  const load = () => api(`/documents/${id}`).then((d) => { setDoc(d); setEdits({}); }).catch(setError);
  useLive((event, d) => {
    if (String(d.document_id) !== String(id)) return;
    if (event === "document.step") setStep(d);
    if (event === "document.done" || event === "document.failed") { setStep(null); load(); }
  });
  useEffect(() => { load(); }, [id]);
  useEffect(() => {
    if (!doc || !["queued", "processing"].includes(doc.status)) return;
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, [doc?.status]);

  const save = async (reviewed = true) => {
    setSaving(true); setError(null);
    try {
      const fields = Object.entries(edits).map(([key, value]) => ({ key, value }));
      setDoc(await api(`/documents/${id}/review`, { method: "PUT", body: { fields, reviewed } }));
      setEdits({});
    } catch (e) { setError(e); } finally { setSaving(false); }
  };
  const reprocess = async () => { await api(`/documents/${id}/reprocess`, { method: "POST" }); load(); };
  const remove = async () => {
    if (!confirm("Delete this document?")) return;
    try { await api(`/documents/${id}`, { method: "DELETE" }); history.back(); } catch (e) { setError(e); }
  };

  const issues = useMemo(() => (doc?.compliance || []).filter((r) => r.status !== "PASS"), [doc]);
  if (!doc) return error ? <ErrorNote error={error} /> : <Spinner />;
  const mediaTab = doc.media?.kind === "image" ? "Image insights" : doc.media?.kind === "audio" ? "Audio & transcript" : null;
  const tabs = mediaTab ? [mediaTab, ...TABS] : TABS;
  const activeTab = tabs.includes(tab) ? tab : tabs[0];
  const busy = ["queued", "processing"].includes(doc.status);
  const timings = Object.entries(doc.step_timings || {}).filter(([k]) => k !== "total");
  const maxT = Math.max(1, ...timings.map(([, v]) => v));

  return (
    <>
      <Link to={`/cases/${doc.case_id}`} className="mb-3 inline-flex items-center gap-1 text-sm text-slate-400 hover:text-white"><ArrowLeft size={14} /> Back to case</Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-white">{doc.filename}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
            <StatusBadge status={doc.status} />
            {doc.doc_type && <Badge tone="violet">{TYPE_LABELS[doc.doc_type] || doc.doc_type} · {pct(doc.doc_type_confidence)}</Badge>}
            <ComplianceBadge status={doc.compliance_status} />
            {doc.reviewed && <Badge tone="green"><CheckCircle2 size={12} />Human reviewed</Badge>}
            {doc.extraction_method && <Badge>{doc.extraction_method}</Badge>}
            {doc.ocr_confidence != null && <Badge>OCR {pct(doc.ocr_confidence)}</Badge>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="card px-4 py-2 text-center"><div className="text-[11px] uppercase text-slate-500">Risk score</div><RiskBar score={doc.risk_score} /></div>
          <VerifyButton id={id} />
          <button className="btn-ghost" onClick={() => download(`/documents/${id}/file`, doc.filename)}><Download size={14} />Original</button>
          <button className="btn-ghost" onClick={reprocess} disabled={busy}><RefreshCw size={14} className={busy ? "animate-spin" : ""} />Re-run</button>
          <button className="btn-ghost text-rose-300" onClick={remove}><Trash2 size={14} /></button>
        </div>
      </div>
      <ErrorNote error={error} />
      {doc.status === "failed" && <ErrorNote error={`Processing failed: ${doc.error}`} />}
      {busy ? (
        <div className="card p-6">
          <div className="mb-3 text-sm text-slate-300">Live pipeline: <span className="text-indigo-300">{step ? STEP_LABELS[step.step] || step.step : "Queued"}</span></div>
          <div className="h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-indigo-400 transition-all duration-300" style={{ width: `${Math.max(5, (step?.progress || 0) * 100)}%` }} /></div>
        </div>
      ) : (
        <>
          <div className="mb-4 flex gap-1 overflow-x-auto rounded-xl bg-white/5 p-1">
            {tabs.map((t) => (
              <button key={t} onClick={() => setTab(t)} className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${activeTab === t ? "bg-indigo-500/20 text-white" : "text-slate-400 hover:text-slate-200"}`}>
                {t}{t === "Compliance" && issues.length > 0 && <span className="ml-1 rounded-full bg-amber-400/20 px-1.5 text-xs text-amber-300">{issues.length}</span>}
                {t === "Entities & PII" && doc.pii.length > 0 && <span className="ml-1 rounded-full bg-rose-400/20 px-1.5 text-xs text-rose-300">{doc.pii.length}</span>}
              </button>
            ))}
          </div>

          {activeTab === mediaTab && <MediaPanel doc={doc} />}

          {activeTab === "Fields" && (
            <div className="card overflow-hidden">
              <div className="flex items-center justify-between border-b border-white/10 p-4">
                <div className="text-sm text-slate-400">Edit any value to correct the AI. Corrections are audited and compliance is re-checked.</div>
                <button className="btn-primary" onClick={() => save(true)} disabled={saving}><Save size={14} />{Object.keys(edits).length ? `Save ${Object.keys(edits).length} change(s)` : "Mark reviewed"}</button>
              </div>
              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase tracking-wide text-slate-500"><tr><th className="p-3">Field</th><th>Value</th><th>Confidence</th><th className="pr-3">Source</th></tr></thead>
                <tbody className="divide-y divide-white/5">
                  {doc.fields.map((f) => (
                    <tr key={f.key}>
                      <td className="p-3 text-slate-300">{f.label}{f.required && <span className="ml-1 text-rose-300">*</span>}</td>
                      <td className="py-2 pr-3"><input className="input" value={edits[f.key] ?? f.value} placeholder="Not found" onChange={(e) => setEdits({ ...edits, [f.key]: e.target.value })} />
                        {f.normalized != null && f.normalized !== "" && <div className="mt-0.5 text-[11px] text-slate-500">normalized: {String(f.normalized)}</div>}</td>
                      <td>{f.value ? <Badge tone={confTone(f.confidence)}>{pct(f.confidence)}</Badge> : <Badge tone="red">missing</Badge>}</td>
                      <td className="pr-3 text-xs text-slate-500">{f.source}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === "Line items" && (
            doc.line_items?.length ? (
              <div className="card overflow-hidden">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase tracking-wide text-slate-500"><tr><th className="p-3">Description</th><th className="text-right">Qty</th><th className="text-right">Unit price</th><th className="text-right">Amount</th><th className="pr-3 text-right">Check</th></tr></thead>
                  <tbody className="divide-y divide-white/5">{doc.line_items.map((r, i) => (
                    <tr key={i}><td className="p-3 text-slate-200">{r.description}</td><td className="text-right tabular-nums">{r.quantity ?? "-"}</td>
                      <td className="text-right tabular-nums">{r.unit_price?.toLocaleString(undefined, { minimumFractionDigits: 2 }) ?? "-"}</td>
                      <td className="text-right tabular-nums text-white">{r.amount.toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                      <td className="pr-3 text-right">{r.row_valid === true ? <Badge tone="green">ok</Badge> : r.row_valid === false ? <Badge tone="red">mismatch</Badge> : <Badge>-</Badge>}</td></tr>))}
                    <tr className="bg-white/5"><td className="p-3 font-medium text-slate-300" colSpan={3}>Sum of line items</td><td className="text-right font-semibold tabular-nums text-white">{doc.line_items.reduce((a, r) => a + r.amount, 0).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td><td /></tr>
                  </tbody>
                </table>
              </div>
            ) : <div className="card p-6 text-sm text-slate-400">No line-item table detected. Tables are extracted from invoices and receipts.</div>
          )}

          {activeTab === "Compliance" && (
            <div className="card divide-y divide-white/5">
              {doc.compliance.map((r) => (
                <div key={r.id + r.message} className="flex items-center justify-between gap-3 p-4">
                  <div className="flex items-center gap-3"><ComplianceBadge status={r.status === "WARN" ? "WARN" : r.status} /><span className="text-sm text-slate-200">{r.message}</span></div>
                  <div className="flex items-center gap-2"><Badge tone={SEVERITY[r.severity]}>{r.severity}</Badge><code className="text-[11px] text-slate-500">{r.id}</code></div>
                </div>
              ))}
            </div>
          )}

          {activeTab === "Entities & PII" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <button className="btn-ghost" onClick={() => setRedact(!redact)}>{redact ? <EyeOff size={14} /> : <Eye size={14} />}{redact ? "PII masked" : "PII visible"}</button>
                <span className="flex items-center gap-1 text-xs text-slate-400"><span className="h-3 w-3 rounded bg-rose-300" /> personal data</span>
                <span className="flex items-center gap-1 text-xs text-slate-400"><span className="h-3 w-3 rounded bg-sky-300" /> other entity</span>
                <button className="btn-ghost ml-auto" onClick={() => download(`/documents/${id}/redacted`, `${doc.filename}.redacted.txt`)}><Download size={14} />Redacted copy</button>
              </div>
              <Highlighted text={doc.text} entities={doc.entities} redact={redact} />
            </div>
          )}

          {activeTab === "Summary" && (
            <div className="card space-y-4 p-6">
              <p className="leading-relaxed text-slate-200">{doc.summary || "No summary"}</p>
              {doc.key_points?.length > 0 && <ul className="list-disc space-y-1 pl-5 text-sm text-slate-400">{doc.key_points.map((k, i) => <li key={i}>{k}</li>)}</ul>}
            </div>
          )}

          {activeTab === "Raw text" && <pre className="card max-h-[65vh] overflow-auto whitespace-pre-wrap p-5 font-mono text-xs leading-6 text-slate-300">{doc.text || "(empty)"}</pre>}

          {activeTab === "Pipeline" && (
            <div className="card space-y-3 p-6">
              <div className="flex items-center gap-2 text-sm text-slate-300"><Cpu size={15} /> Engine: <span className="text-white">{doc.ai_engine}</span></div>
              <div className="text-xs text-slate-500">Processed {doc.processed_at ? fmtDate(doc.processed_at) : "-"} · {doc.page_count} page(s) · total {doc.step_timings?.total} ms · SHA-256 {doc.sha256.slice(0, 16)}…</div>
              {timings.map(([k, v]) => (
                <div key={k} className="grid grid-cols-[120px_1fr_70px] items-center gap-3 text-sm" title={`${k}: ${v} ms`}>
                  <span className="text-slate-400">{k}</span>
                  <div className="h-2 rounded-full bg-white/5"><div className="h-full rounded-full bg-[#338ced]" style={{ width: `${Math.max(2, (v / maxT) * 100)}%` }} /></div>
                  <span className="text-right tabular-nums text-slate-300">{v} ms</span>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}
