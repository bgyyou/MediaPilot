"""拍摄脚本数据访问层"""
import logging
from typing import Optional

from sqlalchemy.orm import Session

from backend.models.database.shoot_script import ShootScriptTable

logger = logging.getLogger(__name__)


class ShootScriptRepository:
    """拍摄脚本持久化（所有 DB 访问收口在此，服务层不直接碰 ORM）"""

    def __init__(self, db: Session):
        self.db = db

    def create(self, script_id: str, user_id: int, **fields) -> ShootScriptTable:
        row = ShootScriptTable(script_id=script_id, user_id=user_id, **fields)
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get_by_script_id(self, script_id: str) -> Optional[ShootScriptTable]:
        return self.db.query(ShootScriptTable).filter(
            ShootScriptTable.script_id == script_id
        ).first()

    def get_owned(self, script_id: str, user_id: int) -> Optional[ShootScriptTable]:
        """按归属取脚本；不存在或非本人返回 None（调用方统一映射 404，防枚举）"""
        return self.db.query(ShootScriptTable).filter(
            ShootScriptTable.script_id == script_id,
            ShootScriptTable.user_id == user_id,
        ).first()

    def update(self, row: ShootScriptTable, **fields) -> ShootScriptTable:
        for key, value in fields.items():
            if hasattr(row, key):
                setattr(row, key, value)
        self.db.commit()
        self.db.refresh(row)
        return row
