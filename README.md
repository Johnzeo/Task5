# TestTask

## 1. Настройка

Создайте файл `.env` в корневой папке проекта и добавьте настройки:

```env
POSTGRES_DB=videos
POSTGRES_USER=video_user
POSTGRES_PASSWORD=your_password

DB_HOST=db
DB_PORT=5432
DB_NAME=videos
DB_USER=video_user
DB_PASSWORD=your_password

DEEPSEEK_API_KEY=your_deepseek_api_key
```

Укажите свой API-ключ DeepSeek вместо `your_deepseek_api_key`.

## 2. Запуск проекта

Откройте консоль в корневой папке проекта и выполните:

```powershell
docker compose up -d --build
```

Swagger: http://localhost:8000/swagger/index.html

## 3. Обработка компаний

Для просмотра доступных параметров выполните:

```powershell
docker compose run --rm enrichment --help
```

Для обработки компаний:

```powershell
docker compose run --rm enrichment
```

Для обработки конкретной компании:

```powershell
docker compose run --rm enrichment --company "Barolo & Champagne"
```

## 4. Task5 — запись видео

Перейдите в папку Task5:

```powershell
cd Task5
```

Создайте виртуальное окружение и установите зависимости:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
```

Укажите настройки в файле `Task5/.env`:

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=videos
DB_USER=video_user
DB_PASSWORD=your_password
VIDEO_API_URL=http://localhost:8000
DEEPSEEK_API_KEY=your_deepseek_api_key
```

Запустите автоматизацию:

```powershell
python .\capture_address_video.py
```

Для обработки конкретной компании выполните:

```powershell
python .\capture_address_video.py --company "SAMENFEST Patrick Bilharz"
```

Для просмотра всех параметров:

```powershell
python .\capture_address_video.py --help
```

Также можно запустить автоматизацию через:

```powershell
.\run_task5.ps1
```

## 5. Проверка базы данных

Для подключения к PostgreSQL выполните:

```powershell
docker compose exec db psql -U video_user -d videos
```

Для просмотра записей:

```sql
SELECT * FROM videos ORDER BY 1 DESC;
```

## 6. Остановка проекта

Для остановки контейнеров:

```powershell
docker compose down
```

Для остановки с удалением базы данных и загруженных файлов:

```powershell
docker compose down -v
```
