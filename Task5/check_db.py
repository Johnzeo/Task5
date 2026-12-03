from dotenv import load_dotenv
import os
import psycopg2

load_dotenv(encoding="utf-8-sig")

try:
    connection = psycopg2.connect(
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        connect_timeout=5,
    )

    with connection:
        with connection.cursor() as cursor:
            cursor.execute('SELECT COUNT(*) FROM companies')
            companies_count = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM videos')
            videos_count = cursor.fetchone()[0]

    connection.close()

    print("Подключение к PostgreSQL успешно!")
    print(f"Компаний в базе: {companies_count}")
    print(f"Записей с видео: {videos_count}")

except Exception as error:
    print("Ошибка подключения к PostgreSQL:")
    print(error)
