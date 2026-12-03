import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        page = await browser.new_page()

        await page.goto(
            "https://rupp-onlineshop.de",
            wait_until="domcontentloaded",
            timeout=60000
        )

        await page.wait_for_timeout(5000)

        print("\nЗАГОЛОВОК:", await page.title())
        print("URL:", page.url)

        print("\nССЫЛКИ СТРАНИЦЫ:")
        links = await page.locator("a").all()
        for link in links[:40]:
            text = (await link.inner_text()).strip().replace("\n", " ")
            href = await link.get_attribute("href")
            if text or href:
                print(f"{text[:70]} | {href}")

        await asyncio.to_thread(input, "\nНажми Enter для закрытия...")
        await browser.close()

asyncio.run(main())
