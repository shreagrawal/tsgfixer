export interface Config {
  anthropic_api_key: string;
  azureauth_path: string;
  sharepoint_tenant: string;
  default_branch_prefix: string;
  git_user_name: string;
  git_user_email: string;
  max_files: number;
  engms_resource: string;
}

export interface Guideline {
  id: string;
  title: string;
  description: string;
  applies_to: string;
  severity: "error" | "warning" | "info";
}

export interface Guidelines {
  guidelines: Guideline[];
  applicable_extensions: string[];
  summary: string;
}

export interface Violation {
  rule_id: string;
  line_number: number;
  description: string;
  original_snippet: string;
  fixed_snippet: string;
}

export interface FileScanResult {
  violations: Violation[];
  fixed_content: string | null;
}

export interface RunResult {
  guidelines: Guidelines;
  scan_results: Record<string, FileScanResult>;
  fixed_files: string[];
  branch: string | null;
  repo_path: string;
  total_violations: number;
  files_scanned: number;
  files_fixed: number;
}

export interface ProgressEvent {
  type: "progress" | "phase" | "file" | "result" | "error" | "guidelines";
  message: string;
  data?: unknown;
}

export type Page = "run" | "results" | "settings";
