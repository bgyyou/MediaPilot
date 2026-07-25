"""
视频分析路由
"""
import logging
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from backend.models.schemas.request import VideoFetchRequest, VideoRewriteRequest, VideoTranscriptRequest
from backend.models.schemas.response import APIResponse
from backend.services.video_service import VideoService
from backend.core.ai_service import ai_manager
from backend.api.dependencies import get_current_user
from backend.models.database.tables import UserTable

router = APIRouter(prefix="/video", tags=["视频分析"])

logger = logging.getLogger(__name__)

video_service = VideoService()


@router.post("/fetch", response_model=APIResponse)
async def fetch_video(
    request: VideoFetchRequest,
    current_user: UserTable = Depends(get_current_user),
):
    """获取视频信息"""
    if request.platform.value != "bilibili":
        raise HTTPException(status_code=422, detail="目前暂时支持B站中文视频分析")
    try:
        result = await video_service.fetch_video(
            video_url=request.video_url,
            platform=request.platform.value
        )
        return APIResponse(data=result)
    except RuntimeError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/transcript", response_model=APIResponse)
async def get_video_transcript(
    request: VideoTranscriptRequest,
    current_user: UserTable = Depends(get_current_user),
):
    """获取视频逐字稿"""
    result = await video_service.get_transcript(request.video_id)
    return APIResponse(data=result)


@router.post("/rewrite", response_model=APIResponse)
async def rewrite_video(
    request: VideoRewriteRequest,
    current_user: UserTable = Depends(get_current_user),
):
    """改写视频文案 —— AI 不可用时如实 503，绝不回退示例假数据"""
    if not ai_manager.is_available():
        raise HTTPException(status_code=503, detail="AI服务未配置或不可用")
    try:
        rewritten = await ai_manager.rewrite_transcript(
            request.transcript,
            request.style.value,
            request.target_duration or 60
        )
        return APIResponse(data={"rewritten_text": rewritten})
    except Exception as e:
        logger.error(f"视频文案改写AI失败: {e}")
        raise HTTPException(status_code=502, detail=f"AI改写失败: {e}")


BLANK_PNG = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\xf8\x0f\x00\x00\x01\x00\x01\x00\x00\x00\x00IEND\xaeB`\x82'

# 图片代理白名单：仅允许 B站图床域名（防盗链 referrer 也只对它们有意义）。
# 不加白名单的话该端点等于一个匿名 SSRF 开放代理，可触达内网任意地址。
ALLOWED_IMAGE_HOSTS = (".hdslb.com", ".bilibili.com")


def _is_allowed_image_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return any(host.endswith(suffix) for suffix in ALLOWED_IMAGE_HOSTS)


@router.get("/proxy-image")
async def proxy_image(url: str = Query(..., description="图片URL")):
    """代理图片，解决B站防盗链问题。

    注意：前端通过 <img src> 直接引用，无法携带 Bearer token，
    因此本端点保持匿名，但用域名白名单杜绝 SSRF 滥用。
    """
    import httpx

    if not _is_allowed_image_url(url):
        raise HTTPException(status_code=400, detail="仅允许代理B站图床图片")

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url, headers={'Referer': 'https://www.bilibili.com'})

            if response.status_code == 200:
                return Response(
                    content=response.content,
                    media_type=response.headers.get('content-type', 'image/jpeg'),
                    headers={'Cache-Control': 'public, max-age=86400'}
                )
            else:
                logger.warning(f"下载图片失败: status={response.status_code}")
                return Response(content=BLANK_PNG, media_type='image/png')

    except Exception as e:
        logger.error(f"代理图片失败: {e}")
        return Response(content=BLANK_PNG, media_type='image/png')
