import uuid

# pyrefly: ignore[missing-import]
from sqlalchemy import Column, DateTime, ForeignKey, JSON, String, Text, Uuid, func
# pyrefly: ignore[missing-import]
from sqlalchemy.orm import relationship

from app.database import Base


class TaskLog(Base):
    __tablename__ = "task_logs"

    id = Column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    task_id = Column(
        Uuid(as_uuid=True),
        ForeignKey("tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    level = Column(String(20), nullable=False, default="INFO")
    message = Column(Text, nullable=False)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())

    task = relationship("Task", back_populates="logs")

    def __repr__(self) -> str:
        return f"<TaskLog(task_id={self.task_id}, level='{self.level}', message='{self.message[:40]}')>"
