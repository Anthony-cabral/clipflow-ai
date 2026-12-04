from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, BigInteger, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings


PROCESSING_STATES = ("validating", "analyzing", "rendering", "saving")
ACTIVE_STATES = ("uploading", "queued", *PROCESSING_STATES)


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    title: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(24), index=True)
    start: Mapped[float] = mapped_column(Float)
    duration: Mapped[int] = mapped_column(Integer)
    aspect: Mapped[str] = mapped_column(String(5))
    resolution: Mapped[int] = mapped_column(Integer)
    template: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(10), default="manual")
    max_clips: Mapped[int] = mapped_column(Integer, default=3)
    min_score: Mapped[int] = mapped_column(Integer, default=55)
    clips: Mapped[list[dict]] = mapped_column(JSON, default=list)
    story_day: Mapped[str | None] = mapped_column(String(10), index=True, unique=True)
    story_source: Mapped[str | None] = mapped_column(String(300))
    input_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    output_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def input_key(self):
        return f"inputs/{self.id}.mp4"

    @property
    def output_key(self):
        return f"clips/{self.id}.mp4"

    def clip_key(self, number):
        return f"clips/{self.id}/{number}.mp4"


engine = create_engine(settings().sqlalchemy_url, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
