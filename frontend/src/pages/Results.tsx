import { useState } from "react";
import type { RunResult, Violation } from "../types";

interface Props {
  result: RunResult | null;
}

function ViolationCard({ v }: { v: Violation }) {
  const [expanded, setExpanded] = useState(false);
  const severityBadge: Record<string, string> = {
    error:   "bg-red-100 text-red-700",
    warning: "bg-yellow-100 text-yellow-700",
    info:    "bg-blue-100 text-blue-700",
  };

  return (
    <div className="border border-gray-200 rounded-md overflow-hidden">
      <button
        className="w-full flex items-start gap-3 px-4 py-3 text-left hover:bg-gray-50 transition-colors"
        onClick={() => setExpanded(e => !e)}
      >
        <span className="text-gray-400 mt-0.5">{expanded ? "▼" : "▶"}</span>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`text-xs font-mono px-1.5 py-0.5 rounded ${severityBadge["error"] ?? "bg-gray-100 text-gray-700"}`}>
              {v.rule_id}
            </span>
            <span className="text-sm font-medium text-gray-800 truncate">{v.description}</span>
          </div>
          <div className="text-xs text-gray-400 mt-0.5">Line {v.line_number}</div>
        </div>
      </button>

      {expanded && (
        <div className="border-t border-gray-100 px-4 py-3 space-y-3 bg-gray-50">
          <div>
            <div className="text-xs font-medium text-gray-500 mb-1">Original</div>
            <pre className="bg-red-50 border border-red-200 rounded text-xs p-3 overflow-x-auto text-red-800 whitespace-pre-wrap">
              {v.original_snippet}
            </pre>
          </div>
          {v.fixed_snippet && (
            <div>
              <div className="text-xs font-medium text-gray-500 mb-1">Fixed</div>
              <pre className="bg-green-50 border border-green-200 rounded text-xs p-3 overflow-x-auto text-green-800 whitespace-pre-wrap">
                {v.fixed_snippet}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function FileSection({ filePath, violations }: { filePath: string; violations: Violation[] }) {
  const [open, setOpen] = useState(true);
  return (
    <div className="card p-0 overflow-hidden">
      <button
        className="w-full flex items-center gap-3 px-5 py-4 bg-gray-50 hover:bg-gray-100 transition-colors text-left border-b border-gray-200"
        onClick={() => setOpen(o => !o)}
      >
        <span className="text-gray-400">{open ? "▼" : "▶"}</span>
        <span className="font-mono text-sm font-medium text-gray-800 flex-1">{filePath}</span>
        <span className="text-xs bg-red-100 text-red-700 px-2 py-0.5 rounded-full">
          {violations.length} violation{violations.length !== 1 ? "s" : ""}
        </span>
      </button>
      {open && (
        <div className="p-4 space-y-2">
          {violations.map((v, i) => (
            <ViolationCard key={i} v={v} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function Results({ result }: Props) {
  if (!result) {
    return (
      <div className="max-w-4xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Results</h1>
          <p className="text-gray-500 text-sm mt-1">
            Run TSGFixer first to see results here.
          </p>
        </div>
        <div className="card text-center py-12 text-gray-400">
          No results yet. Go to <strong>Run Fixer</strong> to start.
        </div>
      </div>
    );
  }

  const { guidelines, scan_results, fixed_files, branch, total_violations, files_scanned, files_fixed } = result;

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Results</h1>
        <p className="text-gray-500 text-sm mt-1">{guidelines.summary}</p>
      </div>

      {/* Summary bar */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {[
          { label: "Files scanned",   value: files_scanned },
          { label: "Violations found", value: total_violations, highlight: total_violations > 0 },
          { label: "Files fixed",      value: files_fixed, highlight: files_fixed > 0, positive: true },
          { label: "Guidelines",       value: guidelines.guidelines.length },
        ].map(({ label, value, highlight, positive }) => (
          <div key={label} className="card py-4 text-center">
            <div className={`text-3xl font-bold ${highlight ? (positive ? "text-green-600" : "text-red-600") : "text-gray-800"}`}>
              {value}
            </div>
            <div className="text-xs text-gray-500 mt-1">{label}</div>
          </div>
        ))}
      </div>

      {/* Branch info */}
      {branch && (
        <div className="bg-green-50 border border-green-200 rounded-lg px-4 py-3 text-sm text-green-800">
          <strong>Committed to branch:</strong> <code className="font-mono">{branch}</code>
          <div className="text-xs text-green-600 mt-1">
            {files_fixed} file{files_fixed !== 1 ? "s" : ""} changed
            {fixed_files.length > 0 && `: ${fixed_files.slice(0, 3).join(", ")}${fixed_files.length > 3 ? ` +${fixed_files.length - 3} more` : ""}`}
          </div>
        </div>
      )}

      {/* Guidelines list */}
      {guidelines.guidelines.length > 0 && (
        <details className="card p-0 overflow-hidden">
          <summary className="px-5 py-4 bg-gray-50 cursor-pointer text-sm font-medium text-gray-700 select-none">
            {guidelines.guidelines.length} extracted guidelines
          </summary>
          <div className="p-4 space-y-2">
            {guidelines.guidelines.map(g => (
              <div key={g.id} className="flex gap-3 text-sm py-2 border-b border-gray-100 last:border-0">
                <span className="font-mono text-xs bg-gray-100 px-1.5 py-0.5 rounded h-fit mt-0.5">{g.id}</span>
                <div>
                  <div className="font-medium text-gray-800">{g.title}</div>
                  <div className="text-gray-500 text-xs mt-0.5">{g.description}</div>
                  <div className="text-xs text-gray-400 mt-0.5">Applies to: {g.applies_to} · Severity: {g.severity}</div>
                </div>
              </div>
            ))}
          </div>
        </details>
      )}

      {/* Violations by file */}
      {Object.keys(scan_results).length > 0 ? (
        <div className="space-y-4">
          <h2 className="text-lg font-semibold text-gray-800">Violations by file</h2>
          {Object.entries(scan_results).map(([filePath, scanResult]) => (
            <FileSection
              key={filePath}
              filePath={filePath}
              violations={scanResult.violations}
            />
          ))}
        </div>
      ) : (
        <div className="card text-center py-10 text-gray-400">
          No violations found — your repo is compliant with all {guidelines.guidelines.length} guidelines!
        </div>
      )}
    </div>
  );
}
