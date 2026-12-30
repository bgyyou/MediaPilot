#!/usr/bin/env python3
"""Read-only 5-platform open-source repo & public endpoint verification probe."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

REPOS = [
    ("douyin_dailyhot", "imsyy/DailyHotApi"),
    ("douyin_evil0ctal", "Evil0ctal/Douyin_TikTok_Download_API"),
    ("xhs_mcp_xpzouying", "xpzouying/xiaohongshu-mcp"),
    ("xhs_mcp_iyear", "iyear/xiaohongshu-mcp"),
    ("xhs_mcp_jobson", "jobsonlook/xhs-mcp"),
    ("x_official_xurl", "xdevplatform/xurl"),
    ("reddit_mcp_adhikasp", "adhikasp/mcp-reddit"),
]


def http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 15) -> tuple[int, Any, float]:
    hdrs = {"User-Agent": "MediaPilot-ToolProbe/2.0", "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            ms = round((time.perf_counter() - t0) * 1000, 1)
            return resp.status, json.loads(raw), ms
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")[:300]
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return e.code, {"error": raw}, ms
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return -1, {"error": f"{type(e).__name__}: {e}"}, ms


def probe_github_repos() -> list[dict[str, Any]]:
    results = []
    for label, slug in REPOS:
        status, data, ms = http_get_json(
            f"https://api.github.com/repos/{slug}",
            {"Accept": "application/vnd.github+json"},
        )
        if status == 200 and isinstance(data, dict):
            lic = data.get("license") or {}
            results.append(
                {
                    "label": label,
                    "repo": slug,
                    "http": status,
                    "ms": ms,
                    "stars": data.get("stargazers_count"),
                    "license_spdx": lic.get("spdx_id") if isinstance(lic, dict) else None,
                    "archived": data.get("archived"),
                    "pushed_at": data.get("pushed_at"),
                    "language": data.get("language"),
                    "default_branch": data.get("default_branch"),
                }
            )
        else:
            results.append({"label": label, "repo": slug, "http": status, "ms": ms, "detail": data})
    return results


def probe_github_search_xhs() -> list[dict[str, Any]]:
    status, data, ms = http_get_json(
        "https://api.github.com/search/repositories?q=xiaohongshu-mcp+in:name&sort=stars&per_page=5",
        {"Accept": "application/vnd.github+json"},
    )
    if status != 200 or not isinstance(data, dict):
        return [{"http": status, "ms": ms, "detail": data}]
    out = []
    for item in data.get("items", []):
        lic = item.get("license") or {}
        out.append(
            {
                "repo": item.get("full_name"),
                "stars": item.get("stargazers_count"),
                "license_spdx": lic.get("spdx_id") if isinstance(lic, dict) else None,
                "archived": item.get("archived"),
                "pushed_at": item.get("pushed_at"),
                "language": item.get("language"),
            }
        )
    return out


def probe_dailyhot_live() -> dict[str, Any]:
    # Check DailyHotApi public demo endpoint structure for douyin (read-only)
    endpoints = [
        "https://api-hot.imsyy.top/douyin",
        "https://api-hot.imsyy.top/all",
    ]
    out: dict[str, Any] = {}
    for url in endpoints:
        status, data, ms = http_get_json(url, timeout=12)
        if status == 200 and isinstance(data, dict):
            sample = None
            items = data.get("data")
            if isinstance(items, list) and items:
                first = items[0]
                if isinstance(first, dict):
                    sample = {k: (str(v)[:80] if isinstance(v, str) else v) for k, v in first.items()}
                else:
                    sample = str(first)[:120]
            out[url] = {
                "http": status,
                "ms": ms,
                "top_keys": list(data.keys()),
                "code": data.get("code"),
                "title": data.get("title"),
                "total": data.get("total"),
                "data_len": len(items) if isinstance(items, list) else None,
                "sample_item": sample,
            }
        else:
            out[url] = {"http": status, "ms": ms, "detail": data}
    return out


def main() -> int:
    report = {
        "github_repos": probe_github_repos(),
        "github_xhs_mcp_search": probe_github_search_xhs(),
        "dailyhot_public_probe": probe_dailyhot_live(),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
