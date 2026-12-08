from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

from paths import DB_FILE
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_FILE}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def _enable_foreign_keys(dbapi_conn, _connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


event.listen(engine, "connect", _enable_foreign_keys)


def run_migrations():
    """
    Idempotent lightweight migrations for SQLite.

    Base.metadata.create_all() creates missing TABLES but never ALTERs existing
    ones, so columns added to the ORM models after a table already exists must be
    backfilled here. Safe to run on every startup — each ALTER only fires when the
    column is absent. Call this AFTER create_all() so the tables are guaranteed to
    exist (a fresh DB already gets the new columns and skips every ALTER).
    """
    migrations = [
        ("detections", "is_confirmed",      "ALTER TABLE detections ADD COLUMN is_confirmed BOOLEAN DEFAULT 0"),
        ("batches",    "confidence_threshold", "ALTER TABLE batches ADD COLUMN confidence_threshold FLOAT DEFAULT 0.7"),
        ("batches",    "epg_factor",         "ALTER TABLE batches ADD COLUMN epg_factor FLOAT DEFAULT 24"),
        ("batches",    "elapsed_seconds",    "ALTER TABLE batches ADD COLUMN elapsed_seconds FLOAT"),
        ("batches",    "overlap_pairs",      "ALTER TABLE batches ADD COLUMN overlap_pairs INTEGER"),
        ("batches",    "duplicates_found",   "ALTER TABLE batches ADD COLUMN duplicates_found INTEGER"),
        ("detections", "is_duplicate",       "ALTER TABLE detections ADD COLUMN is_duplicate BOOLEAN DEFAULT 0"),
        ("detections", "duplicate_of_id",    "ALTER TABLE detections ADD COLUMN duplicate_of_id INTEGER"),
        ("detections", "keep_override",      "ALTER TABLE detections ADD COLUMN keep_override BOOLEAN DEFAULT 0"),
        ("detections", "ascaris_conf",       "ALTER TABLE detections ADD COLUMN ascaris_conf FLOAT"),
        ("detections", "egg_type",           "ALTER TABLE detections ADD COLUMN egg_type VARCHAR DEFAULT 'hookworm'"),
        ("detections", "rival_conf",         "ALTER TABLE detections ADD COLUMN rival_conf FLOAT"),
        ("detections", "conf_960",           "ALTER TABLE detections ADD COLUMN conf_960 FLOAT"),
        ("image_overlaps", "match_points",   "ALTER TABLE image_overlaps ADD COLUMN match_points TEXT"),
        ("image_overlaps", "status",         "ALTER TABLE image_overlaps ADD COLUMN status VARCHAR DEFAULT 'auto'"),
        ("batches",    "photos_deleted",     "ALTER TABLE batches ADD COLUMN photos_deleted BOOLEAN DEFAULT 0"),
        ("images",     "inference_failed",   "ALTER TABLE images ADD COLUMN inference_failed BOOLEAN DEFAULT 0"),
        # Photos from before this column were all processed already (or never will be)
        ("images",     "inference_done",     "ALTER TABLE images ADD COLUMN inference_done BOOLEAN DEFAULT 1"),
    ]
    with engine.begin() as conn:
        for table, column, ddl in migrations:
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}
            if column not in existing:
                conn.exec_driver_sql(ddl)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
