"""The LLM-in-the-loop editor: shell out to Claude Code headless to apply edits.

We use ``claude -p <prompt> --output-format json`` so the editor gets file +
bash tools for free and returns its own ``total_cost_usd``, which feeds the
per-family cost cap. On ``dry_run`` the prompt is returned but not executed.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config


@dataclass
class EditResult:
    cost_usd: float = 0.0
    summary: str = ""
    raw: str = ""
    ran: bool = False
    error: str | None = None
    prompt: str = ""


def apply_edit(
    prompt: str,
    *,
    cwd: Path,
    dry_run: bool = False,
    timeout: float = 1800.0,
    allowed_tools: str = config.EDITOR_ALLOWED_TOOLS,
) -> EditResult:
    res = EditResult(prompt=prompt)
    if dry_run:
        res.summary = "(dry-run) editor not invoked"
        return res

    cmd = [
        config.EDITOR_CLI,
        "-p", prompt,
        "--output-format", "json",
        "--allowedTools", allowed_tools,
    ]
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout
        )
    except Exception as e:  # noqa: BLE001
        res.error = f"editor invocation failed: {e}"
        return res

    res.ran = True
    res.raw = proc.stdout
    if proc.returncode != 0:
        res.error = f"editor exited {proc.returncode}: {proc.stderr[:500]}"
        return res

    try:
        data = json.loads(proc.stdout)
        # Claude Code headless JSON: {"result": "...", "total_cost_usd": ...}
        res.cost_usd = float(data.get("total_cost_usd", data.get("cost_usd", 0.0)) or 0.0)
        res.summary = str(data.get("result", ""))[:4000]
    except Exception:  # noqa: BLE001 - fall back to raw text
        res.summary = proc.stdout[:4000]
    return res
