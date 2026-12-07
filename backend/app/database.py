"""SQLite database engine, session factory, and initialization."""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings

settings = get_settings()
db_url = settings.resolved_database_url

engine = create_engine(
    db_url,
    connect_args={"check_same_thread": False} if db_url.startswith("sqlite") else {},
    echo=False,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    if db_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all SQLite tables and apply lightweight column migrations."""
    from sqlalchemy import text
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    if db_url.startswith("sqlite"):
        with engine.begin() as conn:
            p_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(projects)")).fetchall()}
            if "aspect_ratio" not in p_cols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN aspect_ratio VARCHAR(16) NOT NULL DEFAULT '9:16'"))
            if "content_type" not in p_cols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN content_type VARCHAR(32) NOT NULL DEFAULT 'podcast'"))

            c_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(clips)")).fetchall()}
            if "aspect_ratio" not in c_cols:
                conn.execute(text("ALTER TABLE clips ADD COLUMN aspect_ratio VARCHAR(16) NOT NULL DEFAULT '9:16'"))
            if "layout_mode" not in c_cols:
                conn.execute(text("ALTER TABLE clips ADD COLUMN layout_mode VARCHAR(32) NOT NULL DEFAULT 'auto'"))
            if "facecam_corner" not in c_cols:
                conn.execute(text("ALTER TABLE clips ADD COLUMN facecam_corner VARCHAR(24) NOT NULL DEFAULT 'top-right'"))

            camp_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(campaigns)")).fetchall()}
            camp_migrations = {
                "brand_guidelines": "TEXT",
                "target_platforms_json": "JSON DEFAULT '[\"YouTube Shorts\",\"TikTok\",\"Reels\"]'",
                "payout_rules": "VARCHAR(512)",
                "brief_path": "VARCHAR(1024)",
                "default_content_type": "VARCHAR(32) NOT NULL DEFAULT 'podcast'",
                "default_aspect_ratio": "VARCHAR(16) NOT NULL DEFAULT '9:16'",
                "default_split_retention": "BOOLEAN NOT NULL DEFAULT 0",
                "default_style_pack_id": "INTEGER",
            }
            for col, ddl in camp_migrations.items():
                if col not in camp_cols:
                    conn.execute(text(f"ALTER TABLE campaigns ADD COLUMN {col} {ddl}"))

            w_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(watchlists)")).fetchall()}
            w_migrations = {
                "source_type": "VARCHAR(32) NOT NULL DEFAULT 'channel'",
                "content_type": "VARCHAR(32) NOT NULL DEFAULT 'podcast'",
                "aspect_ratio": "VARCHAR(16) NOT NULL DEFAULT '9:16'",
                "split_retention": "BOOLEAN NOT NULL DEFAULT 0",
            }
            for col, ddl in w_migrations.items():
                if col not in w_cols:
                    conn.execute(text(f"ALTER TABLE watchlists ADD COLUMN {col} {ddl}"))

            j_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(jobs)")).fetchall()}
            j_migrations = {
                "current_stage": "VARCHAR(64) NOT NULL DEFAULT 'queued'",
                "stage_detail": "VARCHAR(512)",
                "logs_json": "JSON",
            }
            for col, ddl in j_migrations.items():
                if col not in j_cols:
                    conn.execute(text(f"ALTER TABLE jobs ADD COLUMN {col} {ddl}"))
