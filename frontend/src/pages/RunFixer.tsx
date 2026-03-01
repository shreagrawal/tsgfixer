import { useState, useRef, useEffect } from "react";
import { openRunStream } from "../api";
import type { ProgressEvent, RunResult } from "../types";

interface Props {
  onToast: (msg: string, type: "success" | "error" | "info") => void;
  onResult: (result: RunResult) => void;
}

const PHASES = [
  "Fetch docs",
  "Extract guidelines",
  "Scan files",
  "Apply fixes",
  "Commit",
];

export default function RunFixer({ onToast, onResult }: Props) {
  const [repoUrl, setRepoUrl]       = useState("");
  const [docUrls, setDocUrls]       = useState<string[]>(["", ""]);
  const [running, setRunning]       = useState(false);
  const [logs, setLogs]             = useState<ProgressEvent[]>([]);
  const [currentPhase, setPhase]    = useState(0);
  const logRef                      = useRef<HTMLDivElement>(null);
  const cancelRef                   = useRef<(() => void) | null>(null);

  // Auto-scroll log to bottom
  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [logs]);

  const addDocUrl = () => setDocUrls(u => [...u, ""]);
  const removeDocUrl = (i: number) =>
    setDocUrls(u => u.filter((_, idx) => idx !== i));
  const setDocUrl = (i: number, val: string) =>
    setDocUrls(u => u.map((v, idx) => (idx === i ? val : v)));

  const handleRun = () => {
    const validDocs = docUrls.filter(u => u.trim());
    if (!repoUrl.trim()) {
      onToast("Repo URL is required", "error"); return;
    }
    if (validDocs.length === 0) {
      onToast("At least one doc URL is required", "error"); return;
    }

    setRunning(true);
    setLogs([]);
    setPhase(0);

    cancelRef.current = openRunStream(repoUrl.trim(), validDocs, {
      onEvent: (evt) => {
        setLogs(l => [...l, evt]);
        if (evt.type === "phase") {
          const d = evt.data as { phase?: number } | undefined;
          setPhase(d?.phase ?? 0);
        }
      },
      onResult: (result) => {
        onResult(result);
        onToast(
          `Done! ${result.files_fixed} file(s) fixed, branch: ${result.branch ?? "none"}`,
          "success"
        );
      },
      onError: (msg) => onToast(msg, "error"),
      onDone: () => { setRunning(false); cancelRef.current = null; },
    });
  };

  const handleCancel = () => {
    cancelRef.current?.();
    cancelRef.current = null;
    setRunning(false);
    setLogs(l => [...l, { type: "progress", message: "Cancelled by user." }]);
  };

  const logColor = (type: ProgressEvent["type"]) => {
    switch (type) {
      case "phase":     return "text-blue-400 font-semibold";
      case "file":      return "text-yellow-300";
      case "error":     return "text-red-400";
      case "result":    return "text-green-400 font-semibold";
      case "guidelines": return "text-purple-300";
      default:          return "text-gray-300";
    }
  };

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Run TSGFixer</h1>
        <p className="text-gray-500 text-sm mt-1">
          Point TSGFixer at a Git repo and one or more guideline docs. Claude AI will extract
          the rules, scan every file, auto-fix violations, and commit the fixes to a new branch.
        </p>
      </div>

      {/* Inputs */}
      <div className="card space-y-5">
        <div>
          <label className="form-label">Git Repository URL or Local Path</label>
          <input
            className="form-input"
            placeholder="https://github.com/org/repo  or  C:\path\to\local\repo"
            value={repoUrl}
            onChange={e => setRepoUrl(e.target.value)}
            disabled={running}
          />
        </div>

        <div className="space-y-2">
          <label className="form-label">Guideline / TSG Document URLs</label>
          {docUrls.map((url, i) => (
            <div key={i} className="flex gap-2">
              <input
                className="form-input"
                placeholder="https://learn.microsoft.com/... or SharePoint URL"
                value={url}
                onChange={e => setDocUrl(i, e.target.value)}
                disabled={running}
              />
              {docUrls.length > 1 && (
                <button
                  className="px-3 py-2 text-gray-400 hover:text-red-500 border border-gray-300 rounded-md transition-colors"
                  onClick={() => removeDocUrl(i)}
                  disabled={running}
                  title="Remove"
                >
                  ✕
                </button>
              )}
            </div>
          ))}
          <button
            className="text-sm text-blue-600 hover:text-blue-800 disabled:opacity-50"
            onClick={addDocUrl}
            disabled={running}
          >
            + Add another doc URL
          </button>
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-gray-100">
          {!running ? (
            <button
              className="btn-primary flex items-center gap-2"
              onClick={handleRun}
              disabled={!repoUrl.trim() || docUrls.every(u => !u.trim())}
            >
              Run TSGFixer →
            </button>
          ) : (
            <div className="flex items-center gap-4">
              <span className="text-sm text-blue-600 flex items-center gap-2">
                <span className="inline-block w-3 h-3 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
                Running...
              </span>
              <button className="btn-danger text-sm" onClick={handleCancel}>
                Cancel
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Phase progress bar */}
      {(running || logs.length > 0) && (
        <div className="card space-y-2 py-4">
          <div className="flex justify-between text-xs text-gray-500 mb-1">
            {PHASES.map((p, i) => (
              <span
                key={i}
                className={`${
                  i + 1 < currentPhase ? "text-green-600 font-medium" :
                  i + 1 === currentPhase ? "text-blue-600 font-semibold" :
                  "text-gray-400"
                }`}
              >
                {i + 1 < currentPhase ? "✓ " : i + 1 === currentPhase ? "→ " : ""}{p}
              </span>
            ))}
          </div>
          <div className="w-full bg-gray-200 rounded-full h-2">
            <div
              className="bg-blue-600 h-2 rounded-full transition-all duration-500"
              style={{ width: `${Math.min((currentPhase / PHASES.length) * 100, 100)}%` }}
            />
          </div>
        </div>
      )}

      {/* Live log */}
      {logs.length > 0 && (
        <div className="card p-0 overflow-hidden">
          <div className="bg-gray-900 px-4 py-2 text-xs text-gray-400 border-b border-gray-700 flex justify-between">
            <span>Live log</span>
            <button
              className="hover:text-white"
              onClick={() => setLogs([])}
              disabled={running}
            >
              Clear
            </button>
          </div>
          <div
            ref={logRef}
            className="bg-gray-950 font-mono text-xs p-4 h-80 overflow-y-auto space-y-0.5"
          >
            {logs.map((evt, i) => (
              <div key={i} className={logColor(evt.type)}>
                {evt.type === "phase" ? `\n▌ ${evt.message}` : `  ${evt.message}`}
              </div>
            ))}
            {running && (
              <div className="text-gray-500 animate-pulse">  ...</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
