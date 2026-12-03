import asyncio
from playwright.async_api import async_playwright

EXTENSION = r"E:\Projects\2\TestTask\Task5\extensions\qwfv-integration-chrome-extension-1.0.0"

async def main():
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir="browser-profile",
            channel="chromium",
            headless=False,
            args=[
                f"--disable-extensions-except={EXTENSION}",
                f"--load-extension={EXTENSION}",
            ],
        )

        page = context.pages[0] if context.pages else await context.new_page()

        await page.goto(
            "https://rupp-onlineshop.de/weinbau.html",
            wait_until="domcontentloaded",
            timeout=60000
        )
        await page.wait_for_timeout(4000)

        print("Страница:", await page.title())
        print("\nНайденные товары:")

        products = page.locator("a.product-item-link")
        count = await products.count()

        for i in range(min(count, 20)):
            item = products.nth(i)
            name = (await item.inner_text()).strip()
            url = await item.get_attribute("href")
            print(f"{i + 1}. {name} | {url}")

        if count == 0:
            print("Стандартные карточки товаров не найдены.")

        await asyncio.to_thread(input, "\nНажми Enter для закрытия браузера...")
        await context.close()

asyncio.run(main())
