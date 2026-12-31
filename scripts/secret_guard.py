#!/usr/bin/env python3
"""MediaPilot Secret & Privacy Guard.

Scans git-tracked (or staged / specified) files for:
1. Known cloud & AI provider API keys / tokens / private key blocks
2. High-entropy secret assignments
3. Host-machine absolute user/workspace paths
4. Personal email addresses and mainland China mobile phone numbers

Exit codes:
  0 - Clean (0 findings)
  1 - One or more security/privacy findings detected
"""

from __future__ import annotations

import argparse
import math
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

# Constructed dynamically so this scanner file never embeds raw trigger literals.
_P_OPENAI = "sk" + "-"
_P_BAILIAN_WS = "sk" + "-" + "ws" + "-"
_P_GOOGLE = "AI" + "za"
_P_GOOGLE_AQ = "A" + "Q."
_P_GH_PAT = "gh" + "p_"
_P_GH_OAUTH = "gh" + "o_"
_P_GH_FINE = "github_" + "pat_"
_P_AWS = "AK" + "IA"
_P_SLACK = "xo" + "x"
_P_HF = "h" + "f_"
_P_PEM = "-----BEGIN "

_WIN_USERS_SEG = "User" + "s"
_WIN_WORK_SEG = "wor" + "k"
_POSIX_HOME_SEG = "ho" + "me"


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    message: str


@dataclass(frozen=True)
class Rule:
    rule_id: str
    description: str
    pattern: re.Pattern[str]


RULES: tuple[Rule, ...] = (
    Rule(
        "secret.bailian_ws_key",
        "Potential Alibaba Cloud Bailian / DashScope API key (sk-ws- prefix)",
        re.compile(rf"\b{re.escape(_P_BAILIAN_WS)}[A-Za-z0-9._-]{{24,}}(?:\b|(?![A-Za-z0-9._-]))"),
    ),
    Rule(
        "secret.openai_key",
        "Potential OpenAI/Anthropic API key",
        re.compile(rf"\b{re.escape(_P_OPENAI)}(?:proj-|ant-)?[A-Za-z0-9_-]{{20,}}\b"),
    ),
    Rule(
        "secret.google_api_key",
        "Potential Google/Gemini API key",
        re.compile(rf"\b{re.escape(_P_GOOGLE)}[0-9A-Za-z_-]{{30,}}\b"),
    ),
    Rule(
        "secret.google_vertex_express_key",
        "Potential Google Vertex/Express API key (AQ. prefix)",
        re.compile(rf"\b{re.escape(_P_GOOGLE_AQ)}[A-Za-z0-9_-]{{30,}}(?:\b|(?![A-Za-z0-9_-]))"),
    ),
    Rule(
        "secret.github_token",
        "Potential GitHub access token",
        re.compile(
            rf"\b(?:{re.escape(_P_GH_PAT)}|{re.escape(_P_GH_OAUTH)})[A-Za-z0-9]{{20,}}\b"
            rf"|\b{re.escape(_P_GH_FINE)}[A-Za-z0-9_]{{20,}}\b"
        ),
    ),
    Rule(
        "secret.aws_access_key",
        "Potential AWS Access Key ID",
        re.compile(rf"\b{re.escape(_P_AWS)}[0-9A-Z]{{16}}\b"),
    ),
    Rule(
        "secret.slack_token",
        "Potential Slack token",
        re.compile(rf"\b{re.escape(_P_SLACK)}[baprs]-[0-9A-Za-z-]{{12,}}\b"),
    ),
    Rule(
        "secret.hf_token",
        "Potential Hugging Face token",
        re.compile(rf"\b{re.escape(_P_HF)}[A-Za-z0-9]{{24,}}\b"),
    ),
    Rule(
        "secret.private_key_header",
        "PEM private key block header",
        re.compile(rf"{re.escape(_P_PEM)}(?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"),
    ),
    Rule(
        "privacy.host_windows_path",
        "Host Windows absolute user/work path",
        re.compile(
            rf"(?<![A-Za-z0-9_])[A-Za-z]:[\\/](?:{_WIN_USERS_SEG}|{_WIN_WORK_SEG})[\\/][^\s\"'`<>]+",
            re.IGNORECASE,
        ),
    ),
    Rule(
        "privacy.host_posix_path",
        "Host POSIX absolute user home path",
        re.compile(
            rf"(?<![A-Za-z0-9_./])/(?:{_WIN_USERS_SEG}|{_POSIX_HOME_SEG})/[A-Za-z0-9._-]+/"
        ),
    ),
    Rule(
        "privacy.cn_mobile",
        "Potential personal mainland China mobile number",
        re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    ),
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_SAFE_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "users.noreply.github.com",
    "mediapilot.local",
    "localhost",
}

