import { useState } from "react";
import { Link } from "react-router-dom";
import { FileText, Search as SearchIcon } from "lucide-react";
import { api } from "../lib/api";
import { Badge, Empty, PageHeader, TYPE_LABELS } from "../components/ui";

export default function Search() {
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const run = async (e) => { e.preventDefault(); if (q.trim().length >= 2) setRes(await api(`/search?q=${encodeURIComponent(q)}`)); };
  return (
    <>
      <PageHeader title="Search" subtitle="Hybrid BM25 + character n-gram vector search, fused with reciprocal rank fusion" />
      <form onSubmit={run} className="mb-6 flex gap-2">
        <input className="input py-3" placeholder="Search across every document… (typos are fine)" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn-primary px-6"><SearchIcon size={16} />Search</button>
      </form>
      {res && (res.results.length === 0 ? <Empty icon={SearchIcon} title="No matches">Try different words.</Empty> : (
        <div className="space-y-3">
          {res.results.map((r) => (
            <Link key={r.id} to={`/documents/${r.document_id}`} className="card block p-4 hover:border-indigo-400/40">
              <div className="flex flex-wrap items-center gap-2">
                <FileText size={15} className="text-indigo-300" /><span className="font-medium text-white">{r.filename}</span>
                {r.doc_type && <Badge tone="violet">{TYPE_LABELS[r.doc_type] || r.doc_type}</Badge>}
                <span className="ml-auto text-xs text-slate-500">score {r.score} · bm25 {r.bm25} · cosine {r.cosine}</span>
              </div>
              <p className="mt-2 text-sm text-slate-300">{r.snippet}</p>
            </Link>
          ))}
        </div>
      ))}
    </>
  );
}
