import { useEffect, useState } from "react";
import { api, fmtDate } from "../lib/api";
import { Badge, PageHeader, Spinner } from "../components/ui";

export default function Admin() {
  const [users, setUsers] = useState(null);
  const [logs, setLogs] = useState([]);
  const [filter, setFilter] = useState("");
  useEffect(() => { api("/admin/users").then(setUsers); }, []);
  useEffect(() => { api(`/admin/audit${filter ? `?action=${filter}` : ""}`).then(setLogs); }, [filter]);
  const toggle = async (u) => { await api(`/admin/users/${u.id}?active=${!(u.is_active ?? true)}`, { method: "PATCH" }); api("/admin/users").then(setUsers); };
  if (!users) return <Spinner />;
  return (
    <>
      <PageHeader title="Admin" subtitle="Users and the tamper-evident audit trail" />
      <div className="grid gap-4 lg:grid-cols-5">
        <div className="card p-4 lg:col-span-2">
          <div className="mb-3 text-sm font-medium text-slate-300">Users ({users.length})</div>
          <div className="divide-y divide-white/5">{users.map((u) => (
            <div key={u.id} className="flex items-center justify-between py-2 text-sm">
              <div><div className="text-slate-200">{u.name}</div><div className="text-xs text-slate-500">{u.email}</div></div>
              <Badge tone={u.role === "admin" ? "violet" : "slate"}>{u.role}</Badge>
            </div>))}</div>
        </div>
        <div className="card p-4 lg:col-span-3">
          <div className="mb-3 flex items-center justify-between"><span className="text-sm font-medium text-slate-300">Audit log</span>
            <select className="input w-48" value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="">All actions</option><option value="auth">Auth</option><option value="document">Documents</option><option value="case">Cases</option><option value="ai">AI</option>
            </select></div>
          <div className="max-h-[60vh] divide-y divide-white/5 overflow-y-auto text-xs">{logs.map((l) => (
            <div key={l.id} className="grid grid-cols-[150px_140px_1fr] gap-2 py-2"><span className="text-slate-500">{fmtDate(l.at)}</span><code className="text-indigo-300">{l.action}</code><span className="truncate text-slate-400">user {l.user_id ?? "-"} · {l.detail} · {l.ip}</span></div>))}</div>
        </div>
      </div>
    </>
  );
}
