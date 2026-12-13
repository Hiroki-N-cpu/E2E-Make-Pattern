"""SQLite / SQLAlchemy database and artifact storage layer."""

from datetime import datetime, timezone
import os
from pathlib import Path
import threading
from typing import Dict, List, Optional, Tuple

from sqlalchemy import DateTime, Engine, ForeignKey, Integer, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

WORKSPACE_ROOT = Path(__file__).resolve().parent
ARTIFACTS_DIR = WORKSPACE_ROOT / "artifacts"


def _build_default_db_url() -> str:
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        return env_url
    return f"sqlite:///{(WORKSPACE_ROOT / 'runs.db').as_posix()}"


DEFAULT_DB_URL = _build_default_db_url()


def resolve_db_url(database_url: Optional[str] = None) -> str:
    """Resolve explicit URL, environment DATABASE_URL, or default local SQLite file."""
    return database_url or os.environ.get("DATABASE_URL") or DEFAULT_DB_URL


def utc_now() -> datetime:
    """Return naive UTC datetime for consistent SQLite/SQLAlchemy storage and diffs."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class TestRun(Base):
    """Execution record for a single scenario run (CLI, Web UI, or imported)."""

    __tablename__ = "test_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, default="cli")
    filter_summary: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    cases: Mapped[List["CaseResult"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="CaseResult.case_index",
    )


class CaseResult(Base):
    """Per-test-case execution result belonging to a TestRun."""

    __tablename__ = "case_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("test_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_index: Mapped[int] = mapped_column(Integer, nullable=False)
    case_id: Mapped[str] = mapped_column(String(512), nullable=False)
    loop_label: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    params_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    expectations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    steps_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    failed_step: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    failed_action: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    screenshot_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    run: Mapped["TestRun"] = relationship(back_populates="cases")


_CACHE_LOCK = threading.Lock()
_ENGINE_CACHE: Dict[str, Engine] = {}
_SESSION_FACTORY_CACHE: Dict[str, sessionmaker] = {}


def _configure_sqlite_pragma(dbapi_conn, _connection_record) -> None:
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


def create_db_engine(database_url: Optional[str] = None) -> Engine:
    """Create a SQLAlchemy Engine with SQLite WAL/FK pragmas when using SQLite."""
    url = resolve_db_url(database_url)
    kwargs: Dict[str, object] = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_pragma)
    return engine


def get_session_factory(database_url: Optional[str] = None) -> sessionmaker:
    """Return a cached sessionmaker bound to the engine for the given DB URL."""
    url = resolve_db_url(database_url)
    with _CACHE_LOCK:
        factory = _SESSION_FACTORY_CACHE.get(url)
        if factory is None:
            engine = _ENGINE_CACHE.get(url)
            if engine is None:
                engine = create_db_engine(url)
                _ENGINE_CACHE[url] = engine
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)
            _SESSION_FACTORY_CACHE[url] = factory
        return factory


def init_db(database_url: Optional[str] = None) -> Tuple[Engine, sessionmaker]:
    """Ensure tables exist for the given DB URL and return (engine, sessionmaker)."""
    url = resolve_db_url(database_url)
    factory = get_session_factory(url)
    with _CACHE_LOCK:
        engine = _ENGINE_CACHE[url]
    Base.metadata.create_all(engine)
    return engine, factory


def save_screenshot_bytes(
    run_id: int,
    case_index: int,
    png_bytes: bytes,
    artifacts_dir: Optional[Path] = None,
) -> str:
    """Save failure screenshot PNG under artifacts/run_<id>/ and return POSIX relative path."""
    base_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR
    run_dir = base_dir / f"run_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)
    filename = f"case_{case_index}_fail.png"
    target = run_dir / filename
    target.write_bytes(png_bytes)
    return f"run_{run_id}/{filename}"


def get_run_log_path(run_id: int, artifacts_dir: Optional[Path] = None) -> Path:
    """Return the path to the subprocess runner log for the given run ID."""
    base_dir = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR
    run_dir = base_dir / f"run_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir / "runner.log"
