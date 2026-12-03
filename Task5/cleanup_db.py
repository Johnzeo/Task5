from dotenv import load_dotenv
import os
import psycopg2

load_dotenv(encoding="utf-8-sig")

deletions = [
    (
        "7413731b-5132-466d-bad3-b9d6ca1da2ab",
        "Test Company GmbH",
        "https://nutrimmun.de",
    ),
    (
        "c33d521a-31b4-40d1-999d-996d46ae2dbc",
        "Test Company GmbH",
        "https://nutrimmun.deRupp Onlineshop",
    ),
]

connection = psycopg2.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
)

try:
    with connection:
        with connection.cursor() as cursor:
            for company_id, expected_name, expected_website in deletions:
                cursor.execute(
                    'SELECT "Name", "Website" FROM companies WHERE "Id" = %s',
                    (company_id,),
                )
                row = cursor.fetchone()

                if row != (expected_name, expected_website):
                    raise RuntimeError(
                        f"Проверка не пройдена для ID {company_id}: {row}"
                    )

            for company_id, _, _ in deletions:
                cursor.execute(
                    'DELETE FROM companies WHERE "Id" = %s',
                    (company_id,),
                )

                if cursor.rowcount != 1:
                    raise RuntimeError(
                        f"Удалено неожиданное количество строк для {company_id}"
                    )

    print("Очистка успешно завершена.")
    print("Удалено записей: 2")
    print("Таблица videos не изменялась.")

except Exception as error:
    print("Ошибка. Изменения отменены.")
    print(error)

finally:
    connection.close()
