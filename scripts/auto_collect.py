#!/usr/bin/env python3
"""Scheduled collector for PaperHub OS.

Reads AUTO_COLLECT_* and API_PORT from the project .env, searches the
configured keywords, filters to papers with an open PDF URL, and enqueues
a batch of download tasks. State is stored in .state/auto-collect.json so
already-attempted papers are skipped on later runs.

Usage: python3 scripts/auto_collect.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
STATE_PATH = ROOT / ".state" / "auto-collect.json"


def load_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


DOTENV = load_dotenv(ENV_PATH)


def setting(name: str, default: str | None = None) -> str | None:
    if name in os.environ:
        return os.environ[name]
    return DOTENV.get(name, default)


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {message}", flush=True)


def api_base() -> str:
    port = setting("API_PORT", "18476")
    return f"http://127.0.0.1:{port}"


def request_json(url: str, payload: dict | None = None, timeout: int = 60):
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def load_state() -> set[int]:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return {int(x) for x in data.get("attempted", [])}
    except Exception:
        return set()


def save_state(attempted: set[int]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"attempted": sorted(attempted), "updated_at": datetime.now(timezone.utc).isoformat()}, indent=1),
        encoding="utf-8",
    )
    tmp.replace(STATE_PATH)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="仅列出候选论文，不创建任务")
    args = parser.parse_args()

    if (setting("AUTO_COLLECT_ENABLED", "false") or "false").strip().lower() not in ("1", "true", "yes", "on"):
        log("AUTO_COLLECT_ENABLED is false; skipping")
        return 0

    raw_queries = setting("AUTO_COLLECT_QUERIES", "") or ""
    queries = [q.strip() for q in re.split(r"[,\n;]+", raw_queries) if q.strip()]
    if not queries:
        log("no AUTO_COLLECT_QUERIES configured; skipping")
        return 0
    try:
        per_query = max(1, int(setting("AUTO_COLLECT_LIMIT_PER_QUERY", "3") or "3"))
        max_per_run = max(1, int(setting("AUTO_COLLECT_MAX_PER_RUN", "5") or "5"))
        days = max(1, int(setting("AUTO_COLLECT_DAYS", "30") or "30"))
    except ValueError:
        log("invalid AUTO_COLLECT numeric settings; skipping")
        return 1
    source = (setting("AUTO_COLLECT_SOURCE", "arxiv") or "arxiv").strip()
    now = datetime.now(timezone.utc)
    window = f"[{(now - timedelta(days=days)):%Y%m%d%H%M} TO {now:%Y%m%d%H%M}]"

    base = api_base()
    attempted = load_state()
    selected: dict[int, dict] = {}
    errors = 0

    for query in queries:
        if len(selected) >= max_per_run:
            break
        params = {"q": query, "limit": 20}
        if source:
            params["source"] = source
        if source == "arxiv" and "submittedDate" not in query:
            params["q"] = f"{query} AND submittedDate:{window}"
        url = f"{base}/api/v1/search?" + urllib.parse.urlencode(params)
        try:
            _, body = request_json(url)
        except Exception as exc:
            errors += 1
            log(f"search failed for {query!r}: {exc}")
            continue
        picked = 0
        for paper in body.get("results", []):
            if len(selected) >= max_per_run or picked >= per_query:
                break
            pid = paper.get("id")
            if not pid or pid in attempted or pid in selected:
                continue
            if paper.get("has_pdf") or not paper.get("pdf_url"):
                continue
            selected[int(pid)] = paper
            picked += 1
        log(f"query {query!r}: candidates={picked} (sources={body.get('sources')})")

    if not selected:
        log("no new open-access candidates found")
        return 0 if errors == 0 else 1

    ids = list(selected)[:max_per_run]
    if args.dry_run:
        for pid in ids:
            p = selected[pid]
            log(f"[dry-run] #{pid} {p.get('title', '')[:90]}")
        return 0 if errors == 0 else 1

    try:
        status, body = request_json(f"{base}/api/v1/downloads/batch", {"paper_ids": ids}, timeout=60)
    except Exception as exc:
        log(f"batch download request failed: {exc}")
        return 1

    for pid in ids:
        attempted.add(pid)
    save_state(attempted)
    log(f"batch enqueued: status={status} total={body.get('total')} created={body.get('created')} skipped={body.get('skipped')}")
    for row in body.get("results", []):
        if row.get("outcome") == "created" and row.get("task_id"):
            p = selected.get(int(row.get("paper_id", 0)), {})
            log(f"  task #{row['task_id']} -> paper #{row.get('paper_id')} {p.get('title', '')[:80]}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
