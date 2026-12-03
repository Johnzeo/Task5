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
        SELECT DISTINCT ON (c."Name")
            c."Id",
            c."Name",
            c."Website",
            c."Postcode",
            c."City",
            c."Street",
            c."HouseNo"
        FROM companies c
        WHERE c."Status" = 0
          AND c."Website" IS NOT NULL
          AND c."Postcode" IS NOT NULL
          AND c."City" IS NOT NULL
          AND c."Street" IS NOT NULL
          AND c."HouseNo" IS NOT NULL
          AND NOT EXISTS (
              SELECT 1
              FROM videos v
              WHERE v."CompanyName" = c."Name"
          )
        ORDER BY c."Name", c."Id"
    """)

    companies = cursor.fetchall()

connection.close()

print(f"Компаний для обработки: {len(companies)}")

for company in companies:
    print("-" * 50)
    print(f"ID: {company[0]}")
    print(f"Название: {company[1]}")
    print(f"Сайт: {company[2]}")
    print(f"Адрес: {company[3]}, {company[4]}, {company[5]} {company[6]}")
