"""
Doc fetcher — retrieves guideline/TSG documents from various sources.

URL routing:
  sharepoint.com  → Microsoft Graph API (MSAL token)
  eng.ms          → Corp bearer token via AzureAuth
  everything else → Public HTTPS fetch
"""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

import requests

import auth as auth_module

# ─── Public-facing dispatcher ─────────────────────────────────────────────────

def fetch_doc(url: str, cfg: dict) -> str:
    """Fetch a document and return its text content."""
    domain = urlparse(url).netloc.lower()

    if "sharepoint.com" in domain:
        return fetch_sharepoint(url, cfg)
    elif "eng.ms" in domain or "microsoft.com" in domain:
        # Try corp token first; fall back to public
        text = fetch_engms(url, cfg)
        if text:
            return text
        return fetch_public(url)
    else:
        return fetch_public(url)


def fetch_multiple(urls: list[str], cfg: dict) -> dict[str, str]:
    """Fetch multiple URLs concurrently. Returns {url: text}."""
    results: dict[str, str] = {}

    def _fetch(url: str) -> tuple[str, str]:
        try:
            return url, fetch_doc(url, cfg)
        except Exception as e:
            return url, f"[Error fetching {url}: {e}]"

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_fetch, u): u for u in urls}
        for future in as_completed(futures):
            url, text = future.result()
            results[url] = text

    return results


# ─── Fetch strategies ─────────────────────────────────────────────────────────

def fetch_public(url: str) -> str:
    """Fetch any public HTTPS URL (learn.microsoft.com, GitHub, etc.)."""
    headers = {
        "User-Agent": "Mozilla/5.0 TSGFixer/1.0",
        "Accept": "text/html,application/xhtml+xml,text/plain",
    }
    resp = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    if "html" in content_type:
        return html_to_text(resp.text)
    return resp.text


def fetch_engms(url: str, cfg: dict) -> str:
    """Fetch an eng.ms or internal Microsoft doc using AzureAuth bearer token."""
    token = auth_module.get_corp_token(
        azureauth_path=cfg.get("azureauth_path", ""),
        resource=cfg.get("engms_resource", "https://graph.microsoft.com"),
    )
    if not token:
        # Fall back silently; caller will retry with public fetch
        return ""

    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "TSGFixer/1.0",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
        resp.raise_for_status()
        content_type = resp.headers.get("content-type", "")
        if "html" in content_type:
            return html_to_text(resp.text)
        return resp.text
    except Exception:
        return ""


def fetch_sharepoint(url: str, cfg: dict) -> str:
    """
    Fetch a SharePoint page or file via Microsoft Graph API.
    Falls back to direct HTTP with corp token if Graph SDK unavailable.
    """
    # Strategy 1: Try msgraph-sdk-python if available
    try:
        return _fetch_sharepoint_graph(url, cfg)
    except ImportError:
        pass
    except Exception:
        pass

    # Strategy 2: Direct HTTP with MSAL token
    token_result = auth_module.get_sharepoint_token(cfg.get("sharepoint_tenant", ""))
    if token_result and "token" in token_result:
        headers = {
            "Authorization": f"Bearer {token_result['token']}",
            "User-Agent": "TSGFixer/1.0",
        }
        try:
            resp = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            if "html" in content_type:
                return html_to_text(resp.text)
            return resp.text
        except Exception:
            pass

    # Strategy 3: Public fetch (may work for some SharePoint sites)
    return fetch_public(url)


def _fetch_sharepoint_graph(url: str, cfg: dict) -> str:
    """Use msgraph-sdk-python to fetch SharePoint page content via Graph API."""
    from msgraph import GraphServiceClient  # type: ignore
    from azure.identity import DeviceCodeCredential  # type: ignore

    # Extract site and page path from SharePoint URL
    # e.g. https://microsoft.sharepoint.com/teams/MySite/SitePages/MyPage.aspx
    parsed = urlparse(url)
    path_parts = parsed.path.strip("/").split("/")

    # Build Graph API URL for page content
    # Try /pages endpoint for modern SharePoint pages
    site_path = "/".join(path_parts[:2]) if len(path_parts) >= 2 else path_parts[0]

    token_result = auth_module.get_sharepoint_token(cfg.get("sharepoint_tenant", ""))
    if not token_result or "token" not in token_result:
        raise Exception("No SharePoint token available")

    headers = {
        "Authorization": f"Bearer {token_result['token']}",
        "Accept": "application/json",
    }

    # Try to get site ID
    hostname = parsed.netloc
    graph_site_url = f"https://graph.microsoft.com/v1.0/sites/{hostname}:/{site_path}"
    resp = requests.get(graph_site_url, headers=headers, timeout=30)
    if resp.status_code != 200:
        raise Exception(f"Could not resolve SharePoint site: {resp.status_code}")

    site_data = resp.json()
    site_id = site_data.get("id", "")

    # Try pages endpoint
    if "SitePages" in url:
        page_name = path_parts[-1]
        pages_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/pages"
        resp = requests.get(pages_url, headers=headers, timeout=30)
        if resp.status_code == 200:
            pages = resp.json().get("value", [])
            for page in pages:
                if page.get("name", "").lower() == page_name.lower():
                    # Get page content
                    page_id = page.get("id", "")
                    content_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/pages/{page_id}/microsoft.graph.sitePage/webParts"
                    content_resp = requests.get(content_url, headers=headers, timeout=30)
                    if content_resp.status_code == 200:
                        parts = content_resp.json().get("value", [])
                        texts = []
                        for part in parts:
                            inner = part.get("innerHtml", "") or part.get("data", {}).get("bodyHtml", "")
                            if inner:
                                texts.append(html_to_text(inner))
                        return "\n\n".join(texts)

    # Fallback: fetch as drive item
    file_path = "/".join(path_parts[2:]) if len(path_parts) > 2 else ""
    if file_path:
        drive_url = f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root:/{file_path}:/content"
        resp = requests.get(drive_url, headers=headers, timeout=30)
        if resp.status_code == 200:
            return resp.text

    raise Exception("Could not retrieve SharePoint content via Graph API")


# ─── HTML → Text ──────────────────────────────────────────────────────────────

def html_to_text(html: str) -> str:
    """Strip HTML tags and extract meaningful text content."""
    try:
        from bs4 import BeautifulSoup  # type: ignore

        soup = BeautifulSoup(html, "html.parser")

        # Remove navigation, scripts, styles, headers, footers
        for tag in soup.find_all(["script", "style", "nav", "header", "footer",
                                   "aside", "noscript", "iframe"]):
            tag.decompose()

        # Remove elements with navigation-like classes/ids
        for tag in soup.find_all(True, class_=re.compile(
                r"nav|sidebar|menu|breadcrumb|toc|header|footer", re.I)):
            tag.decompose()

        # Try to find main content area
        main = (soup.find("main") or
                soup.find("article") or
                soup.find(id=re.compile(r"content|main|article", re.I)) or
                soup.find("body") or
                soup)

        # Get text with some whitespace normalization
        text = main.get_text(separator="\n")
        # Collapse multiple blank lines
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        return text.strip()

    except ImportError:
        # Simple regex fallback if BeautifulSoup not available
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"&nbsp;", " ", text)
        text = re.sub(r"&lt;", "<", text)
        text = re.sub(r"&gt;", ">", text)
        text = re.sub(r"&amp;", "&", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()
