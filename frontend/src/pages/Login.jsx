import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { BrainCircuit, FileSearch, Lock, MessagesSquare, ScanText, ShieldCheck, Sparkles } from "lucide-react";
import { api, auth } from "../lib/api";
import { ErrorNote } from "../components/ui";

const FEATURES = [
  [ScanText, "OCR + layout-aware extraction", "PDF, scans, DOCX and audio. Deskew + denoise before Tesseract, optional LayoutLMv3."],
  [Sparkles, "Classification & key fields", "ML classifier for 9 document types, schema-based field extraction with confidence scores."],
  [ShieldCheck, "Compliance & PII", "GSTIN checksum, invoice arithmetic, expiry rules, Aadhaar/PAN/card detection and redaction."],
  [MessagesSquare, "Ask your documents", "Hybrid BM25 + vector retrieval with cited answers (Claude when configured)."],
];

export default function Login() {
  const navigate = useNavigate();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e?.preventDefault();
    setBusy(true); setError(null);
    try {
      const body = mode === "login" ? { email: form.email, password: form.password } : form;
      auth.save(await api(`/auth/${mode}`, { method: "POST", body }));
      navigate("/");
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  const demo = async () => {
    setBusy(true); setError(null);
    try { auth.save(await api("/auth/demo", { method: "POST" })); navigate("/"); }
    catch (err) { setError(err); } finally { setBusy(false); }
  };

  return (
    <div className="grid-bg relative grid min-h-screen lg:grid-cols-2">
      <div className="pointer-events-none absolute -left-40 top-20 h-96 w-96 rounded-full bg-indigo-600/20 blur-3xl" />
      <div className="pointer-events-none absolute bottom-0 right-0 h-96 w-96 rounded-full bg-violet-600/20 blur-3xl" />
      <section className="relative hidden flex-col justify-center p-12 lg:flex">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-2xl bg-gradient-to-br from-indigo-500 to-violet-500 p-3"><BrainCircuit className="text-white" /></div>
          <span className="text-xl font-semibold text-white">DocuMind AI</span>
        </div>
        <h1 className="max-w-xl text-4xl font-bold leading-tight text-white">
          Turn unstructured case documents into <span className="bg-gradient-to-r from-indigo-300 to-violet-300 bg-clip-text text-transparent">structured, audit-ready data</span>.
        </h1>
        <p className="mt-4 max-w-lg text-slate-400">Upload invoices, contracts, medical reports, police records or scans. DocuMind reads, classifies, extracts, checks compliance and answers questions about them.</p>
        <div className="mt-10 grid max-w-xl gap-4">
          {FEATURES.map(([Icon, title, text]) => (
            <div key={title} className="flex gap-3">
              <div className="mt-0.5 rounded-lg bg-white/5 p-2 text-indigo-300 ring-1 ring-white/10"><Icon size={18} /></div>
              <div><div className="font-medium text-slate-100">{title}</div><div className="text-sm text-slate-400">{text}</div></div>
            </div>
          ))}
        </div>
      </section>
      <section className="relative flex items-center justify-center p-6">
        <div className="card w-full max-w-md p-8">
          <h2 className="text-xl font-semibold text-white">{mode === "login" ? "Welcome back" : "Create your workspace"}</h2>
          <p className="mb-6 mt-1 text-sm text-slate-400">{mode === "login" ? "Sign in to your private workspace." : "Your documents are private to your account."}</p>
          <button onClick={demo} disabled={busy} className="btn-primary mb-5 w-full py-3"><FileSearch size={18} /> Try the live demo - no signup</button>
          <div className="mb-5 flex items-center gap-3 text-xs text-slate-500"><div className="h-px flex-1 bg-white/10" />or<div className="h-px flex-1 bg-white/10" /></div>
          <form onSubmit={submit} className="space-y-4">
            {mode === "register" && (
              <div><label className="label">Name</label><input className="input" required minLength={2} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
            )}
            <div><label className="label">Email</label><input className="input" type="email" required autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div><label className="label">Password</label><input className="input" type="password" required minLength={mode === "register" ? 8 : 1} autoComplete={mode === "login" ? "current-password" : "new-password"} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
              {mode === "register" && <p className="mt-1 text-xs text-slate-500">At least 8 characters with letters and numbers.</p>}</div>
            <ErrorNote error={error} />
            <button className="btn-ghost w-full py-2.5" disabled={busy}><Lock size={15} />{mode === "login" ? "Sign in" : "Create account"}</button>
          </form>
          <p className="mt-6 text-center text-sm text-slate-400">
            {mode === "login" ? "New here?" : "Already have an account?"}{" "}
            <button className="text-indigo-300 hover:underline" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(null); }}>{mode === "login" ? "Create an account" : "Sign in"}</button>
          </p>
        </div>
      </section>
    </div>
  );
}
