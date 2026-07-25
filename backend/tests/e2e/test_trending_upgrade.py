"""
热点搜索升级契约测试（2026-07-22 功能 1 升级）

覆盖：
- TTL 缓存接线：第二次同参数搜索命中缓存（used_cache=True），force_refresh 绕过
- 空结果（利基关键词）：不进 degraded，返回 hint 引导
- 热度诚实语义：新闻源 heat_value 为 None 时排序不崩、响应保留 None
- /trending/export：需认证（401）、中文关键词 RFC 5987 文件名
- /trending/article/content：需认证（401）
- /trending/hot-board：热搜榜端点契约 + 401
"""
from unittest.mock import AsyncMock, MagicMock

import pytest


def _topic(title, source="百度新闻", heat=None, published=None):
    return {
        "title": title,
        "summary": f"{title} 的摘要",
        "source": source,
        "source_url": "https://example.com/x",
        "category": "新闻",
        "heat_value": heat,
        "trend_direction": "same",
        "published_at": published,
        "image_url": "",
        "keywords": "AI",
    }


@pytest.fixture
def mock_scrapers(monkeypatch):
    """打桩爬虫边界（网络 I/O），返回可控结果"""
    from backend.api.trending import trending_service
    api = trending_service.platform_api
    baidu = MagicMock()
    baidu.search = AsyncMock(return_value=[_topic("AI 新闻一")])
    toutiao = MagicMock()
    toutiao.search = AsyncMock(return_value=[_topic("AI 头条一", source="今日头条")])
    monkeypatch.setattr(api, "scrapers", {"baidu": baidu, "toutiao": toutiao})
    return baidu, toutiao


class TestSearchCache:
    def test_second_search_hits_cache(self, client, auth_headers, mock_scrapers):
        baidu, _ = mock_scrapers
        body = {"keyword": "AI", "platforms": ["baidu", "toutiao"], "days": 7}
        r1 = client.post("/api/v1/trending/search", json=body, headers=auth_headers)
        assert r1.status_code == 200
        assert r1.json()["data"]["used_cache"] is False
        assert baidu.search.call_count == 1

        r2 = client.post("/api/v1/trending/search", json=body, headers=auth_headers)
        data = r2.json()["data"]
        assert data["used_cache"] is True
        assert data["cached_at"] is not None
        # 缓存命中，不再调爬虫
        assert baidu.search.call_count == 1

    def test_force_refresh_bypasses_cache(self, client, auth_headers, mock_scrapers):
        baidu, _ = mock_scrapers
        body = {"keyword": "AI", "platforms": ["baidu"], "days": 7}
        client.post("/api/v1/trending/search", json=body, headers=auth_headers)
        r = client.post("/api/v1/trending/search", json={**body, "force_refresh": True}, headers=auth_headers)
        assert r.json()["data"]["used_cache"] is False
        assert baidu.search.call_count == 2


class TestEmptyResultHint:
    def test_niche_keyword_returns_hint_not_degraded(self, client, auth_headers, monkeypatch):
        from backend.api.trending import trending_service
        api = trending_service.platform_api
        baidu = MagicMock()
        baidu.search = AsyncMock(return_value=[])
        monkeypatch.setattr(api, "scrapers", {"baidu": baidu})

        r = client.post("/api/v1/trending/search", json={
            "keyword": "极其冷门的词qqq", "platforms": ["baidu"], "days": 7,
        }, headers=auth_headers)
        data = r.json()["data"]
        assert data["total_count"] == 0
        # 空结果不算平台故障
        assert data["degraded_platforms"] == []
        assert data["freshness"] == "fresh"
        # 如实给引导
        assert data["hint"]


class TestHeatHonesty:
    def test_none_heat_survives_pipeline(self, client, auth_headers, mock_scrapers):
        r = client.post("/api/v1/trending/search", json={
            "keyword": "AI", "platforms": ["baidu"], "days": 7,
        }, headers=auth_headers)
        assert r.status_code == 200
        topics = r.json()["data"]["hot_topics"]
        assert len(topics) == 1
        assert topics[0]["heat_value"] is None


class TestExportSecurity:
    def test_export_unauthenticated_returns_401(self, client):
        r = client.get("/api/v1/trending/export", params={"keyword": "AI"})
        assert r.status_code == 401

    def test_export_chinese_keyword_rfc5987_filename(self, client, auth_headers, monkeypatch):
        from backend.api.trending import trending_service
        api = trending_service.platform_api
        baidu = MagicMock()
        baidu.search = AsyncMock(return_value=[_topic("人工智能新突破")])
        monkeypatch.setattr(api, "scrapers", {"baidu": baidu, "toutiao": MagicMock(search=AsyncMock(return_value=[]))})

        r = client.get("/api/v1/trending/export", params={
            "keyword": "人工智能", "format": "csv",
        }, headers=auth_headers)
        assert r.status_code == 200
        disposition = r.headers.get("content-disposition", "")
        assert "filename*=UTF-8''" in disposition
        assert "%E4%BA%BA%E5%B7%A5%E6%99%BA%E8%83%BD" in disposition  # urlquote("人工智能")

    def test_article_content_unauthenticated_returns_401(self, client):
        r = client.post("/api/v1/trending/article/content", json={
            "url": "https://example.com", "source": "百度新闻",
        })
        assert r.status_code == 401


class TestHotBoard:
    def test_unauthenticated_returns_401(self, client):
        r = client.get("/api/v1/trending/hot-board")
        assert r.status_code == 401

    def test_returns_real_board(self, client, auth_headers, monkeypatch):
        from backend.scrapers.baidu_news import BaiduNewsScraper
        monkeypatch.setattr(
            BaiduNewsScraper, "get_hot_search",
            AsyncMock(return_value=[
                _topic("热搜第一", source="百度热搜", heat=7800000),
                _topic("热搜第二", source="百度热搜", heat=6500000),
            ]),
        )
        r = client.get("/api/v1/trending/hot-board", headers=auth_headers)
        assert r.status_code == 200
        data = r.json()["data"]
        assert data["total_count"] == 2
        assert data["hot_topics"][0]["heat_value"] == 7800000
        assert data["hot_topics"][0]["id"]  # 稳定 id 已注入
        assert data["freshness"] == "fresh"

    def test_board_failure_returns_degraded(self, client, auth_headers, monkeypatch):
        from backend.scrapers.baidu_news import BaiduNewsScraper
        monkeypatch.setattr(BaiduNewsScraper, "get_hot_search", AsyncMock(return_value=[]))
        r = client.get("/api/v1/trending/hot-board", headers=auth_headers)
        data = r.json()["data"]
        assert data["total_count"] == 0
        assert data["freshness"] == "degraded"
        assert data["hint"]
