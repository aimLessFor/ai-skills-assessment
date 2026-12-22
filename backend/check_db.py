from sqlalchemy import text

from app.core.database import engine

if engine is None:
    raise SystemExit("DATABASE_URL не настроена")

try:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        print("Результат запроса:", result.scalar())
        print("Подключение к PostgreSQL успешно!")

except Exception as error:
    print("Ошибка подключения к базе данных:")
    print(error)

finally:
    engine.dispose()
