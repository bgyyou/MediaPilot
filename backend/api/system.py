"""
系统配置路由
"""
from fastapi import APIRouter, Depends, HTTPException, status
from backend.models.schemas.response import APIResponse
from backend.services.auth_service import AuthService
from backend.api.dependencies import get_current_user
from backend.models.database.tables import UserTable

router = APIRouter(prefix="/ai", tags=["系统配置"])

# 初始化服务
auth_service = AuthService()


@router.post("/configure", response_model=APIResponse)
async def configure_ai(
    provider: str,
    api_key: str,
    base_url: str = None,
    model: str = None,
    current_user: UserTable = Depends(get_current_user),
):
    """配置AI服务（仅管理员 —— 该接口会替换全局 AI key，绝不能匿名开放）"""
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="仅管理员可配置 AI 服务",
        )
    result = await auth_service.configure_ai(provider, api_key, base_url, model)
    return APIResponse(
        success=result["success"],
        message=result["message"]
    )
