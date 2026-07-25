"""
安全加固契约测试（Phase B）

覆盖此前匿名开放的高危端点：
- POST /api/v1/ai/configure   —— 匿名可替换全局 AI key（🚨）
- GET  /api/v1/media/task/{id} —— 匿名/跨用户可读他人转写任务
- POST /api/v1/content/*      —— 匿名生成 + AI 不可用时回退模板假数据
- POST /api/v1/video/*        —— 匿名 + rewrite 假数据兜底
- POST /api/v1/ai/chat|stream|tutor —— 匿名烧 AI 额度
- GET  /api/v1/video/proxy-image —— 匿名 SSRF 开放代理
- POST /api/v1/media/upload   —— 扩展名白名单 / 大小上限此前未执行
"""
import pytest

from backend.config.settings import settings


# ==================== /ai/configure ====================

class TestAIConfigure:
    def test_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/ai/configure", params={
            "provider": "openai", "api_key": "sk-evil",
        })
        assert resp.status_code == 401

    def test_non_admin_returns_403(self, client, auth_headers):
        resp = client.post("/api/v1/ai/configure", params={
            "provider": "openai", "api_key": "sk-evil",
        }, headers=auth_headers)
        assert resp.status_code == 403


# ==================== /media/task/{task_id} 归属隔离 ====================

class TestMediaTaskOwnership:
    def test_unauthenticated_returns_401(self, client):
        resp = client.get("/api/v1/media/task/whatever")
        assert resp.status_code == 401

    def test_cross_user_returns_404(self, client, auth_headers):
        # 用户 A 上传一个任务
        upload = client.post(
            "/api/v1/media/upload",
            files={"file": ("a.mp3", b"fake-audio-bytes", "audio/mpeg")},
            headers=auth_headers,
        )
        assert upload.status_code == 200, upload.text
        task_id = upload.json()["data"]["task_id"]

        # 用户 B 读不到
        resp_b = client.post("/api/v1/auth/register", json={
            "username": "user_b", "password": "test123456", "email": "b@test.com",
        })
        token_b = resp_b.json()["data"]["token"]
        resp = client.get(
            f"/api/v1/media/task/{task_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert resp.status_code == 404

    def test_owner_can_read(self, client, auth_headers):
        upload = client.post(
            "/api/v1/media/upload",
            files={"file": ("a.mp3", b"fake-audio-bytes", "audio/mpeg")},
            headers=auth_headers,
        )
        task_id = upload.json()["data"]["task_id"]
        resp = client.get(f"/api/v1/media/task/{task_id}", headers=auth_headers)
        assert resp.status_code == 200

    def test_nonexistent_returns_404(self, client, auth_headers):
        resp = client.get("/api/v1/media/task/no-such-task", headers=auth_headers)
        assert resp.status_code == 404


# ==================== 上传校验（扩展名白名单 + 大小上限） ====================

class TestUploadValidation:
    def test_reject_disallowed_extension(self, client, auth_headers):
        resp = client.post(
            "/api/v1/media/upload",
            files={"file": ("evil.exe", b"MZ\x90\x00", "application/octet-stream")},
            headers=auth_headers,
        )
        assert resp.status_code == 400

    def test_reject_empty_file(self, client, auth_headers):
        resp = client.post(
            "/api/v1/media/upload",
            files={"file": ("a.mp3", b"", "audio/mpeg")},
            headers=auth_headers,
        )
        assert resp.status_code == 400

    def test_reject_oversized_file(self, client, auth_headers, monkeypatch):
        # 把上限调到 8 字节，避免真的造 100MB 文件
        monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE", 8)
        resp = client.post(
            "/api/v1/media/upload",
            files={"file": ("big.mp3", b"x" * 64, "audio/mpeg")},
            headers=auth_headers,
        )
        assert resp.status_code == 413

    def test_video_edit_reject_audio_file(self, client, auth_headers):
        resp = client.post(
            "/api/v1/media/video-edit/upload",
            files={"file": ("a.mp3", b"fake-audio", "audio/mpeg")},
            headers=auth_headers,
        )
        assert resp.status_code == 400


# ==================== /content/* 认证 + 假数据清理 ====================

class TestContentSecurity:
    def test_generate_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/content/generate", json={"topic": "测试"})
        assert resp.status_code == 401

    def test_rewrite_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/content/rewrite", json={"transcript": "测试"})
        assert resp.status_code == 401

    def test_generate_ai_unavailable_returns_503_not_mock(self, client, auth_headers, monkeypatch):
        """AI 不可用必须如实 503，绝不回退"你知道X的秘密吗"模板假数据"""
        from backend.api import content as _content_mod
        monkeypatch.setattr(_content_mod.ai_manager, "is_available", lambda: False)
        resp = client.post("/api/v1/content/generate", json={"topic": "测试"}, headers=auth_headers)
        assert resp.status_code == 503
        assert "你知道" not in resp.text


# ==================== /video/* 认证 + 假数据清理 ====================

class TestVideoSecurity:
    def test_fetch_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/video/fetch", json={
            "video_url": "https://www.bilibili.com/video/BV1xx", "platform": "bilibili",
        })
        assert resp.status_code == 401

    def test_transcript_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/video/transcript", json={"video_id": "BV1xx"})
        assert resp.status_code == 401

    def test_rewrite_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/video/rewrite", json={
            "transcript": "测试", "style": "professional",
        })
        assert resp.status_code == 401

    def test_rewrite_ai_unavailable_returns_503_not_mock(self, client, auth_headers, monkeypatch):
        from backend.api import video as _video_mod
        monkeypatch.setattr(_video_mod.ai_manager, "is_available", lambda: False)
        resp = client.post("/api/v1/video/rewrite", json={
            "transcript": "测试", "style": "professional",
        }, headers=auth_headers)
        assert resp.status_code == 503
        assert "示例改写" not in resp.text


