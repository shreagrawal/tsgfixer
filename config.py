"""
Configuration management — saves/loads TSGFixer settings to config.json
"""
import json
from pathlib import Path

CONFIG_FILE = Path(__file__).parent / "config.json"

DEFAULTS = {
    "anthropic_api_key": "",
    "azureauth_path": r"C:\Users\shragrawal\AppData\Local\Programs\AzureAuth\0.9.5\azureauth.exe",
    "sharepoint_tenant": "microsoft.sharepoint.com",
    "default_branch_prefix": "tsgfixer/fixes",
    "git_user_name": "",
    "git_user_email": "",
    "max_files": 50,
    "engms_resource": "https://graph.microsoft.com",
}


def load() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            data = json.load(f)
        # Merge with defaults so new keys are always present
        merged = {**DEFAULTS, **data}
        return merged
    return dict(DEFAULTS)


def save(cfg: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)
