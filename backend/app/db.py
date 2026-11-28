from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import STORAGE_DIR

STORAGE_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = STORAGE_DIR / "shopfilm.db"

engine = create_engine(
    f"sqlite:///{DB_PATH.as_posix()}",
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=10000")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


_SQL_TYPES = {"JSON": "TEXT", "BOOLEAN": "BOOLEAN", "INTEGER": "INTEGER", "FLOAT": "FLOAT", "DATETIME": "DATETIME"}


def ensure_columns() -> None:
    """Lightweight forward migration: add columns that exist on models but not in the SQLite file."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                typ = _SQL_TYPES.get(col.type.__class__.__name__.upper(), "TEXT")
                default = ""
                arg = getattr(col.default, "arg", None)
                if isinstance(arg, (int, float)) and not isinstance(arg, bool):
                    default = f" DEFAULT {arg}"
                elif isinstance(arg, bool):
                    default = f" DEFAULT {int(arg)}"
                elif isinstance(arg, str):
                    default = " DEFAULT '" + arg.replace("'", "''") + "'"
                elif callable(arg) and typ == "TEXT" and col.type.__class__.__name__ == "JSON":
                    default = " DEFAULT '[]'" if "list" in getattr(arg, "__name__", "") or "list" in repr(arg) else " DEFAULT '{}'"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {typ}{default}'))
