"""
LLM Engine — uses Claude AI to extract guidelines from docs and scan/fix files.

Phase 1: Extract structured guidelines from doc text.
Phase 2: Scan each file for violations and generate fixes.
"""
import os
import re
import json
import sys
from pathlib import Path

import anthropic

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore

MODEL = "claude-sonnet-4-6"

EXTRACT_SYSTEM = """You are a technical standards analyst. Your job is to read TSG (Troubleshooting Guide) and engineering guideline documents and extract the specific rules, standards, and requirements that code or files must follow.

Extract ALL actionable rules. Be precise about what constitutes a violation.

Return ONLY a valid JSON object — no commentary, no markdown fences:
{
  "guidelines": [
    {
      "id": "G001",
      "title": "<short rule title>",
      "description": "<precise description of the rule and what violates it>",
      "applies_to": "<file types this applies to, e.g. '*.py', '*.ts', 'all'>",
      "severity": "error|warning|info"
    }
  ],
  "applicable_extensions": [".py", ".ts"],
  "summary": "<1-2 sentence summary of the overall guidelines>"
}"""

SCAN_SYSTEM = """You are a code reviewer enforcing specific technical guidelines. You will be given a file's content and a list of guidelines to check.

For each violation found, identify the exact line number, describe the issue, provide the original snippet, and write a corrected replacement snippet.

If the file has violations and you can fix them, provide the complete corrected file content in "fixed_content".
If the file has no violations, return an empty violations list and null for fixed_content.

Return ONLY a valid JSON object — no commentary, no markdown fences:
{
  "violations": [
    {
      "rule_id": "G001",
      "line_number": 42,
      "description": "<what the violation is>",
      "original_snippet": "<the offending code, 1-5 lines>",
      "fixed_snippet": "<the corrected replacement>"
    }
  ],
  "fixed_content": "<complete corrected file content, or null if no fixes needed>"
}"""


# ─── API key resolution ────────────────────────────────────────────────────────

def get_api_key(cfg: dict) -> str:
    """Resolve Anthropic API key from config → env → ~/.claude.json."""
    # 1. Config file
    key = cfg.get("anthropic_api_key", "")
    if key:
        return key

    # 2. Environment variable
    key = os.getenv("ANTHROPIC_API_KEY", "")
    if key:
        return key

    # 3. Claude Code local config
    try:
        claude_json = Path.home() / ".claude.json"
        if claude_json.exists():
            data = json.loads(claude_json.read_text())
            key = data.get("primaryApiKey", "")
            if key:
                return key
    except Exception:
        pass

    raise ValueError(
        "Anthropic API key not found. Set it in Settings, "
        "ANTHROPIC_API_KEY env var, or ~/.claude.json"
    )


# ─── JSON parsing helper ───────────────────────────────────────────────────────

def _parse_json(raw: str) -> dict:
    """Strip markdown fences and parse JSON from Claude response."""
    text = raw.strip()

    # Strip ```json ... ``` fences
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first and last fence lines
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Fallback: extract first {...} block
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


# ─── Phase 1: Extract guidelines ──────────────────────────────────────────────

def extract_guidelines(doc_texts: dict[str, str], api_key: str) -> dict:
    """
    Send all fetched doc texts to Claude and extract structured guidelines.
    Returns the parsed guidelines dict.
    """
    client = anthropic.Anthropic(api_key=api_key)

    # Build combined doc content (truncate very large docs)
    parts = []
    for url, text in doc_texts.items():
        truncated = text[:15_000] if len(text) > 15_000 else text
        parts.append(f"=== Document: {url} ===\n{truncated}")
    combined = "\n\n".join(parts)

    user_msg = (
        "Extract all rules and guidelines from the following documents. "
        "Return them as structured JSON.\n\n"
        f"{combined}"
    )

    message = client.messages.create(
        model=MODEL,
        max_tokens=8096,
        system=EXTRACT_SYSTEM,
        messages=[{"role": "user", "content": user_msg}],
    )

    raw = message.content[0].text.strip()
    return _parse_json(raw)


# ─── Phase 2: Scan & fix a single file ────────────────────────────────────────

def scan_file_for_violations(
    file_path: str,
    file_content: str,
    guidelines: dict,
    api_key: str,
) -> dict:
    """
    Ask Claude to scan one file for guideline violations.
    Returns {"violations": [...], "fixed_content": str|None}
    """
    client = anthropic.Anthropic(api_key=api_key)

    # Build guidelines summary for the prompt
    rules = guidelines.get("guidelines", [])
    rules_text = "\n".join(
        f"[{r['id']}] {r['title']} (severity: {r['severity']}): {r['description']}"
        for r in rules
    )

    # Truncate large files
    content = file_content[:80_000] if len(file_content) > 80_000 else file_content

    user_msg = (
        f"File: {file_path}\n\n"
        f"Guidelines to enforce:\n{rules_text}\n\n"
        f"File content:\n```\n{content}\n```\n\n"
        "Scan this file for violations of the above guidelines and provide fixes."
    )

    message = client.messages.create(
        model=MODEL,
        max_tokens=16_000,
        system=SCAN_SYSTEM,
        messages=[{"role": "user", "content": user_msg}],
    )

    raw = message.content[0].text.strip()
    try:
        return _parse_json(raw)
    except Exception:
        return {"violations": [], "fixed_content": None, "parse_error": raw[:200]}
