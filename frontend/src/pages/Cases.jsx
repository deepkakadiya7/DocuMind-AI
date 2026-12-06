import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, FileText, FolderKanban, Plus, X } from "lucide-react";
import { api, fmtDate } from "../lib/api";
import { Badge, Empty, ErrorNote, PageHeader, Spinner } from "../components/ui";

const PRIORITY = { high: "red", medium: "amber", low: "slate" };
const STATUS = { open: "indigo", in_review: "violet", closed: "slate" };

export default function Cases() {
  const [cases, setCases] = useState(null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ title: "", description: "", priority: "medium" });
  const [error, setError] = useState(null);

  const load = () => api(`/cases${q ? `?q=${encodeURIComponent(q)}` : ""}`).then(setCases);
  useEffect(() => { load(); }, [q]);

  const create = async (e) => {
    e.preventDefault();
    try { await api("/cases", { method: "POST", body: form }); setOpen(false); setForm({ title: "", description: "", priority: "medium" }); load(); }
    catch (err) { setError(err); }
  };

  return (
    <>
      <PageHeader title="Cases" subtitle="Group related evidence and documents into cases">
        <input className="input w-56" placeholder="Search cases…" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn-primary" onClick={() => setOpen(true)}><Plus size={16} /> New case</button>
      </PageHeader>
      {!cases ? <Spinner /> : cases.length === 0 ? (
        <Empty icon={FolderKanban} title="No cases yet">Create your first case, then upload PDFs, scans, DOCX or audio to it.</Empty>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {cases.map((c) => (
            <Link key={c.id} to={`/cases/${c.id}`} className="card group p-5 transition hover:border-indigo-400/40 hover:bg-slate-900">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-medium text-white group-hover:text-indigo-200">{c.title}</h3>
                <Badge tone={PRIORITY[c.priority]}>{c.priority}</Badge>
              </div>
              <p className="mt-2 line-clamp-2 min-h-10 text-sm text-slate-400">{c.description || "No description"}</p>
              <div className="mt-4 flex items-center gap-3 text-xs text-slate-400">
                <Badge tone={STATUS[c.status]}>{c.status.replace("_", " ")}</Badge>
                <span className="flex items-center gap-1"><FileText size={13} />{c.document_count}</span>
                {c.flagged_count > 0 && <span className="flex items-center gap-1 text-amber-300"><AlertTriangle size={13} />{c.flagged_count} flagged</span>}
                <span className="ml-auto">{fmtDate(c.created_at)}</span>
              </div>
            </Link>
          ))}
        </div>
      )}
      {open && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4 backdrop-blur-sm" onClick={() => setOpen(false)}>
          <form onSubmit={create} onClick={(e) => e.stopPropagation()} className="card w-full max-w-lg space-y-4 p-6">
            <div className="flex items-center justify-between"><h2 className="text-lg font-semibold text-white">New case</h2><button type="button" onClick={() => setOpen(false)} className="text-slate-400"><X size={18} /></button></div>
            <div><label className="label">Title</label><input className="input" required minLength={3} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
            <div><label className="label">Description</label><textarea className="input min-h-24" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <div><label className="label">Priority</label>
              <select className="input" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })}>
                <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
              </select></div>
            <ErrorNote error={error} />
            <div className="flex justify-end gap-2"><button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary">Create case</button></div>
          </form>
        </div>
      )}
    </>
  );
}
