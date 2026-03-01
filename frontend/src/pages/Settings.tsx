import { useState, useEffect } from "react";
import { getConfig, saveConfig } from "../api";
import type { Config } from "../types";

interface Props { onToast: (msg: string, type: "success" | "error" | "info") => void }

const FIELDS: {
  key: keyof Config;
  label: string;
  placeholder: string;
  required?: boolean;
  type?: string;
  hint?: string;
}[] = [
  {
    key: "anthropic_api_key",
    label: "Anthropic API Key",
    placeholder: "sk-ant-...",
    required: true,
    type: "password",
    hint: "Leave blank to use ANTHROPIC_API_KEY env var or ~/.claude.json",
  },
  {
    key: "azureauth_path",
    label: "AzureAuth.exe Path",
    placeholder: "C:\\...\\azureauth.exe",
    hint: "Used for eng.ms and SharePoint authentication",
  },
  {
    key: "sharepoint_tenant",
    label: "SharePoint Tenant",
    placeholder: "microsoft.sharepoint.com",
  },
  {
    key: "engms_resource",
    label: "eng.ms Token Resource",
    placeholder: "https://graph.microsoft.com",
    hint: "The OAuth resource for acquiring an eng.ms bearer token",
  },
  {
    key: "default_branch_prefix",
    label: "Branch Prefix",
    placeholder: "tsgfixer/fixes",
  },
  {
    key: "git_user_name",
    label: "Git Commit Name",
    placeholder: "TSGFixer Bot",
    hint: "Used in commit author. Leave blank to use repo default.",
  },
  {
    key: "git_user_email",
    label: "Git Commit Email",
    placeholder: "tsgfixer@example.com",
  },
];

const DEFAULT_CONFIG: Config = {
  anthropic_api_key: "",
  azureauth_path: "",
  sharepoint_tenant: "microsoft.sharepoint.com",
  default_branch_prefix: "tsgfixer/fixes",
  git_user_name: "",
  git_user_email: "",
  max_files: 50,
  engms_resource: "https://graph.microsoft.com",
};

export default function Settings({ onToast }: Props) {
  const [form, setForm]     = useState<Config>(DEFAULT_CONFIG);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving]   = useState(false);

  useEffect(() => {
    getConfig()
      .then(cfg => setForm({ ...DEFAULT_CONFIG, ...cfg }))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const set = (k: keyof Config, v: string | number) =>
    setForm(f => ({ ...f, [k]: v }));

  const handleSave = async () => {
    if (!form.anthropic_api_key &&
        !import.meta.env.VITE_ANTHROPIC_API_KEY) {
      // API key can come from env or ~/.claude.json — not strictly required in form
    }
    setSaving(true);
    try {
      await saveConfig(form);
      onToast("Settings saved", "success");
    } catch (e: unknown) {
      const detail = (e as { response?: { data?: { detail?: string } } })
        ?.response?.data?.detail;
      onToast(detail ?? "Failed to save settings", "error");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="text-gray-400 text-sm">Loading...</div>;

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Settings</h1>
        <p className="text-gray-500 text-sm mt-1">
          Configure API keys, authentication, and git settings.
          Saved to <code className="bg-gray-100 px-1 rounded">config.json</code> on the server.
        </p>
      </div>

      <div className="card space-y-5">
        {FIELDS.map(({ key, label, placeholder, required, type, hint }) => (
          <div key={key}>
            <label className="form-label">
              {label}
              {required && <span className="text-red-500 ml-1">*</span>}
            </label>
            <input
              className="form-input"
              type={type ?? "text"}
              value={String(form[key])}
              placeholder={placeholder}
              onChange={e => set(key, e.target.value)}
            />
            {hint && <p className="text-xs text-gray-400 mt-1">{hint}</p>}
          </div>
        ))}

        {/* Max files numeric input */}
        <div>
          <label className="form-label">Max Files to Scan</label>
          <input
            className="form-input max-w-xs"
            type="number"
            min={1}
            max={500}
            value={form.max_files}
            onChange={e => set("max_files", parseInt(e.target.value) || 50)}
          />
          <p className="text-xs text-gray-400 mt-1">
            Maximum number of files to scan per run (most-recently-modified first).
          </p>
        </div>

        <div className="pt-2 border-t border-gray-100 flex justify-end">
          <button className="btn-primary" onClick={handleSave} disabled={saving}>
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </div>

      <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 text-sm text-blue-700 space-y-2">
        <p>
          <strong>API Key:</strong> If left blank, TSGFixer looks for
          <code className="bg-blue-100 px-1 rounded mx-1">ANTHROPIC_API_KEY</code>
          environment variable, then
          <code className="bg-blue-100 px-1 rounded mx-1">~/.claude.json</code>.
        </p>
        <p>
          <strong>SharePoint auth:</strong> Uses MSAL device code flow — a browser URL will be
          shown in the live log for you to authenticate.
        </p>
        <p>
          <strong>eng.ms auth:</strong> Uses AzureAuth broker (Windows corporate identity) —
          no manual token required.
        </p>
      </div>
    </div>
  );
}
