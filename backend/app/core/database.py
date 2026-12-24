
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import create_engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[3]

if "DATABASE_URL" not in os.environ:
    load_dotenv(PROJECT_ROOT / ".env", override=False, interpolate=False)

DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL and os.getenv("SKILLAI_LOCAL_DB_PORT") and "TEST_DATABASE_URL" not in os.environ:
    url = make_url(DATABASE_URL)
    if url.host not in ("localhost", "127.0.0.1", "::1") or url.database != "skillai":
        raise RuntimeError("Настройка локального порта доступна только для локальной базы skillai")
    DATABASE_URL = url.set(host="127.0.0.1", port=int(os.environ["SKILLAI_LOCAL_DB_PORT"]),
                           username=os.getenv("SKILLAI_LOCAL_DB_USER") or url.username).render_as_string(hide_password=False)

engine = create_engine(
    DATABASE_URL,
    connect_args={"connect_timeout": 5} if DATABASE_URL.startswith("postgresql") else {},
    echo=False,
    hide_parameters=True,
) if DATABASE_URL else None

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)

class Base(DeclarativeBase):
    pass


def get_db():
    if engine is None:
        raise HTTPException(503, "База данных не настроена")
    with SessionLocal() as session:
        try:
            yield session
        except OperationalError:
            raise HTTPException(503, "База данных временно недоступна") from None
