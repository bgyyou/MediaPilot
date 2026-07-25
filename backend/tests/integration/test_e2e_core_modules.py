"""
E2E 测试 — 核心模块契约
热点搜索 / 文案生成 / 视频分析 / 日历事件 / 系统端点
验证接口可用性和响应格式

> 历史备注：旧版包含"对标账号、数据分析"两个模块。
> 对标账号 2026-07-09 全栈下线（路由/service/repo/domain/测试/前端样式 全部删除）。
> 数据分析已更名为 Analytics（dashboard + health），独立测试见 test_analytics_flow.py。
"""
from unittest.mock import AsyncMock, patch


class TestTrendingModule:
    """热点搜索模块"""

    def test_search(self, client, auth_headers):
        resp = client.post("/api/v1/trending/search", json={
            "keyword": "AI",
            "platforms": ["baidu", "toutiao"],  # v4 精简：下线的 4 源不在搜索里
            "days": 7
        }, headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert "data" in body

    def test_search_without_auth(self, client, monkeypatch):
        """未认证访问应 401（需临时关闭测试环境的 DEV_MODE）"""
        from backend.config.settings import settings
        monkeypatch.setattr(settings, "DEV_MODE", False)
        resp = client.post("/api/v1/trending/search", json={
            "keyword": "AI",
            "platforms": ["baidu", "toutiao"],
            "days": 7
        })
        assert resp.status_code == 401

    def test_platforms_list(self, client):
        resp = client.get("/api/v1/trending/platforms")
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True

    def test_health(self, client):
        resp = client.get("/api/v1/trending/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True


class TestContentModule:
    """脚本生成模块（Phase B 起：需认证，AI 不可用如实 503）"""

    def test_generate_with_ai_mock(self, client, auth_headers):
        """使用 mock AI 生成脚本"""
        mock_script = {
            "script": [
                {"scene": 1, "duration": "0:00-0:05", "visual": "开场", "audio": "测试", "notes": "吸引"},
            ],
            "copywriting": {
                "title": "测试",
                "hooks": ["钩子1"],
                "call_to_action": "行动号召",
                "tags": ["测试"],
            }
        }
        with patch("backend.api.content.ai_manager") as mock_ai:
            mock_ai.is_available.return_value = True
            mock_ai.generate_content_script = AsyncMock(return_value=mock_script)

            resp = client.post("/api/v1/content/generate", json={
                "topic": "Python入门",
                "platform": "douyin",
                "duration": 60,
                "style": "professional"
            }, headers=auth_headers)
            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True
            data = body["data"]
            assert "script" in data
            assert "copywriting" in data

    def test_generate_ai_unavailable_returns_503(self, client, auth_headers):
        """AI 不可用时如实 503（数据真实性原则：不再回退模板假数据）"""
        with patch("backend.api.content.ai_manager") as mock_ai:
            mock_ai.is_available.return_value = False

            resp = client.post("/api/v1/content/generate", json={
                "topic": "测试主题"
            }, headers=auth_headers)
            assert resp.status_code == 503

    def test_rewrite(self, client, auth_headers):
        with patch("backend.api.content.ai_manager") as mock_ai:
            mock_ai.is_available.return_value = True
            mock_ai.rewrite_transcript = AsyncMock(return_value="改写后的文案")

            resp = client.post("/api/v1/content/rewrite", json={
                "transcript": "这是一段测试文案用于改写验证",
                "style": "简洁"
            }, headers=auth_headers)
            assert resp.status_code == 200
            body = resp.json()
            assert body["success"] is True


class TestVideoModule:
    """视频分析模块（Phase B 起：需认证）"""

    def test_fetch_video(self, client, auth_headers):
        resp = client.post("/api/v1/video/fetch", json={
            "url": "https://www.douyin.com/video/test"
        }, headers=auth_headers)
        assert resp.status_code in [200, 400, 422]

    def test_transcript(self, client, auth_headers):
        resp = client.post("/api/v1/video/transcript", json={
            "url": "https://www.douyin.com/video/test"
        }, headers=auth_headers)
        assert resp.status_code in [200, 400, 422]


class TestCalendarModule:
    """日历管理模块（需要认证）"""

    def test_create_event(self, client, auth_headers):
        resp = client.post("/api/v1/calendar/events", json={
            "title": "测试事件",
            "content": "测试内容",
            "scheduled_date": "2026-05-01",
            "platform": "douyin"
        }, headers=auth_headers)
        assert resp.status_code == 201
        body = resp.json()
        assert body["success"] is True
        assert body["data"]["title"] == "测试事件"

    def test_list_events(self, client, auth_headers):
        # 先创建
        client.post("/api/v1/calendar/events", json={
            "title": "测试事件",
            "content": "测试内容",
            "scheduled_date": "2026-05-01",
            "platform": "douyin"
        }, headers=auth_headers)
        # 再查询
        resp = client.get("/api/v1/calendar/events", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        # paginated_response 格式有 data + meta
        assert "data" in body

    def test_unauthorized_access(self, client):
        resp = client.get("/api/v1/calendar/events")
        assert resp.status_code == 401


class TestSystemEndpoints:
    """系统端点"""

    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_root(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
