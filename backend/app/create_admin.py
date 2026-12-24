"""Provision an administrator from the local console only."""
import os
from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError

from app.accounts import Account, create_account
from app.core.database import SessionLocal, engine
from app.models import UserRole


def main():
    demo = os.environ.pop("SKILLAI_LOCAL_ADMIN_PASSWORD", None)
    if demo:
        if not engine or (engine.url.host, engine.url.port, engine.url.database) != ("127.0.0.1", 55433, "skillai_sbr"):
            raise SystemExit("Нужна локальная демобаза")
        email, name, password = "skillai.admin.demo@example.com", "Администратор демо", demo
    else:
        email = input("Email администратора: ")
        name = input("Имя: ")
        password = getpass("Пароль: ")
        if password != getpass("Повторите пароль: "):
            raise SystemExit("Пароли не совпадают")
    try:
        account = Account(email=email, full_name=name, password=password)
        with SessionLocal() as db:
            create_account(db, account, UserRole.ADMIN)
    except ValidationError:
        raise SystemExit("Проверьте email, имя и пароль (8–128 символов ASCII)") from None
    except HTTPException as error:
        raise SystemExit(error.detail) from None
    print("Администратор создан")


if __name__ == "__main__":
    main()
