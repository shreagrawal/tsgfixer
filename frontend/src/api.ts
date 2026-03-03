import axios from "axios";
import type { Config, Guidelines, RunResult, ProgressEvent } from "./types";

const BASE = "http://localhost:8001";
const api = axios.create({ baseURL: BASE });

// ─── Config ───────────────────────────────────────────────────────────────────

export const getConfig = () =>
  api.get<Config>("/api/config").then(r => r.data);

export const saveConfig = (config: Config) =>
  api.post("/api/config", config).then(r => r.data);

// ─── Fetch docs ───────────────────────────────────────────────────────────────

export const fetchDocs = (urls: string[]) =>
  api.post<{ doc_texts: Record<string, string> }>("/api/fetch-docs", { urls })
     .then(r => r.data.doc_texts);

// ─── Extract guidelines ───────────────────────────────────────────────────────

export const extractGuidelines = (docTexts: Record<string, string>) =>
  api.post<Guidelines>("/api/extract-guidelines", { doc_texts: docTexts })
     .then(r => r.data);

// ─── SSE streaming run ────────────────────────────────────────────────────────

export interface StreamCallbacks {
  onEvent: (event: ProgressEvent) => void;
  onResult: (result: RunResult) => void;
  onError: (message: string) => void;
  onDone: () => void;
}

/**
 * Opens an SSE stream for the all-in-one TSGFixer pipeline.
 * Uses POST /api/run/start → job_id → GET /api/run/stream/{job_id}
 * Returns a close() function to cancel the stream.
 */
export function openRunStream(
  repoUrl: string,
  docUrls: string[],
  callbacks: StreamCallbacks,
): () => void {
  let es: EventSource | null = null;
  let cancelled = false;

  (async () => {
    try {
      // Start job to get job_id
      const { data } = await api.post<{ job_id: string }>("/api/run/start", {
        repo_url: repoUrl,
        doc_urls: docUrls,
      });

      if (cancelled) return;

      es = new EventSource(`${BASE}/api/run/stream/${data.job_id}`);

      es.onmessage = (evt) => {
        try {
          const event: ProgressEvent = JSON.parse(evt.data as string);
          callbacks.onEvent(event);

          if (event.type === "result") {
            callbacks.onResult(event.data as RunResult);
            es?.close();
            callbacks.onDone();
          } else if (event.type === "error") {
            callbacks.onError(event.message);
            es?.close();
            callbacks.onDone();
          }
        } catch {
          // ignore parse errors
        }
      };

      es.onerror = () => {
        if (!cancelled) {
          callbacks.onError("Connection to server lost");
        }
        es?.close();
        callbacks.onDone();
      };
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "Failed to start run";
      callbacks.onError(msg);
      callbacks.onDone();
    }
  })();

  return () => {
    cancelled = true;
    es?.close();
  };
}
