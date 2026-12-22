
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[3]

if "DATABASE_URL" not in os.environ:
    load_dotenv(PROJECT_ROOT / ".env", override=False, interpolate=False)

DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(
    DATABASE_URL,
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
        yield session
