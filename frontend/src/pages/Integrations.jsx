import { useEffect, useState } from "react";
import { Copy, KeyRound, Send, Trash2, Webhook } from "lucide-react";
import { api, fmtDate } from "../lib/api";
import { Badge, ErrorNote, PageHeader } from "../components/ui";

export default function Integrations() {
  const [keys, setKeys] = useState([]);
  const [hooks, setHooks] = useState([]);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [secret, setSecret] = useState(null);
  const [error, setError] = useState(null);
  const load = () => { api("/integrations/keys").then(setKeys); api("/integrations/webhooks").then(setHooks); };
  useEffect(load, []);
  const run = async (fn) => { setError(null); try { await fn(); load(); } catch (e) { setError(e); } };
  const origin = window.location.origin;

  return (
    <>
      <PageHeader title="Integrations" subtitle="Connect DocuMind to your own systems with API keys and signed webhooks" />
      <ErrorNote error={error} />
      {secret && (
        <div className="card mb-4 border-emerald-400/30 p-4">
          <div className="text-sm text-emerald-300">{secret.label} - copy it now, it won't be shown again:</div>
          <div className="mt-2 flex items-center gap-2"><code className="flex-1 overflow-x-auto rounded-lg bg-slate-950 p-2 text-xs text-white">{secret.value}</code>
            <button className="btn-ghost" onClick={() => navigator.clipboard.writeText(secret.value)}><Copy size={14} /></button></div>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card p-5">
          <div className="mb-1 flex items-center gap-2 font-medium text-white"><KeyRound size={16} /> API keys</div>
          <p className="mb-4 text-sm text-slate-400">Use the REST API from scripts, n8n, Zapier or your ERP. Send <code className="text-indigo-300">X-API-Key: dm_…</code>. Keys are stored hashed.</p>
          <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("/integrations/keys", { method: "POST", body: { name } }); setSecret({ label: "New API key", value: r.key }); setName(""); }); }}>
            <input className="input" placeholder="Key name, e.g. accounting-sync" value={name} onChange={(e) => setName(e.target.value)} minLength={2} required />
            <button className="btn-primary">Create</button>
          </form>
          <div className="divide-y divide-white/5">{keys.map((k) => (
            <div key={k.id} className="flex items-center justify-between py-2 text-sm">
              <div><div className="text-slate-200">{k.name} <code className="text-xs text-slate-500">{k.prefix}…</code></div><div className="text-xs text-slate-500">created {fmtDate(k.created_at)} · {k.last_used_at ? `last used ${fmtDate(k.last_used_at)}` : "never used"}</div></div>
              <button className="btn-ghost text-rose-300" onClick={() => run(() => api(`/integrations/keys/${k.id}`, { method: "DELETE" }))}><Trash2 size={14} /></button>
            </div>))}</div>
          <pre className="mt-4 overflow-x-auto rounded-xl bg-slate-950/70 p-3 text-[11px] text-slate-400">{`curl -H "X-API-Key: $DOCUMIND_KEY" \\
  -F case_id=1 -F files=@invoice.pdf \\
  ${origin}/api/documents`}</pre>
        </div>
        <div className="card p-5">
          <div className="mb-1 flex items-center gap-2 font-medium text-white"><Webhook size={16} /> Webhooks</div>
          <p className="mb-4 text-sm text-slate-400">Get an HTTPS POST when a document is processed or fails. Verify <code className="text-indigo-300">X-DocuMind-Signature</code> (HMAC-SHA256 of the body).</p>
          <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api("/integrations/webhooks", { method: "POST", body: { url } }); setSecret({ label: "Webhook signing secret", value: r.secret }); setUrl(""); }); }}>
            <input className="input" type="url" placeholder="https://your-app.com/hooks/documind" value={url} onChange={(e) => setUrl(e.target.value)} required />
            <button className="btn-primary">Add</button>
          </form>
          <div className="divide-y divide-white/5">{hooks.map((h) => (
            <div key={h.id} className="flex items-center justify-between gap-2 py-2 text-sm">
              <div className="min-w-0"><div className="truncate text-slate-200">{h.url}</div>
                <div className="text-xs text-slate-500">{h.last_status ? <>last delivery: <Badge tone={h.last_status.startsWith("HTTP 2") ? "green" : "red"}>{h.last_status}</Badge></> : "no deliveries yet"}</div></div>
              <div className="flex gap-1">
                <button className="btn-ghost" title="Send test ping" onClick={() => run(() => api(`/integrations/webhooks/${h.id}/test`, { method: "POST" }))}><Send size={14} /></button>
                <button className="btn-ghost text-rose-300" onClick={() => run(() => api(`/integrations/webhooks/${h.id}`, { method: "DELETE" }))}><Trash2 size={14} /></button>
              </div>
            </div>))}</div>
          <pre className="mt-4 overflow-x-auto rounded-xl bg-slate-950/70 p-3 text-[11px] text-slate-400">{`{ "event": "document.processed",
  "data": { "document_id": 42, "doc_type": "invoice",
            "compliance_status": "FAIL", "risk_score": 66 } }`}</pre>
        </div>
      </div>
    </>
  );
}
