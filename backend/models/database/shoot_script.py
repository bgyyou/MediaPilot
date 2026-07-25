"""拍摄脚本数据表"""
from sqlalchemy import Column, String, Text, DateTime, Integer, ForeignKey, Index, func

from .base import Base
from .copywriting import JSONColumn


class ShootScriptTable(Base):
    """拍摄脚本表（替代早期内存 dict 存储，重启不丢）"""
    __tablename__ = "shoot_scripts"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    script_id = Column(String(100), nullable=False, unique=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    topic = Column(String(500), nullable=False)
    title = Column(String(500), nullable=True)
    hooks = Column(JSONColumn, nullable=True)
    shots = Column(JSONColumn, nullable=True)
    call_to_action = Column(Text, nullable=True)
    tags = Column(JSONColumn, nullable=True)
    platform = Column(String(20), nullable=True)
    style = Column(String(20), nullable=True)
    persona = Column(String(500), nullable=True)
    estimated_duration = Column(String(50), nullable=True)
    # C1: 关联热点溯源
    hot_topic_id = Column(String(100), nullable=True)
    hot_topic_title = Column(String(500), nullable=True)
    hot_topic_source = Column(String(50), nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index('idx_shoot_script_user_created', 'user_id', 'created_at'),
    )