# ==================== /ai/chat /ai/stream /ai/tutor 认证 ====================

class TestAIChatSecurity:
    def test_chat_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/ai/chat", json={"messages": [{"role": "user", "content": "hi"}]})
        assert resp.status_code == 401

    def test_stream_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/ai/stream", json={"messages": [{"role": "user", "content": "hi"}]})
        assert resp.status_code == 401

    def test_tutor_unauthenticated_returns_401(self, client):
        resp = client.post("/api/v1/ai/tutor", json={"query": "怎么用"})
        assert resp.status_code == 401

    def test_tutor_faqs_unauthenticated_returns_401(self, client):
        resp = client.get("/api/v1/ai/tutor/faqs")
        assert resp.status_code == 401


# ==================== 应用启动（lifespan） ====================

class TestLifespan:
    def test_app_starts_and_health_ok(self):
        """以 context manager 启动 TestClient 触发 lifespan（startup/shutdown 全流程）。
        防空转：_startup 里的 UnboundLocalError / 初始化崩溃只有这条路能覆盖到。"""
        from fastapi.testclient import TestClient
        from backend.main import app
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.get("/health")
            assert r.status_code == 200
            body = r.json()
            assert body["status"] in ("healthy", "degraded")
            assert body["services"]["database"] == "connected"


# ==================== proxy-image SSRF 白名单 ====================

class TestProxyImageSSRF:
    def test_internal_metadata_url_rejected(self, client):
        resp = client.get("/api/v1/video/proxy-image", params={
            "url": "http://169.254.169.254/latest/meta-data/",
        })
        assert resp.status_code == 400

    def test_localhost_rejected(self, client):
        resp = client.get("/api/v1/video/proxy-image", params={
            "url": "http://localhost:8000/api/v1/auth/login",
        })
        assert resp.status_code == 400

    def test_file_scheme_rejected(self, client):
        resp = client.get("/api/v1/video/proxy-image", params={
            "url": "file:///etc/passwd",
        })
        assert resp.status_code == 400

    def test_whitelist_check_unit(self):
        from backend.api.video import _is_allowed_image_url
        assert _is_allowed_image_url("https://i0.hdslb.com/bfs/archive/abc.jpg")
        assert _is_allowed_image_url("https://www.bilibili.com/x/cover.jpg")
        assert not _is_allowed_image_url("https://hdslb.com.evil.com/x.jpg")
        assert not _is_allowed_image_url("https://evil-hdslb.com.evil.io/x.jpg")
        assert not _is_allowed_image_url("javascript:alert(1)")
        assert not _is_allowed_image_url("not-a-url")


# ==================== 文件服务端点 flexible 认证（?token= 查询参数） ====================

class TestFlexibleTokenAuth:
    """<video>/<audio> 标签无法带 Bearer，文件端点允许 ?token= 传 JWT"""

    def test_query_token_accepted_on_preview(self, client, auth_headers, registered_user):
        token = registered_user["token"]
        # 任务不存在也应走到 404 而不是 401 —— 证明查询参数认证已生效
        r = client.get(f"/api/v1/media/video-edit/ghost-task/preview?token={token}")
        assert r.status_code == 404

    def test_query_token_invalid_returns_401(self, client):
        r = client.get("/api/v1/media/video-edit/ghost/preview?token=bad-token")
        assert r.status_code == 401

    def test_no_token_returns_401(self, client):
        r = client.get("/api/v1/media/video-edit/ghost/preview")
        assert r.status_code == 401

    def test_query_token_segment_audio(self, client, registered_user):
        token = registered_user["token"]
        r = client.get(f"/api/v1/media/video-edit/ghost/segment-audio?start=0&end=5&token={token}")
        assert r.status_code == 404

    def test_bearer_still_works_on_file_endpoints(self, client, auth_headers):
        r = client.get("/api/v1/media/video-edit/ghost/preview", headers=auth_headers)
        assert r.status_code == 404
