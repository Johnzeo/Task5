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
            "https://rupp-onlineshop.de/max-bindezange-ht-r45c-super-max-band.html",
            wait_until="domcontentloaded",
            timeout=60000
        )
        await page.wait_for_timeout(3000)

        print("ТОВАР:", await page.title())
        print("\nКНОПКИ:")

        buttons = page.locator("button")
        for i in range(await buttons.count()):
            button = buttons.nth(i)
            if await button.is_visible():
                print(
                    f"{i}: {(await button.inner_text()).strip()!r} "
                    f"| disabled={await button.is_disabled()}"
                )

        print("\nПОЛЯ ВВОДА:")
        inputs = page.locator("input")
        for i in range(await inputs.count()):
            item = inputs.nth(i)
            if await item.is_visible():
                print(
                    f"{i}: type={await item.get_attribute('type')} "
                    f"name={await item.get_attribute('name')} "
                    f"value={await item.input_value()}"
                )

        await asyncio.to_thread(input, "\nНажми Enter для закрытия браузера...")
        await context.close()

asyncio.run(main())