_ASSIGNMENT_RE = re.compile(
    r"""(?ix)
    \b([A-Z0-9_]*(?:API_KEY|SECRET_KEY|ACCESS_KEY|PRIVATE_KEY|AUTH_TOKEN|ACCESS_TOKEN|HF_TOKEN|CLIENT_SECRET|PASSWORD|PASSWD)[A-Z0-9_]*)\b
    \s*[:=]\s*
    ["']?([A-Za-z0-9+/=._-]{20,})["']?
    """
)

_PLACEHOLDER_MARKERS = (
    "your_key",
    "your_token",
    "your_secret",
    "placeholder",
    "changeme",
    "replace_me",
    "example",
    "dummy",
    "sample",
    "test_only",
    "xxxxxx",
)

_BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".mp4",
    ".mov",
    ".wav",
    ".mp3",
}


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def _is_placeholder(value: str) -> bool:
    low = value.lower()
    if any(marker in low for marker in _PLACEHOLDER_MARKERS):
        return True
    if len(set(low)) <= 4:
        return True
    return False


def scan_text(text: str, file_label: str = "<memory>") -> list[Finding]:
    findings: list[Finding] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for rule in RULES:
            if rule.pattern.search(line):
                findings.append(
                    Finding(
                        file=file_label,
                        line=line_no,
                        rule=rule.rule_id,
                        message=rule.description,
                    )
                )

        for match in _EMAIL_RE.finditer(line):
            domain = match.group(1).lower()
            if domain not in _SAFE_EMAIL_DOMAINS:
                findings.append(
                    Finding(
                        file=file_label,
                        line=line_no,
                        rule="privacy.personal_email",
                        message=f"Potential personal email domain ({domain})",
                    )
                )

        for match in _ASSIGNMENT_RE.finditer(line):
            var_name, value = match.group(1), match.group(2)
            if _is_placeholder(value):
                continue
            if shannon_entropy(value) >= 3.6:
                findings.append(
                    Finding(
                        file=file_label,
                        line=line_no,
                        rule="secret.high_entropy_assignment",
                        message=f"High-entropy secret assigned to {var_name}",
                    )
                )
    return findings


def scan_file(path: Path, repo_root: Path | None = None) -> list[Finding]:
    if path.suffix.lower() in _BINARY_SUFFIXES or not path.is_file():
        return []
    raw = path.read_bytes()
    if b"\x00" in raw[:4096]:
        return []
    text = raw.decode("utf-8", errors="replace")
    label = str(path.relative_to(repo_root)) if repo_root else str(path)
    return scan_text(text, file_label=label.replace("\\", "/"))


def _git_files(repo_root: Path, staged: bool) -> list[Path]:
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"] if staged else ["git", "ls-files"]
    result = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    paths: list[Path] = []
    for rel in result.stdout.splitlines():
        rel = rel.strip()
        if not rel:
            continue
        candidate = repo_root / rel
        if candidate.is_file():
            paths.append(candidate)
    return paths


def scan_files(paths: Iterable[Path], repo_root: Path | None = None) -> tuple[list[Finding], int]:
    all_findings: list[Finding] = []
    count = 0
    for path in paths:
        count += 1
        all_findings.extend(scan_file(path, repo_root=repo_root))
    return all_findings, count


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Secret & Privacy Guard")
    parser.add_argument("--staged", action="store_true", help="Scan only git staged files")
    parser.add_argument("paths", nargs="*", help="Optional explicit file paths to scan")
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parent.parent
    if args.paths:
        target_paths = [Path(p).resolve() for p in args.paths]
        root_for_label = repo_root if all(repo_root in p.parents or p == repo_root for p in target_paths) else None
    else:
        target_paths = _git_files(repo_root, staged=args.staged)
        root_for_label = repo_root

    findings, scanned = scan_files(target_paths, repo_root=root_for_label)
    if findings:
        for f in findings:
            print(f"{f.file}:{f.line}: [{f.rule}] {f.message}", file=sys.stderr)
        print(f"FAIL: {len(findings)} finding(s) across {scanned} file(s).", file=sys.stderr)
        return 1

    print(f"PASS: 0 findings across {scanned} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
