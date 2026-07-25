"""
内容生成路由
使用统一的 API 响应模型
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Optional
from sqlalchemy.orm import Session

from backend.config.database import get_db
from backend.services.content_service import ContentService
from backend.models.schemas.api_response import ErrorCode
from backend.utils.api_response import success_response, error_response
from backend.core.ai_service import ai_manager
from backend.api.dependencies import get_current_user
from backend.models.database.tables import UserTable

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/content", tags=["内容生成"])

content_service = ContentService()


class GenerateRequest(BaseModel):
    topic: str
    platform: str = "douyin"
    duration: int = 60
    style: str = "professional"


class RewriteRequest(BaseModel):
    transcript: str
    style: str = "简洁"
    target_duration: Optional[int] = None


@router.post("/generate")
async def generate_content(
    req: GenerateRequest,
    db: Session = Depends(get_db),
    current_user: UserTable = Depends(get_current_user),
):
    """
    生成分镜头脚本和文案。
    AI 不可用时如实 503（数据真实性原则：绝不回退模板假数据）。
    """
    if not ai_manager.is_available():
        raise HTTPException(status_code=503, detail="AI服务未配置或不可用")
    try:
        script_data = await ai_manager.generate_content_script(
            topic=req.topic,
            platform=req.platform,
            duration=req.duration,
            style=req.style
        )
        return success_response(
            data=script_data,
            message=f"生成内容成功: {req.topic}"
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"AI生成失败: {e}")
        raise HTTPException(status_code=502, detail=f"AI生成失败: {e}")


@router.post("/rewrite")
async def rewrite_transcript(
    req: RewriteRequest,
    db: Session = Depends(get_db),
    current_user: UserTable = Depends(get_current_user),
):
    """
    改写视频文案。
    AI 不可用时如实 503（数据真实性原则：绝不回退模板假数据）。
    """
    if not ai_manager.is_available():
        raise HTTPException(status_code=503, detail="AI服务未配置或不可用")
    try:
        rewritten = await ai_manager.rewrite_transcript(
            req.transcript,
            req.style,
            req.target_duration or 60
        )
        return success_response(
            data={"original": req.transcript, "rewritten": rewritten},
            message="改写文案成功"
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"AI改写失败: {e}")
        raise HTTPException(status_code=502, detail=f"AI改写失败: {e}")
