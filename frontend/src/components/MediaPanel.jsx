import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Camera, Download, Fingerprint, MapPin, ScanFace, ShieldCheck, Sparkles } from "lucide-react";
import { api, blobUrl, download } from "../lib/api";
import { Badge, ErrorNote, Spinner } from "./ui";

function useBlob(path) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (!path) return undefined;
    let u; let live = true;
    setUrl(null); setError(null);
    blobUrl(path).then((x) => { u = x; if (live) setUrl(x); else URL.revokeObjectURL(x); }).catch((e) => live && setError(e));
    return () => { live = false; if (u) URL.revokeObjectURL(u); };
  }, [path]);
  return [url, error];
}

function Row({ label, children }) {
  return <div className="flex justify-between gap-4 border-b border-white/5 py-2 text-sm last:border-0"><span className="text-slate-500">{label}</span><span className="text-right text-slate-200">{children}</span></div>;
}

function fmtCaptured(v) {
  const m = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2})/.exec(v || "");
  return m ? new Date(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}`).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : v;
}

function ImageInsights({ doc }) {
  const m = doc.media;
  const ghost = m.forensics?.ghost;
  const views = [["original", "Original", `/documents/${doc.id}/file`], ["protected", "Protected copy", `/documents/${doc.id}/protected`]];
  if (ghost?.primary_quality) views.push(["tamper", "Tamper map", `/documents/${doc.id}/tamper-map`]);
  const [view, setView] = useState("protected");
  const current = views.find(([k]) => k === view) || views[0];
  const [url, error] = useBlob(current[2]);

  return (
    <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-1 border-b border-white/10 p-2">
          {views.map(([k, label]) => (
            <button key={k} onClick={() => setView(k)} className={`rounded-md px-2.5 py-1 text-xs ${view === k ? "bg-indigo-500/25 text-white" : "text-slate-400 hover:text-slate-200"}`}>{label}</button>
          ))}
          <button className="btn-ghost ml-auto h-7 text-xs" onClick={() => download(`/documents/${doc.id}/protected`, `${doc.filename.replace(/\.[^.]+$/, "")}_protected.jpg`)}><Download size={12} />Protected copy</button>
        </div>
        <div className="flex min-h-64 items-center justify-center bg-slate-950/60 p-2">
          {error ? <ErrorNote error={error} /> : url ? <img src={url} alt={current[1]} className="max-h-[60vh] w-auto rounded" /> : <Spinner />}
        </div>
        <div className="px-4 py-2 text-xs text-slate-500">
          {view === "protected" && "Personal data blacked out, faces blurred, watermarked with your account and date, all camera and GPS metadata removed. Safe to share."}
          {view === "tamper" && "Double-compression analysis. Bright, boxed areas did not go through the camera's original JPEG compression, which usually means they were pasted in or edited later."}
          {view === "original" && "The file exactly as uploaded (decrypted on the fly; stored encrypted with AES-256-GCM)."}
        </div>
      </div>

      <div className="space-y-4">
        <div className="card p-5">
          <div className="mb-2 flex items-center gap-2 text-sm font-medium text-white"><Sparkles size={15} className="text-indigo-300" />What this image shows</div>
          <p className="text-sm leading-relaxed text-slate-300">{m.explanation}</p>
          {m.objects?.length > 0 && <div className="mt-2 flex flex-wrap gap-1">{m.objects.map((o) => <Badge key={o}>{o}</Badge>)}</div>}
        </div>
        <div className="card p-5">
          <div className="mb-1 flex items-center gap-2 text-sm font-medium text-white"><Fingerprint size={15} className="text-indigo-300" />Forensics</div>
          <Row label="Edit check">{ghost?.suspicious
            ? <Badge tone="red"><AlertTriangle size={12} />{ghost.regions.length} edited area(s)</Badge>
            : ghost?.primary_quality ? <Badge tone="green">No local edits found</Badge> : <span className="text-slate-500">Not a camera JPEG</span>}</Row>
          {ghost?.primary_quality && <Row label="Original JPEG quality">{ghost.primary_quality}</Row>}
          <Row label="Editing software">{m.forensics?.edited_with ? <Badge tone="amber">{m.metadata.software}</Badge> : (m.metadata.software || "None recorded")}</Row>
          <Row label="Camera"><Camera size={12} className="mr-1 inline" />{m.metadata.camera || "Unknown"}</Row>
          <Row label="Captured">{m.metadata.captured_at ? fmtCaptured(m.metadata.captured_at) : "Unknown"}</Row>
          <Row label="Location">{m.metadata.gps
            ? <a className="text-indigo-300 hover:underline" href={m.metadata.gps.map} target="_blank" rel="noreferrer"><MapPin size={12} className="mr-1 inline" />{m.metadata.gps.lat}, {m.metadata.gps.lon}</a> : "Not recorded"}</Row>
        </div>
        <div className="card p-5">
          <div className="mb-1 flex items-center gap-2 text-sm font-medium text-white"><ScanFace size={15} className="text-indigo-300" />Privacy & quality</div>
          <Row label="Personal data in image">{m.pii_regions} region(s) masked</Row>
          <Row label="Faces">{m.faces ? `${m.faces} blurred` : "None detected"}</Row>
          <Row label="Type">{m.image_type} · {m.metadata.width}×{m.metadata.height}</Row>
          <Row label="Sharpness">{m.quality.blurry ? <Badge tone="amber">Blurry ({m.quality.sharpness})</Badge> : <Badge tone="green">Sharp ({m.quality.sharpness})</Badge>}</Row>
        </div>
      </div>
    </div>
  );
}

function AudioInsights({ doc }) {
  const m = doc.media;
  const [which, setWhich] = useState("protected");
  const [url, error] = useBlob(which === "protected" ? `/documents/${doc.id}/protected` : `/documents/${doc.id}/file`);
  const [t, setT] = useState(0);
  const player = useRef(null);
  const pii = (m.pii_spans || []).map((s) => `${s.start}-${s.end}`);
  const words = m.words || [];
  const seek = (s) => { if (player.current) { player.current.currentTime = s; player.current.play(); } };

  return (
    <div className="space-y-4">
      <div className="card p-5">
        <div className="mb-2 flex items-center gap-2 text-sm font-medium text-white"><Sparkles size={15} className="text-indigo-300" />Recording</div>
        <p className="mb-3 text-sm text-slate-300">{m.explanation}</p>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          {[["protected", "Protected (PII bleeped)"], ["original", "Original"]].map(([k, label]) => (
            <button key={k} onClick={() => setWhich(k)} className={`rounded-md px-2.5 py-1 text-xs ${which === k ? "bg-indigo-500/25 text-white" : "text-slate-400 hover:text-slate-200"}`}>{label}</button>
          ))}
          <button className="btn-ghost ml-auto h-7 text-xs" onClick={() => download(`/documents/${doc.id}/protected`, `${doc.filename.replace(/\.[^.]+$/, "")}_protected.wav`)}><Download size={12} />Protected audio</button>
        </div>
        {error ? <ErrorNote error={error} /> : url ? <audio ref={player} src={url} controls className="w-full" onTimeUpdate={(e) => setT(e.target.currentTime)} /> : <Spinner />}
      </div>
      <div className="card p-5">
        <div className="mb-2 text-sm font-medium text-white">Transcript <span className="text-xs font-normal text-slate-500">click any word to jump there · highlighted words are personal data</span></div>
        <p className="leading-8 text-slate-300">
          {words.map((w, i) => {
            const active = t >= w.start && t < w.end;
            const isPii = pii.includes(`${w.start}-${w.end}`);
            return <span key={i} onClick={() => seek(w.start)} title={`${w.start}s`}
              className={`cursor-pointer rounded px-0.5 ${active ? "bg-indigo-500/40 text-white" : ""} ${isPii ? "bg-rose-400/25 text-rose-200" : "hover:bg-white/10"}`}>{w.text} </span>;
          })}
        </p>
      </div>
    </div>
  );
}

export default function MediaPanel({ doc }) {
  if (doc.media?.kind === "image") return <ImageInsights doc={doc} />;
  if (doc.media?.kind === "audio") return <AudioInsights doc={doc} />;
  return null;
}

export function VerifyButton({ id }) {
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try { setRes(await api(`/documents/${id}/verify`)); } finally { setBusy(false); }
  };
  if (res) return (
    <Badge tone={res.intact ? "green" : "red"} className="h-9 px-3" title={`SHA-256 ${res.sha256_now || "unreadable"}`}>
      <ShieldCheck size={13} />{res.intact ? "Intact · encrypted" : "File was modified!"}
    </Badge>);
  return <button className="btn-ghost" onClick={run} disabled={busy} title="Re-hash the stored file and compare with the hash taken at upload"><ShieldCheck size={14} />{busy ? "Checking…" : "Verify"}</button>;
}
