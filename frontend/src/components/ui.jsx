import { AlertTriangle, CheckCircle2, Loader2, XCircle } from "lucide-react";

export function Badge({ children, tone = "slate", className = "" }) {
  const tones = {
    slate: "bg-slate-500/15 text-slate-300 ring-slate-400/20",
    green: "bg-emerald-500/15 text-emerald-300 ring-emerald-400/20",
    amber: "bg-amber-500/15 text-amber-300 ring-amber-400/20",
    red: "bg-rose-500/15 text-rose-300 ring-rose-400/20",
    indigo: "bg-indigo-500/15 text-indigo-300 ring-indigo-400/20",
    violet: "bg-violet-500/15 text-violet-300 ring-violet-400/20",
  };
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${tones[tone]} ${className}`}>{children}</span>;
}

export function ComplianceBadge({ status }) {
  if (!status) return <Badge>-</Badge>;
  const map = { PASS: ["green", CheckCircle2], WARN: ["amber", AlertTriangle], FAIL: ["red", XCircle] };
  const [tone, Icon] = map[status] || ["slate", null];
  return <Badge tone={tone}>{Icon && <Icon size={12} />}{status}</Badge>;
}

export function StatusBadge({ status }) {
  if (status === "done") return <Badge tone="green">Processed</Badge>;
  if (status === "failed") return <Badge tone="red">Failed</Badge>;
  return <Badge tone="indigo"><Loader2 size={12} className="animate-spin" />{status === "queued" ? "Queued" : "Processing"}</Badge>;
}

export function RiskBar({ score }) {
  if (score == null) return <span className="text-slate-500">-</span>;
  const color = score >= 50 ? "bg-rose-500" : score >= 20 ? "bg-amber-400" : "bg-emerald-400";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-white/10"><div className={`h-full ${color}`} style={{ width: `${Math.max(4, score)}%` }} /></div>
      <span className="tabular-nums text-xs text-slate-400">{score}</span>
    </div>
  );
}

export function Stat({ icon: Icon, label, value, hint, tone = "indigo" }) {
  const tones = { indigo: "from-indigo-500/20 text-indigo-300", rose: "from-rose-500/20 text-rose-300", emerald: "from-emerald-500/20 text-emerald-300", amber: "from-amber-500/20 text-amber-300", violet: "from-violet-500/20 text-violet-300" };
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</span>
        <span className={`rounded-lg bg-gradient-to-br to-transparent p-1.5 ${tones[tone]}`}><Icon size={16} /></span>
      </div>
      <div className="mt-2 text-2xl font-semibold text-white tabular-nums">{value ?? "-"}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="card flex flex-col items-center gap-2 p-10 text-center">
      {Icon && <Icon className="text-slate-500" size={32} />}
      <div className="font-medium text-slate-200">{title}</div>
      <div className="max-w-md text-sm text-slate-400">{children}</div>
    </div>
  );
}

export function Spinner({ label = "Loading" }) {
  return <div className="flex items-center gap-2 p-8 text-sm text-slate-400"><Loader2 className="animate-spin" size={16} />{label}…</div>;
}

export function ErrorNote({ error }) {
  if (!error) return null;
  return <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">{String(error.message || error)}</div>;
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold text-white">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-400">{subtitle}</p>}
      </div>
      <div className="flex gap-2">{children}</div>
    </div>
  );
}

export const TYPE_LABELS = {
  invoice: "Invoice", receipt: "Receipt", contract: "Contract", bank_statement: "Bank Statement",
  medical_report: "Medical Report", identity_document: "ID Document", legal_notice: "Legal / Police",
  resume: "Resume", insurance_claim: "Insurance Claim", statement: "Statement / Note", other: "Other",
};
