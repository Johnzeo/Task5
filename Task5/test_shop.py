import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir="browser-profile",
            channel="chromium",
            headless=False,
            args=[
                r"--disable-extensions-except=E:\Projects\2\TestTask\Task5\extensions\qwfv-integration-chrome-extension-1.0.0",
                r"--load-extension=E:\Projects\2\TestTask\Task5\extensions\qwfv-integration-chrome-extension-1.0.0",
            ],
        )

        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://rupp-onlineshop.de", wait_until="domcontentloaded")

        print("Сайт открыт:", page.url)
        print("Проверь, загрузился ли магазин.")
        await asyncio.to_thread(input, "Нажми Enter для закрытия браузера...")

        await context.close()

asyncio.run(main())
