import { useState } from "react";
import { FlaskConical } from "lucide-react";
import { api, pct } from "../lib/api";
import { Badge, ComplianceBadge, ErrorNote, PageHeader, RiskBar } from "../components/ui";

const SAMPLE = `TAX INVOICE
Invoice No: INV-7781
Invoice Date: 03/12/2026
Vendor: Zenith Cloud Services
Bill To: Northwind Logistics LLP
GSTIN: 27AAPFU0939F1ZV
Subtotal: 10,000.00
GST (18%): 1,800.00
Total Amount: 11,900.00
Contact: finance@zenith.example, +91 98111 22334`;

export default function Playground() {
  const [text, setText] = useState(SAMPLE);
  const [r, setR] = useState(null);
  const [error, setError] = useState(null);
  const run = async () => { setError(null); try { setR(await api("/documents/analyze-text", { method: "POST", body: { text } })); } catch (e) { setError(e); } };
  return (
    <>
      <PageHeader title="AI Playground" subtitle="Paste any text and run the full pipeline without saving anything" />
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card p-4">
          <textarea className="input h-96 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="mt-3 flex justify-end"><button className="btn-primary" onClick={run}><FlaskConical size={15} />Analyze</button></div>
          <ErrorNote error={error} />
        </div>
        <div className="card space-y-4 p-5">
          {!r ? <div className="text-sm text-slate-500">Results appear here. Tip: the sample has a deliberate arithmetic error.</div> : (
            <>
              <div className="flex flex-wrap items-center gap-2"><Badge tone="violet">{r.classification.label} · {pct(r.classification.confidence)}</Badge><ComplianceBadge status={r.compliance_status} /><RiskBar score={r.risk_score} /></div>
              <div className="text-xs text-slate-500">Top candidates: {r.classification.candidates.map((c) => `${c.label} ${pct(c.confidence)}`).join(" · ")}</div>
              <div>
                <div className="label">Fields</div>
                <div className="grid grid-cols-2 gap-2 text-sm">{r.fields.filter((f) => f.value).map((f) => <div key={f.key} className="rounded-lg bg-white/5 p-2"><div className="text-[11px] text-slate-500">{f.label} · {pct(f.confidence)}</div><div className="truncate text-slate-200">{f.value}</div></div>)}</div>
              </div>
              <div><div className="label">Compliance</div>{r.compliance.filter((c) => c.status !== "PASS").map((c) => <div key={c.id} className="flex items-center gap-2 py-1 text-sm"><ComplianceBadge status={c.status} />{c.message}</div>)}</div>
              <div><div className="label">Redacted</div><pre className="whitespace-pre-wrap rounded-lg bg-slate-950/60 p-3 text-xs text-slate-300">{r.redacted_text}</pre></div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
