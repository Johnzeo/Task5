import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

EXTENSION_PATH = Path(
    r"E:\Projects\2\TestTask\Task5\extensions\qwfv-integration-chrome-extension-1.0.0"
)

async def main():
    if not (EXTENSION_PATH / "manifest.json").exists():
        raise FileNotFoundError("Не найден manifest.json расширения")

    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir="browser-profile",
            channel="chromium",
            headless=False,
            args=[
                f"--disable-extensions-except={EXTENSION_PATH}",
                f"--load-extension={EXTENSION_PATH}",
            ],
        )

        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://example.com")

        print("Chromium запущен.")
        print("Проверь, что браузер открылся и расширение QWFV загружено.")
        print("Для завершения нажми Enter в этом окне PowerShell.")

        await asyncio.to_thread(input)
        await context.close()

if __name__ == "__main__":
    asyncio.run(main())
