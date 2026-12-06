import { useEffect, useRef, useState } from "react";
import { Mic, Radio, Save, Square, Upload } from "lucide-react";
import { api } from "../lib/api";
import { ErrorNote } from "./ui";

const Recognition = typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition);
const LANGS = [["en-IN", "English (India)"], ["hi-IN", "Hindi"], ["gu-IN", "Gujarati"], ["en-US", "English (US)"]];

function fmtTime(s) { return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`; }

/** Two ways to capture voice for a case:
 *  1. Live dictation: speech-to-text in the browser, words appear as you speak, saved as a case note.
 *  2. Record a statement: audio is uploaded, transcribed on the server with Whisper, and a
 *     protected copy with spoken personal data bleeped out is produced. */
export default function VoiceCapture({ caseId, onSaved }) {
  const [mode, setMode] = useState(Recognition ? "dictate" : "record");
  const [lang, setLang] = useState("en-IN");
  const [listening, setListening] = useState(false);
  const [finalText, setFinalText] = useState("");
  const [interim, setInterim] = useState("");
  const [title, setTitle] = useState("");
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [level, setLevel] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(null);
  const rec = useRef(null);
  const media = useRef(null);
  const timer = useRef(null);

  useEffect(() => () => { rec.current?.abort?.(); stopTracks(); }, []);

  const stopTracks = () => {
    clearInterval(timer.current);
    media.current?.stream?.getTracks().forEach((t) => t.stop());
    media.current?.ctx?.close?.();
  };

  const startDictation = () => {
    setError(null); setSaved(null);
    const r = new Recognition();
    r.lang = lang; r.continuous = true; r.interimResults = true;
    r.onresult = (e) => {
      let live = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) setFinalText((prev) => (prev ? prev.trimEnd() + " " : "") + t.trim());
        else live += t;
      }
      setInterim(live);
    };
    r.onerror = (e) => { if (e.error !== "no-speech" && e.error !== "aborted") setError(`Microphone: ${e.error}`); };
    r.onend = () => { setListening(false); setInterim(""); };
    rec.current = r;
    r.start();
    setListening(true);
  };
  const stopDictation = () => rec.current?.stop();

  const saveNote = async () => {
    setBusy(true); setError(null);
    try {
      const doc = await api("/documents/note", { method: "POST", body: { case_id: Number(caseId), title, text: finalText } });
      setSaved(doc.filename); setFinalText(""); setTitle(""); onSaved?.();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };

  const startRecording = async () => {
    setError(null); setSaved(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const type = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : MediaRecorder.isTypeSupported("audio/ogg;codecs=opus") ? "audio/ogg;codecs=opus" : "";
      const mr = new MediaRecorder(stream, type ? { mimeType: type, audioBitsPerSecond: 32000 } : undefined);
      const chunks = [];
      mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      mr.onstop = () => upload(new Blob(chunks, { type: mr.mimeType }));
      // Input level meter so the user can see the mic is picking them up.
      const ctx = new AudioContext();
      const analyser = ctx.createAnalyser();
      ctx.createMediaStreamSource(stream).connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      const started = Date.now();
      timer.current = setInterval(() => {
        analyser.getByteTimeDomainData(buf);
        let peak = 0; for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        setLevel(peak / 128); setElapsed((Date.now() - started) / 1000);
        if (Date.now() - started > 5 * 60 * 1000) mr.stop(); // 5 minute cap
      }, 100);
      media.current = { mr, stream, ctx };
      mr.start(1000);
      setRecording(true); setElapsed(0);
    } catch (e) { setError(e.name === "NotAllowedError" ? "Microphone permission was denied" : e); }
  };
  const stopRecording = () => { media.current?.mr?.state === "recording" && media.current.mr.stop(); stopTracks(); setRecording(false); setLevel(0); };

  const upload = async (blob) => {
    setBusy(true);
    try {
      const ext = blob.type.includes("ogg") ? "ogg" : "webm";
      const name = `${(title || "Recorded statement").replace(/[^\w\- ]/g, "_")} ${new Date().toISOString().slice(0, 16).replace("T", " ").replace(":", "-")}.${ext}`;
      const form = new FormData();
      form.append("case_id", caseId);
      form.append("files", new File([blob], name, { type: blob.type }));
      await api("/documents", { method: "POST", form });
      setSaved(name); setTitle(""); onSaved?.();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };

  return (
    <div className="card mb-6 p-5">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Mic size={16} className="text-indigo-300" />
        <span className="font-medium text-white">Voice</span>
        <div className="ml-2 flex gap-1 rounded-lg bg-white/5 p-0.5">
          {[["dictate", "Live dictation"], ["record", "Record a statement"]].map(([k, label]) => (
            <button key={k} onClick={() => setMode(k)} disabled={listening || recording}
              className={`rounded-md px-2.5 py-1 text-xs ${mode === k ? "bg-indigo-500/25 text-white" : "text-slate-400 hover:text-slate-200"}`}>{label}</button>
          ))}
        </div>
        <input className="input ml-auto h-8 w-56 text-xs" placeholder="Title (optional)" value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>

      {mode === "dictate" ? (
        !Recognition ? <div className="text-sm text-slate-400">Live dictation needs Chrome, Edge or Safari. Use "Record a statement" instead: it works in every browser and is transcribed on the server.</div> : (
          <>
            <div className="mb-2 flex items-center gap-2">
              <select className="input h-8 w-44 text-xs" value={lang} onChange={(e) => setLang(e.target.value)} disabled={listening}>
                {LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              {listening
                ? <button className="btn-primary h-8 bg-rose-500 text-xs hover:bg-rose-400" onClick={stopDictation}><Square size={12} />Stop</button>
                : <button className="btn-primary h-8 text-xs" onClick={startDictation}><Mic size={13} />Start dictating</button>}
              {listening && <span className="flex items-center gap-1.5 text-xs text-rose-300"><span className="h-2 w-2 animate-pulse rounded-full bg-rose-400" />Listening, words appear as you speak</span>}
            </div>
            <div className="relative">
              <textarea className="input min-h-24 text-sm" placeholder="Speak, or type here. Example: Complainant Rahul Mehta called at 4 pm, phone stolen on 28/11/2026 near the bus stand…"
                value={finalText} onChange={(e) => setFinalText(e.target.value)} />
              {interim && <div className="pointer-events-none mt-1 text-sm italic text-indigo-300/80">{interim}</div>}
            </div>
            <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
              <span>Saved notes run through the full pipeline: entities, PII masking, timeline and search.</span>
              <button className="btn-ghost h-8 text-xs" disabled={busy || finalText.trim().length < 3 || listening} onClick={saveNote}><Save size={13} />Save as case note</button>
            </div>
          </>
        )
      ) : (
        <div className="flex flex-wrap items-center gap-4">
          {recording
            ? <button className="btn-primary h-9 bg-rose-500 text-sm hover:bg-rose-400" onClick={stopRecording}><Square size={13} />Stop and upload</button>
            : <button className="btn-primary h-9 text-sm" onClick={startRecording} disabled={busy}><Radio size={14} />{busy ? "Uploading…" : "Start recording"}</button>}
          {recording && (
            <div className="flex items-center gap-3">
              <span className="tabular-nums text-sm text-rose-300">{fmtTime(elapsed)}</span>
              <div className="h-2 w-40 overflow-hidden rounded-full bg-white/10"><div className="h-full bg-rose-400 transition-all duration-100" style={{ width: `${Math.min(100, level * 180)}%` }} /></div>
            </div>
          )}
          <span className="text-xs text-slate-500"><Upload size={12} className="mr-1 inline" />Transcribed on the server with Whisper. Spoken phone, Aadhaar and account numbers are bleeped in the protected copy.</span>
        </div>
      )}
      {saved && <div className="mt-3 text-xs text-emerald-300">Saved "{saved}". Processing live below.</div>}
      <ErrorNote error={error} />
    </div>
  );
}
