import { useEffect, useState } from "react";
import { useLive, useLiveStatus, disconnectLive } from "../lib/live";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { BrainCircuit, CheckCircle2, FlaskConical, FolderKanban, LayoutDashboard, LogOut, MessagesSquare, Plug, Radio, Search, Shield, Sparkles, X, XCircle } from "lucide-react";
import { api, auth } from "../lib/api";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/cases", label: "Cases", icon: FolderKanban },
  { to: "/ask", label: "Ask AI", icon: MessagesSquare },
  { to: "/search", label: "Search", icon: Search },
  { to: "/playground", label: "Playground", icon: FlaskConical },
  { to: "/integrations", label: "Integrations", icon: Plug },
];

export default function Layout() {
  const navigate = useNavigate();
  const user = auth.user;
  const [health, setHealth] = useState(null);
  useEffect(() => { api("/health").then(setHealth).catch(() => {}); }, []);
  const live = useLiveStatus();
  const [toasts, setToasts] = useState([]);
  useLive((event, d) => {
    if (event !== "document.done" && event !== "document.failed") return;
    const id = `${d.document_id}-${d.ts}`;
    setToasts((t) => [...t.slice(-3), { id, event, ...d }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 7000);
  });
  const nav = user?.role === "admin" ? [...NAV, { to: "/admin", label: "Admin", icon: Shield }] : NAV;

  return (
    <div className="grid-bg flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-white/10 bg-slate-950/80 p-4 md:flex">
        <div className="mb-8 flex items-center gap-2 px-2">
          <div className="rounded-xl bg-gradient-to-br from-indigo-500 to-violet-500 p-2"><BrainCircuit size={20} className="text-white" /></div>
          <div>
            <div className="font-semibold text-white">DocuMind AI</div>
            <div className="text-[11px] text-slate-500">Document intelligence</div>
          </div>
        </div>
        <nav className="flex flex-1 flex-col gap-1">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end}
              className={({ isActive }) => `flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition ${isActive ? "bg-indigo-500/15 text-white ring-1 ring-indigo-400/30" : "text-slate-400 hover:bg-white/5 hover:text-slate-200"}`}>
              <Icon size={17} />{label}
            </NavLink>
          ))}
        </nav>
        <div className={`mb-2 flex items-center gap-2 px-3 text-[11px] ${live ? "text-emerald-300" : "text-slate-500"}`} title="Real-time updates via server-sent events">
          <Radio size={12} className={live ? "animate-pulse" : ""} />{live ? "Live updates on" : "Reconnecting…"}
        </div>
        {health && (
          <div className="mb-3 rounded-xl border border-white/10 bg-white/5 p-3 text-[11px] text-slate-400">
            <div className="mb-1 flex items-center gap-1 font-medium text-slate-300"><Sparkles size={12} /> AI engines</div>
            <div>OCR: {health.capabilities.ocr ? "Tesseract 5" : "off"}</div>
            <div>LLM: {health.capabilities.llm || "local models"}</div>
            <div>LayoutLMv3: {health.capabilities.layoutlmv3 ? "on" : "off"} · Whisper: {health.capabilities.whisper ? "on" : "off"}</div>
          </div>
        )}
        <div className="flex items-center justify-between rounded-xl bg-white/5 p-2">
          <div className="flex items-center gap-2 overflow-hidden">
            <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-indigo-500/30 text-sm font-semibold text-indigo-200">{(user?.name || "U")[0]}</div>
            <div className="truncate text-xs"><div className="truncate text-slate-200">{user?.name}</div><div className="truncate text-slate-500">{user?.role}</div></div>
          </div>
          <button title="Sign out" className="rounded-lg p-1.5 text-slate-400 hover:bg-white/10 hover:text-white" onClick={() => { disconnectLive(); auth.clear(); navigate("/login"); }}><LogOut size={16} /></button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-white/10 bg-slate-950/80 px-4 py-3 md:hidden">
          <span className="font-semibold text-white">DocuMind AI</span>
          <div className="flex gap-1">{nav.map(({ to, icon: Icon }) => <NavLink key={to} to={to} className="rounded-lg p-2 text-slate-300"><Icon size={18} /></NavLink>)}</div>
        </header>
        {user?.email === "demo@documind.ai" && (
          <div className="border-b border-indigo-400/20 bg-indigo-500/10 px-6 py-2 text-xs text-indigo-200">
            You're in the shared demo workspace. Upload your own files, try Ask AI, or create an account for a private workspace.
          </div>
        )}
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-8"><Outlet /></main>
        <div className="fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2">
          {toasts.map((t) => (
            <div key={t.id} className="card flex items-start gap-3 p-3 text-sm">
              {t.event === "document.done" ? <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-400" /> : <XCircle size={18} className="mt-0.5 shrink-0 text-rose-400" />}
              <button className="min-w-0 flex-1 text-left" onClick={() => navigate(`/documents/${t.document_id}`)}>
                <div className="truncate font-medium text-white">{t.filename}</div>
                <div className="text-xs text-slate-400">{t.event === "document.done" ? `Processed in ${Math.round(t.total_ms)} ms · ${t.compliance_status} · risk ${t.risk_score}` : `Failed: ${t.error}`}</div>
              </button>
              <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-slate-500"><X size={14} /></button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
