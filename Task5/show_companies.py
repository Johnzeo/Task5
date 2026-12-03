from dotenv import load_dotenv
import os
import psycopg2

load_dotenv(encoding="utf-8-sig")

connection = psycopg2.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
)

with connection.cursor() as cursor:
    cursor.execute("""
        SELECT
            c."Id",
            c."Name",
            c."Website",
            c."Status",
            c."Postcode",
            c."City",
            c."Street",
            c."HouseNo",
            EXISTS (
                SELECT 1
                FROM videos v
                WHERE v."CompanyName" = c."Name"
            ) AS has_video
        FROM companies c
        ORDER BY c."Name"
    """)

    for row in cursor.fetchall():
        print("-" * 60)
        print(f"ID: {row[0]}")
        print(f"Компания: {row[1]}")
        print(f"Сайт: {row[2]}")
        print(f"Статус: {row[3]}")
        print(f"Индекс: {row[4]}")
        print(f"Город: {row[5]}")
        print(f"Улица: {row[6]}")
        print(f"Дом: {row[7]}")
        print(f"Видео загружено: {'Да' if row[8] else 'Нет'}")

connection.close()
