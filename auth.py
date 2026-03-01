"""
Authentication — AzureAuth broker/IWA for eng.ms + MSAL device code for SharePoint.
"""
import subprocess
import json
import time
from pathlib import Path

TOKEN_CACHE_FILE = Path.home() / ".tsgfixer_token_cache.json"

# In-memory caches (cleared on process restart)
_corp_token_cache: str | None = None
_sharepoint_token_cache: dict | None = None  # {"token": str, "expires_at": float}


# ─── Corp / eng.ms token via AzureAuth ────────────────────────────────────────

def get_corp_token(azureauth_path: str = "", resource: str = "https://graph.microsoft.com") -> str | None:
    """Get a bearer token via AzureAuth broker or IWA mode for corp resources."""
    global _corp_token_cache
    if _corp_token_cache:
        return _corp_token_cache

    path = azureauth_path or r"C:\Users\shragrawal\AppData\Local\Programs\AzureAuth\0.9.5\azureauth.exe"
    if not Path(path).exists():
        return None

    for mode in ("broker", "iwa"):
        try:
            result = subprocess.run(
                [path, "ado", "token", "--mode", mode,
                 "--domain", "microsoft.com", "--output", "token"],
                capture_output=True, text=True, timeout=30
            )
            token = result.stdout.strip()
            if token:
                _corp_token_cache = token
                return token
        except Exception:
            continue

    return None


# ─── SharePoint token via MSAL device code ────────────────────────────────────

def get_sharepoint_token(tenant: str = "microsoft.sharepoint.com") -> dict | None:
    """
    Get a SharePoint/Graph token using MSAL device code flow.
    Persists token cache to ~/.tsgfixer_token_cache.json.
    Returns {"token": str} or {"auth_required": True, "message": str, "url": str, "user_code": str}
    """
    global _sharepoint_token_cache

    # Check in-memory cache
    if _sharepoint_token_cache:
        if time.time() < _sharepoint_token_cache.get("expires_at", 0) - 60:
            return {"token": _sharepoint_token_cache["token"]}

    try:
        import msal

        authority = "https://login.microsoftonline.com/microsoft.com"
        client_id = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"  # Azure CLI public client
        scopes = ["https://graph.microsoft.com/Sites.Read.All"]

        # Load persistent token cache
        cache = msal.SerializableTokenCache()
        if TOKEN_CACHE_FILE.exists():
            cache.deserialize(TOKEN_CACHE_FILE.read_text())

        app = msal.PublicClientApplication(
            client_id, authority=authority, token_cache=cache
        )

        # Try silent acquisition first
        accounts = app.get_accounts()
        if accounts:
            result = app.acquire_token_silent(scopes, account=accounts[0])
            if result and "access_token" in result:
                _persist_cache(cache)
                _sharepoint_token_cache = {
                    "token": result["access_token"],
                    "expires_at": time.time() + result.get("expires_in", 3600)
                }
                return {"token": result["access_token"]}

        # Initiate device code flow (non-blocking — return info to frontend)
        flow = app.initiate_device_flow(scopes=scopes)
        if "user_code" not in flow:
            return None

        return {
            "auth_required": True,
            "message": flow.get("message", ""),
            "url": flow.get("verification_uri", "https://microsoft.com/devicelogin"),
            "user_code": flow.get("user_code", ""),
            "_flow": flow,  # Internal: used by complete_device_auth
            "_app": app,
            "_cache": cache,
        }

    except ImportError:
        return {"error": "msal package not installed. Run: pip install msal"}
    except Exception as e:
        return {"error": str(e)}


def complete_device_auth(flow_data: dict) -> dict | None:
    """
    Poll MSAL to complete device code flow after user has authenticated.
    flow_data must contain _flow, _app, _cache from get_sharepoint_token().
    """
    global _sharepoint_token_cache
    try:
        app = flow_data["_app"]
        flow = flow_data["_flow"]
        cache = flow_data["_cache"]
        scopes = ["https://graph.microsoft.com/Sites.Read.All"]

        result = app.acquire_token_by_device_flow(flow)
        if result and "access_token" in result:
            _persist_cache(cache)
            _sharepoint_token_cache = {
                "token": result["access_token"],
                "expires_at": time.time() + result.get("expires_in", 3600)
            }
            return {"token": result["access_token"]}
        return None
    except Exception:
        return None


def _persist_cache(cache):
    if cache.has_state_changed:
        TOKEN_CACHE_FILE.write_text(cache.serialize())


def clear_cache():
    global _corp_token_cache, _sharepoint_token_cache
    _corp_token_cache = None
    _sharepoint_token_cache = None
    if TOKEN_CACHE_FILE.exists():
        TOKEN_CACHE_FILE.unlink()
