"""Tests for scripts/secret_guard.py ensuring fake keys, paths, and PII are reliably caught."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GUARD_PATH = REPO_ROOT / "scripts" / "secret_guard.py"

_spec = importlib.util.spec_from_file_location("secret_guard", GUARD_PATH)
assert _spec is not None and _spec.loader is not None
secret_guard = importlib.util.module_from_spec(_spec)
sys.modules["secret_guard"] = secret_guard
_spec.loader.exec_module(secret_guard)


def test_secret_guard_catches_synthetic_api_keys() -> None:
    # Construct synthetic keys dynamically so this test file itself stays 100% clean.
    fake_openai = "sk" + "-" + "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    fake_google = "AI" + "za" + "SyDummyTestKey1234567890abcdefghij"
    fake_google_aq = "A" + "Q." + "Ab9_Cd8-Ef7Gh6Ij5Kl4Mn3Op2Qr1St0UvWx"
    fake_gh = "gh" + "p_" + "1234567890abcdefABCDEF1234567890abcd"
    fake_aws = "AK" + "IA" + "IOSFODNN7EXAMPLE"

    sample = "\n".join(
        [
            f"OPENAI={fake_openai}",
            f"GEMINI={fake_google}",
            f"VERTEX_EXPRESS={fake_google_aq}",
            f"GITHUB={fake_gh}",
            f"AWS={fake_aws}",
        ]
    )
    findings = secret_guard.scan_text(sample, file_label="synthetic.env")
    rules = {f.rule for f in findings}
    assert "secret.openai_key" in rules
    assert "secret.google_api_key" in rules
    assert "secret.google_vertex_express_key" in rules
    assert "secret.github_token" in rules
    assert "secret.aws_access_key" in rules


def test_secret_guard_catches_google_aq_key_variants() -> None:
    prefix = "A" + "Q" + "."
    token_body = "ZxCvBnMaSdFgHjKlQwErTyUiOp1234567890_-"
    raw_line = f'Authorization: Bearer "{prefix}{token_body}"'
    findings = secret_guard.scan_text(raw_line, file_label="headers.txt")
    assert any(f.rule == "secret.google_vertex_express_key" for f in findings)


def test_secret_guard_catches_bailian_sk_ws_dotted_keys() -> None:
    prefix = "sk" + "-" + "ws" + "-"
    dotted_body = "v1.AbCdEf123456.GhIjKl789012_MnOpQrSt"
    sample = "\n".join(
        [
            f"CRED={prefix}{dotted_body}",
            f'Authorization: Bearer "{prefix}{dotted_body}"',
        ]
    )
    findings = secret_guard.scan_text(sample, file_label="bailian.txt")
    bailian_hits = [f for f in findings if f.rule == "secret.bailian_ws_key"]
    assert len(bailian_hits) == 2


def test_secret_guard_catches_host_absolute_paths_and_pii() -> None:
    win_path = "C:" + "\\" + "User" + "s" + "\\" + "alice" + "\\" + "project"
    posix_path = "/" + "User" + "s" + "/" + "alice" + "/workspace/"
    mobile = "13" + "800138000"
    email = "founder" + "@" + "privatecorp.cn"

    sample = f"WIN={win_path}\nMAC={posix_path}\nTEL={mobile}\nMAIL={email}\n"
    findings = secret_guard.scan_text(sample, file_label="leaky.md")
    rules = {f.rule for f in findings}
    assert "privacy.host_windows_path" in rules
    assert "privacy.host_posix_path" in rules
    assert "privacy.cn_mobile" in rules
    assert "privacy.personal_email" in rules


def test_secret_guard_allows_safe_placeholders_and_example_env() -> None:
    env_example = REPO_ROOT / ".env.example"
    findings = secret_guard.scan_file(env_example, repo_root=REPO_ROOT)
    assert findings == []


def test_secret_guard_passes_cli_on_clean_temp_file(tmp_path: Path) -> None:
    clean_file = tmp_path / "clean.txt"
    clean_file.write_text("LLM_API_KEY=your_key_here\ncontact@example.com\n", encoding="utf-8")
    assert secret_guard.main([str(clean_file)]) == 0
