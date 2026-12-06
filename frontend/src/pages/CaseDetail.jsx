import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useDropzone } from "react-dropzone";
import { ArrowLeft, Camera, Download, FileText, Trash2, UploadCloud } from "lucide-react";
import { STEP_LABELS, useLive } from "../lib/live";
import CaseIntelligence from "../components/CaseIntelligence";
import VoiceCapture from "../components/VoiceCapture";
import { api, download, fmtBytes, fmtDate, pct } from "../lib/api";
import { Badge, ComplianceBadge, Empty, ErrorNote, PageHeader, RiskBar, Spinner, StatusBadge, TYPE_LABELS } from "../components/ui";

const ACCEPT = { "application/pdf": [".pdf"], "image/*": [".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"],
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [".docx"], "text/plain": [".txt", ".md"],
  "audio/*": [".mp3", ".wav", ".m4a", ".ogg", ".webm", ".flac"] };

export default function CaseDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [c, setCase] = useState(null);
  const [docs, setDocs] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState(null);
  const [progress, setProgress] = useState({});
  const [tab, setTab] = useState("documents");
  const [intelKey, setIntelKey] = useState(0);

  const load = useCallback(() => Promise.all([api(`/cases/${id}`).then(setCase), api(`/cases/${id}/documents`).then(setDocs)]).catch(setError), [id]);
  useEffect(() => { load(); }, [load]);
  // Real-time pipeline progress over server-sent events.
  useLive((event, d) => {
    if (String(d.case_id) !== String(id)) return;
    if (event === "document.step") setProgress((p) => ({ ...p, [d.document_id]: d }));
    if (event === "document.queued" || event === "document.done" || event === "document.failed") {
      api(`/cases/${id}/documents`).then(setDocs);
      if (event !== "document.queued") { setIntelKey((k) => k + 1); api(`/cases/${id}`).then(setCase); }
    }
  });
  // Slow fallback poll in case the live stream is blocked by a proxy.
  useEffect(() => {
    if (!docs?.some((d) => d.status === "queued" || d.status === "processing")) return;
    const t = setInterval(() => api(`/cases/${id}/documents`).then(setDocs), 6000);
    return () => clearInterval(t);
  }, [docs, id]);

  const onDrop = useCallback(async (files) => {
    if (!files.length) return;
    setUploading(true); setError(null);
    const form = new FormData();
    form.append("case_id", id);
    files.slice(0, 10).forEach((f) => form.append("files", f));
    try { await api("/documents", { method: "POST", form }); await load(); } catch (e) { setError(e); } finally { setUploading(false); }
  }, [id, load]);
  const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop, accept: ACCEPT, maxSize: 15 * 1024 * 1024 });
  const onCamera = (e) => { onDrop([...e.target.files]); e.target.value = ""; };

  const setStatus = async (status) => { setCase(await api(`/cases/${id}`, { method: "PATCH", body: { status } })); };
  const remove = async () => {
    if (!confirm("Delete this case and all of its documents?")) return;
    try { await api(`/cases/${id}`, { method: "DELETE" }); navigate("/cases"); } catch (e) { setError(e); }
  };

  if (!c) return error ? <ErrorNote error={error} /> : <Spinner />;
  return (
    <>
      <Link to="/cases" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-400 hover:text-white"><ArrowLeft size={14} /> Cases</Link>
      <PageHeader title={c.title} subtitle={c.description}>
        <select className="input w-36" value={c.status} onChange={(e) => setStatus(e.target.value)}>
          <option value="open">Open</option><option value="in_review">In review</option><option value="closed">Closed</option>
        </select>
        {["pdf", "csv", "json"].map((f) => <button key={f} className="btn-ghost" onClick={() => download(`/cases/${id}/export?fmt=${f}`, `case-${id}.${f}`)}><Download size={14} />{f.toUpperCase()}</button>)}
        <button className="btn-ghost text-rose-300" onClick={remove} title="Delete case"><Trash2 size={14} /></button>
      </PageHeader>

      <div {...getRootProps()} className={`card mb-6 flex cursor-pointer flex-col items-center justify-center gap-2 border-dashed p-8 text-center transition ${isDragActive ? "border-indigo-400 bg-indigo-500/10" : "hover:border-indigo-400/40"}`}>
        <input {...getInputProps()} />
        <UploadCloud className={uploading ? "animate-bounce text-indigo-300" : "text-indigo-300"} size={32} />
        <div className="font-medium text-white">{uploading ? "Uploading…" : "Drop documents here or click to browse"}</div>
        <div className="text-xs text-slate-400">PDF, scanned images (English, Hindi, Gujarati), DOCX, TXT, audio (MP3, WAV, M4A, OGG) · up to 10 files · 15 MB each · live progress</div>
        <label onClick={(e) => e.stopPropagation()} className="btn-ghost mt-2 cursor-pointer text-xs md:hidden">
          <Camera size={14} /> Scan with camera
          <input type="file" accept="image/*" capture="environment" className="hidden" onChange={onCamera} />
        </label>
      </div>
      <VoiceCapture caseId={id} onSaved={load} />
      <div className="mb-4 flex gap-1 rounded-xl bg-white/5 p-1">
        {[["documents", `Documents (${docs?.length ?? 0})`], ["intel", "Case intelligence"]].map(([k, label]) => (
          <button key={k} onClick={() => setTab(k)} className={`rounded-lg px-3 py-1.5 text-sm ${tab === k ? "bg-indigo-500/20 text-white" : "text-slate-400 hover:text-slate-200"}`}>{label}</button>
        ))}
      </div>
      <ErrorNote error={error} />

      {tab === "intel" ? <CaseIntelligence caseId={id} refreshKey={intelKey} /> : !docs ? <Spinner /> : docs.length === 0 ? <Empty icon={FileText} title="No documents in this case">Upload files above to start the AI pipeline.</Empty> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-slate-500">
              <tr className="border-b border-white/10"><th className="p-4">Document</th><th>Status</th><th>Type</th><th>Compliance</th><th>Risk</th><th className="pr-4">Uploaded</th></tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {docs.map((d) => (
                <tr key={d.id} className="cursor-pointer hover:bg-white/5" onClick={() => navigate(`/documents/${d.id}`)}>
                  <td className="p-4"><div className="font-medium text-slate-100">{d.filename}</div><div className="text-xs text-slate-500">{fmtBytes(d.size_bytes)}{d.reviewed && " · reviewed"}</div></td>
                  <td>
                    <StatusBadge status={d.status} />
                    {(d.status === "processing" || d.status === "queued") && progress[d.id] && (
                      <div className="mt-1 w-36">
                        <div className="text-[11px] text-indigo-300">{STEP_LABELS[progress[d.id].step] || progress[d.id].step}…</div>
                        <div className="mt-0.5 h-1 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-indigo-400 transition-all duration-300" style={{ width: `${Math.max(8, progress[d.id].progress * 100)}%` }} /></div>
                      </div>
                    )}
                  </td>
                  <td>{d.doc_type ? <span>{TYPE_LABELS[d.doc_type] || d.doc_type} <span className="text-xs text-slate-500">{pct(d.doc_type_confidence)}</span></span> : "-"}</td>
                  <td><ComplianceBadge status={d.compliance_status} /></td>
                  <td><RiskBar score={d.risk_score} /></td>
                  <td className="pr-4 text-xs text-slate-400">{fmtDate(d.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
