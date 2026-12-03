import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        page = await browser.new_page()

        await page.goto(
            "https://rupp-onlineshop.de/checkout/cart/",
            wait_until="domcontentloaded",
            timeout=60000
        )

        await page.wait_for_timeout(3000)

        print("Заголовок:", await page.title())
        print("URL:", page.url)
        print("Текст страницы:")
        print((await page.locator("body").inner_text())[:5000])

        await asyncio.to_thread(input, "\nНажми Enter для закрытия...")
        await browser.close()

asyncio.run(main())
