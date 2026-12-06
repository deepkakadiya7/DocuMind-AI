// One shared Server-Sent Events connection (fetch-based so the JWT goes in a header,
// not the URL). Components subscribe with useLive(handler).
import { useEffect, useRef, useState } from "react";
import { auth } from "./api";

const listeners = new Set();
const statusListeners = new Set();
let controller = null;
let connected = false;
let retry = 1000;

function setConnected(v) { connected = v; statusListeners.forEach((fn) => fn(v)); }

async function connect() {
  if (controller || !auth.token) return;
  controller = new AbortController();
  try {
    const res = await fetch("/api/events", { headers: { Authorization: `Bearer ${auth.token}` }, signal: controller.signal });
    if (!res.ok || !res.body) throw new Error(`SSE ${res.status}`);
    setConnected(true);
    retry = 1000;
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        let event = "message", data = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event: ")) event = line.slice(7);
          else if (line.startsWith("data: ")) data += line.slice(6);
        }
        if (data) { try { const payload = JSON.parse(data); listeners.forEach((fn) => fn(event, payload)); } catch {} }
      }
    }
  } catch (e) {
    if (e.name === "AbortError") return;
  } finally {
    controller = null;
    setConnected(false);
  }
  if (auth.token) { setTimeout(connect, retry); retry = Math.min(retry * 2, 15000); }
}

export function disconnectLive() { controller?.abort(); controller = null; setConnected(false); }

export function useLive(handler) {
  const ref = useRef(handler);
  ref.current = handler;
  useEffect(() => {
    const fn = (e, d) => ref.current(e, d);
    listeners.add(fn);
    connect();
    return () => listeners.delete(fn);
  }, []);
}

export function useLiveStatus() {
  const [on, setOn] = useState(connected);
  useEffect(() => { statusListeners.add(setOn); connect(); return () => statusListeners.delete(setOn); }, []);
  return on;
}

export const STEP_LABELS = {
  extract_text: "Reading / OCR", classify: "Classifying", entities: "Finding entities & PII", fields: "Extracting fields",
  layoutlmv3: "LayoutLMv3", summarize: "Summarising", claude: "Claude refinement", line_items: "Line items",
  compliance: "Compliance rules", media: "Image / audio analysis", fraud: "Fraud & duplicate check", index: "Indexing for search",
};
