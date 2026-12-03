
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urljoin

import psycopg2
import requests
from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page, Locator

TASK_DIR = Path(__file__).resolve().parent
ROOT = TASK_DIR.parent

EXTENSION_URL = (
    "https://download.qaddress.com/test/"
    "qwfv-integration-chrome-extension-1.0.0.zip"
)

DEFAULT_EXTENSION_DIR = (
    TASK_DIR / "extensions" / "qwfv-integration-chrome-extension-1.0.0"
)
DEFAULT_PROFILE_DIR = TASK_DIR / "browser-profile"
DEFAULT_VIDEO_DIR = TASK_DIR / "videos"

LOG = logging.getLogger("task5")


class CloudflareBlocked(RuntimeError):
    """Сайт заблокировал автоматизированный доступ проверкой Cloudflare."""


@dataclass
class CompanyResult:
    company_name: str
    status: str
    video_path: str | None = None
    video_url: str | None = None
    address_source: str = "database"
    country: str = "Deutschland"

    city_autofilled: bool = False
    street_suggested: bool = False

    city_filled: bool = False
    street_filled: bool = False
    house_no_filled: bool = False

    diagnostic_path: str | None = None
    diagnostic: dict[str, Any] | None = None
    error: str | None = None


def args_parser():
    p = argparse.ArgumentParser(
        description="Task 5 — QWFV address autofill checkout recording"
    )

    p.add_argument("--company", help="Process only this exact company name")
    p.add_argument("--limit", type=int, help="Maximum number of companies")
    p.add_argument("--stop-on-first", action="store_true")

    p.add_argument(
        "--force",
        action="store_true",
        help="Include companies that already have a video",
    )

    p.add_argument(
        "--no-upload",
        action="store_true",
        help="Record locally without uploading or updating the database",
    )

    p.add_argument("--extension-dir", type=Path, default=DEFAULT_EXTENSION_DIR)
    p.add_argument("--profile-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    p.add_argument("--video-dir", type=Path, default=DEFAULT_VIDEO_DIR)
    p.add_argument("--output", type=Path, default=TASK_DIR / "results.json")

    p.add_argument(
        "--server",
        default=os.getenv("VIDEO_API_URL", "http://localhost:8000"),
    )

    p.add_argument("--headed", action="store_true", default=True)
    p.add_argument(
        "--diagnose-qwfv",
        action="store_true",
        help=(
            "Only diagnose QWFV on checkout: type postcode and a street prefix, "
            "but do not fill city/street, upload video, or update the database"
        ),
    )

    return p.parse_args()


def db_connect():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME") or os.getenv("POSTGRES_DB"),
        user=os.getenv("DB_USER") or os.getenv("POSTGRES_USER"),
        password=os.getenv("DB_PASSWORD") or os.getenv("POSTGRES_PASSWORD"),
    )


def fetch_companies(
    conn,
    company: str | None,
    limit: int | None,
    force: bool = False,
):
    sql = """
        SELECT c."Id", c."Name", c."Website", c."Postcode", c."City",
               c."Street", c."HouseNo", c."Status"
        FROM companies c
        WHERE (%s OR NOT EXISTS (
            SELECT 1
            FROM videos v
            WHERE lower(trim(v."CompanyName")) = lower(trim(c."Name"))
              AND NULLIF(trim(v."VideoUrl"), '') IS NOT NULL
        ))
          AND (%s IS NULL OR lower(trim(c."Name")) = lower(trim(%s)))
        ORDER BY c."CreatedAt", c."Name"
    """
    params: list[Any] = [force, company, company]

    if limit is not None:
        if limit <= 0:
            raise ValueError("--limit должен быть положительным числом")
        sql += " LIMIT %s"
        params.append(limit)

    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def update_address(conn, company_id, values):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE companies SET
              "Postcode" = COALESCE(NULLIF(trim("Postcode"), ''), %s),
              "City" = COALESCE(NULLIF(trim("City"), ''), %s),
              "Street" = COALESCE(NULLIF(trim("Street"), ''), %s),
              "HouseNo" = COALESCE(NULLIF(trim("HouseNo"), ''), %s),
              "UpdatedAt" = NOW()
            WHERE "Id" = %s
            """,
            (
                values.get("postcode"),
                values.get("city"),
                values.get("street"),
                values.get("house_no"),
                company_id,
            ),
        )

    conn.commit()


def set_company_status(conn, company_id, status):
    with conn.cursor() as cur:
        cur.execute(
            'UPDATE companies SET "Status"=%s, "UpdatedAt"=NOW() WHERE "Id"=%s',
            (status, company_id),
        )

    conn.commit()


def get_company_address(conn, company_id):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT "Postcode", "City", "Street", "HouseNo"
            FROM companies
            WHERE "Id"=%s
            """,
            (company_id,),
        )
        row = cur.fetchone()

    return dict(
        zip(
            ("postcode", "city", "street", "house_no"),
            row or (None,) * 4,
        )
    )


def complete(values):
    return all(
        values.get(key) and str(values[key]).strip()
        for key in ("postcode", "city", "street", "house_no")
    )


def run_existing_enrichment(company_name: str):
    cmd = [
        "docker",
        "compose",
        "run",
        "--rm",
        "enrichment",
        "--company",
        company_name,
    ]

    LOG.info(
        "Запускаю существующее обогащение адреса для %s",
        company_name,
    )

    subprocess.run(cmd, cwd=ROOT, check=True)


def ensure_extension(extension_dir: Path):
    manifest = extension_dir / "manifest.json"

    if manifest.exists():
        return

    extension_dir.parent.mkdir(parents=True, exist_ok=True)

    archive = extension_dir.parent / "qwf-extension.zip"

    LOG.info("Скачиваю QWFV Chrome extension...")

    urllib.request.urlretrieve(EXTENSION_URL, archive)

    with zipfile.ZipFile(archive) as zf:
        zf.extractall(extension_dir.parent / "unpacked")

    candidates = list(
        (extension_dir.parent / "unpacked").rglob("manifest.json")
    )

    if not candidates:
        raise RuntimeError("В архиве QWFV не найден manifest.json")

    source = candidates[0].parent

    if extension_dir.exists():
        shutil.rmtree(extension_dir)

    shutil.copytree(source, extension_dir)

    archive.unlink(missing_ok=True)

    shutil.rmtree(
        extension_dir.parent / "unpacked",
        ignore_errors=True,
    )


async def visible_locator(
    page: Page,
    selectors: list[str],
) -> Locator | None:
    for selector in selectors:
        matches = page.locator(selector)

        try:
            count = min(await matches.count(), 30)
        except Exception:
            continue

        for index in range(count):
            candidate = matches.nth(index)

            try:
                if await candidate.is_visible(timeout=300):
                    return candidate
            except Exception:
                continue

    return None


async def visible_in_viewport_locator(
    page: Page,
    selectors: list[str],
) -> Locator | None:
    for selector in selectors:
        matches = page.locator(selector)

        try:
            count = await matches.count()
        except Exception:
            continue

        for index in range(min(count, 40)):
            candidate = matches.nth(index)

            try:
                if not await candidate.is_visible(timeout=250):
                    continue

                geometry = await candidate.evaluate(
                    """el => {
                        const r = el.getBoundingClientRect();
                        const s = getComputedStyle(el);
                        const vw = window.innerWidth;
                        const vh = window.innerHeight;

                        return {
                            intersects:
                                r.width > 0 &&
                                r.height > 0 &&
                                r.right > 0 &&
                                r.bottom > 0 &&
                                r.left < vw &&
                                r.top < vh,
                            disabled: !!el.disabled,
                            text: (
                                el.innerText ||
                                el.value ||
                                ''
                            ).trim().slice(0, 100)
                        };
                    }"""
                )

                if geometry["intersects"] and not geometry["disabled"]:
                    LOG.info(
                        "Найдена кнопка в видимой области: %s",
                        geometry,
                    )
                    return candidate

            except Exception:
                continue

    return None


async def detect_cloudflare(page: Page) -> str | None:
    try:
        url = (page.url or "").lower()
        title = (await page.title()).lower()
        body = (
            await page.locator("body").inner_text(timeout=1500)
        ).lower()

    except Exception:
        return None

    markers = (
        "just a moment",
        "attention required! | cloudflare",
        "verify you are human",
        "checking if the site connection is secure",
        "performing security verification",
        "please wait while we verify",
        "unusual traffic",
    )

    if any(
        marker in title or marker in body[:12000]
        for marker in markers
    ):
        return "Обнаружена проверка Cloudflare/CAPTCHA"

    selectors = (
        "#challenge-form",
        "#challenge-running",
        "iframe[src*='challenges.cloudflare.com']",
        "iframe[title*='Cloudflare' i]",
        ".cf-turnstile",
        "input[name='cf-turnstile-response']",
    )

    for selector in selectors:
        try:
            if await page.locator(selector).count():
                return "Обнаружена проверка Cloudflare/CAPTCHA"
        except Exception:
            pass

    if "cdn-cgi/challenge" in url or "__cf_chl_" in url:
        return "URL содержит маршрут проверки Cloudflare"

    return None


async def ensure_not_cloudflare(page: Page):
    reason = await detect_cloudflare(page)

    if reason:
        raise CloudflareBlocked(f"{reason}; URL: {page.url}")


async def dismiss_overlays(page: Page):
    age_region_names = re.compile(
        r"^(I am over 18|I am 18 or older|Yes, I am over 18|"
        r"I am 18\+|Enter site|Enter website|Continue to site|"
        r"Ja, ich bin volljährig|Ich bin über 18|"
        r"Ich bin volljährig|Eintritt bestätigen|"
        r"Confirm age|Verify age|Bestätigen)$",
        re.IGNORECASE,
    )

    cookie_names = re.compile(
        r"^(Accept all|Accept all cookies|Allow all|Agree|I agree|"
        r"Alle akzeptieren|Alle Cookies akzeptieren|Akzeptieren|"
        r"Zustimmen|Einverstanden)$",
        re.IGNORECASE,
    )

    for _ in range(6):
        await ensure_not_cloudflare(page)

        clicked = False

        for pattern in (age_region_names, cookie_names):
            for role in ("button", "link"):
                try:
                    candidates = page.get_by_role(role, name=pattern)
                    count = min(await candidates.count(), 8)

                    for i in range(count):
                        candidate = candidates.nth(i)

                        if await candidate.is_visible(timeout=300):
                            label = (
                                await candidate.inner_text()
                            ).strip()

                            await candidate.click(timeout=2500)

                            LOG.info(
                                "Закрыл всплывающее окно кнопкой: %s",
                                label or role,
                            )

                            await page.wait_for_timeout(700)
                            clicked = True
                            break

                    if clicked:
                        break

                except Exception:
                    continue

            if clicked:
                break

        if not clicked:
            return

    await ensure_not_cloudflare(page)


async def find_product_links(page: Page) -> list[str]:
    selectors = [
        "a.product-item-link[href]",
        ".product-item a[href]",
        ".card.product-box a.product-image-link[href]",
        ".card.product-box a.product-name[href]",
        "a.woocommerce-LoopProduct-link[href]",
        "a[href*='/products/']",
        "a[href*='/product/']",
        ".product-grid a[href]",
        ".product a[href]",
    ]

    current = urlparse(page.url)
    host = current.netloc.lower()
    found: list[str] = []
    seen: set[str] = set()

    excluded = (
        "/checkout", "/cart", "/account", "/customer", "/login",
        "/register", "/search", "/wishlist", "/contact", "/blog",
        "/impressum", "/privacy", "/datenschutz", "/agb", "/compare",
    )

    for selector in selectors:
        links = page.locator(selector)

        try:
            count = min(await links.count(), 80)
        except Exception:
            continue

        for index in range(count):
            try:
                href = await links.nth(index).get_attribute("href")

                if not href:
                    continue

                candidate = urljoin(page.url, href)
                parsed = urlparse(candidate)

                if parsed.netloc.lower() != host:
                    continue

                path = parsed.path.lower()

                if any(part in path for part in excluded):
                    continue

                if path.rstrip("/") == current.path.rstrip("/"):
                    continue

                clean = candidate.split("#", 1)[0]

                if clean not in seen:
                    seen.add(clean)
                    found.append(clean)

            except Exception:
                continue

    return found


async def find_category_links(page: Page) -> list[str]:
    selectors = [
        "nav a[href]",
        "[role='navigation'] a[href]",
        ".navigation a[href]",
        ".menu a[href]",
        ".category a[href]",
        "a[href$='.html']",
    ]

    current = urlparse(page.url)
    host = current.netloc.lower()

    excluded = (
        "/checkout", "/cart", "/account", "/customer", "/login",
        "/register", "/search", "/wishlist", "/contact", "/blog",
        "/impressum", "/privacy", "/datenschutz", "/agb", "/faq",
        "/compare", "/newsletter", "/author",
    )

    candidates: list[tuple[int, str]] = []
    seen: set[str] = set()

    for selector in selectors:
        links = page.locator(selector)

        try:
            count = min(await links.count(), 100)
        except Exception:
            continue

        for index in range(count):
            try:
                link = links.nth(index)
                href = await link.get_attribute("href")

                if not href:
                    continue

                candidate = urljoin(page.url, href).split("#", 1)[0]
                parsed = urlparse(candidate)

                if parsed.netloc.lower() != host:
                    continue

                path = parsed.path.lower()

                if not path or path == "/" or any(x in path for x in excluded):
                    continue

                if path.rstrip("/") == current.path.rstrip("/") or candidate in seen:
                    continue

                text = (await link.inner_text()).strip().lower()

                if not text:
                    continue

                score = 0

                if path.endswith(".html"):
                    score += 3

                if any(word in text for word in (
                    "shop", "kategorie", "category", "weinbau", "produkte",
                    "products", "sortiment", "catalog", "saatgut", "garten",
                )):
                    score += 3

                if len(text) > 90:
                    score -= 2

                seen.add(candidate)
                candidates.append((score, candidate))

            except Exception:
                continue

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [url for _, url in candidates[:15]]


async def find_product_pages(page: Page, website_url: str) -> list[str]:
    queue: list[tuple[str, int]] = [(website_url, 0)]
    visited: set[str] = set()
    product_pages: list[str] = []
    max_pages = 14

    while queue and len(visited) < max_pages:
        url, depth = queue.pop(0)

        if url in visited:
            continue

        visited.add(url)

        try:
            if url != page.url:
                await page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=45000,
                )
                await page.wait_for_timeout(900)

            await ensure_not_cloudflare(page)
            await dismiss_overlays(page)

            add = await visible_in_viewport_locator(page, [
                "#product-addtocart-button",
                "[data-role='tocart']",
                "button.btn-buy",
                ".buy-widget button[type='submit']",
                "form.buy-widget button",
                'button:has-text("In den Warenkorb")',
                'button:has-text("Zum Warenkorb")',
                'button:has-text("Add to Cart")',
                'button:has-text("Add to cart")',
                'button[title*="cart" i]',
                'button[name="add"]',
                'form[action*="/checkout/cart/add"] button[type="submit"]',
                'form[action*="/cart/add"] button[type="submit"]',
                "button.single_add_to_cart_button",
            ])

            if add:
                product_pages.append(page.url)
                continue

            products = await find_product_links(page)

            for product_url in products:
                if product_url not in product_pages:
                    product_pages.append(product_url)

            if product_pages:
                continue

            if depth < 2:
                for category_url in await find_category_links(page):
                    if (
                        category_url not in visited
                        and all(x[0] != category_url for x in queue)
                    ):
                        queue.append((category_url, depth + 1))

        except CloudflareBlocked:
            raise

        except Exception as exc:
            LOG.warning(
                "Не удалось исследовать страницу каталога %s: %s",
                url,
                exc,
            )

    return product_pages[:25]


async def add_product_to_cart(page: Page) -> bool:
    add = await visible_in_viewport_locator(page, [
        "#product-addtocart-button",
        "[data-role='tocart']",
        "button.btn-buy",
        ".buy-widget button[type='submit']",
        "form.buy-widget button",
        'button:has-text("In den Warenkorb")',
        'button:has-text("Zum Warenkorb")',
        'button:has-text("Add to Cart")',
        'button:has-text("Add to cart")',
        'button[title*="cart" i]',
        'button[name="add"]',
        'form[action*="/checkout/cart/add"] button[type="submit"]',
        'form[action*="/cart/add"] button[type="submit"]',
        "button.single_add_to_cart_button",
    ])

    if add is None:
        return False

    grouped = page.locator('input[name^="super_group["]:visible:enabled')

    try:
        grouped_count = await grouped.count()
    except Exception:
        grouped_count = 0

    if grouped_count:
        await grouped.first.fill("1")
    else:
        quantity = await visible_locator(page, [
            'input[name="qty"]',
            'input[name="quantity"]',
            'input[type="number"][name*="qty" i]',
        ])

        if quantity:
            current = (await quantity.input_value()).strip()

            if not current or current in ("0", "0.0"):
                await quantity.fill("1")

    invalid_required = page.locator(
        "form :is(input,select,textarea)[required]:visible"
    )

    try:
        invalid_count = await invalid_required.count()

        for i in range(min(invalid_count, 20)):
            control = invalid_required.nth(i)
            name = (await control.get_attribute("name") or "").lower()

            if "qty" in name or "super_group" in name:
                continue

            tag = await control.evaluate("el => el.tagName.toLowerCase()")

            value = (
                await control.input_value()
                if tag in ("input", "textarea", "select")
                else ""
            )

            if not value.strip():
                LOG.info(
                    "Пропускаю товар с обязательной опцией: %s",
                    name,
                )
                return False

    except Exception:
        pass

    await add.scroll_into_view_if_needed(timeout=10000)
    await add.click(timeout=15000)
    await page.wait_for_timeout(1800)

    await ensure_not_cloudflare(page)
    await dismiss_overlays(page)

    return True


async def open_cart_and_check(page: Page, website_url: str) -> bool:
    cart = await visible_locator(page, [
        'a[href*="/checkout/cart"]',
        'a[href$="/cart"]',
        'a[href*="/cart/"]',
        'a:has-text("Warenkorb")',
        'a:has-text("Cart")',
        'a:has-text("View cart")',
        'a:has-text("Zum Warenkorb")',
        ".offcanvas-cart a.btn",
    ])

    if cart:
        try:
            await cart.click(timeout=10000)
            await page.wait_for_timeout(1000)
        except Exception as exc:
            LOG.info(
                "Не удалось открыть корзину ссылкой, попробую URL: %s",
                exc,
            )

    if not any(token in page.url.lower() for token in ("/cart", "checkout/cart")):
        parsed = urlparse(website_url)
        base = f"{parsed.scheme}://{parsed.netloc}"

        for path in ("/checkout/cart/", "/cart", "/cart/"):
            try:
                await page.goto(
                    urljoin(base, path),
                    wait_until="domcontentloaded",
                    timeout=30000,
                )

                await page.wait_for_timeout(700)

                text = (
                    await page.locator("body").inner_text(timeout=5000)
                ).casefold()

                if any(marker in text for marker in (
                    "warenkorb ist leer",
                    "keine artikel im warenkorb",
                    "your cart is empty",
                    "your shopping cart is empty",
                    "you have no items in your shopping cart",
                )):
                    continue

                if any(marker in text for marker in (
                    "warenkorb",
                    "shopping cart",
                    "cart",
                )):
                    break

            except Exception:
                continue

    await ensure_not_cloudflare(page)

    body = (
        await page.locator("body").inner_text(timeout=7000)
    ).casefold()

    empty_markers = (
        "warenkorb ist leer",
        "keine artikel im warenkorb",
        "your cart is empty",
        "your shopping cart is empty",
        "you have no items in your shopping cart",
    )

    if any(marker in body for marker in empty_markers):
        return False

    item_selectors = [
        "tr.item-info",
        ".cart.item",
        ".cart-item",
        "[data-cart-item]",
        ".line-item",
        ".cart-item-row",
        ".product-item-details",
    ]

    for selector in item_selectors:
        try:
            if await page.locator(selector).count():
                return True
        except Exception:
            pass

    checkout = await visible_locator(page, [
        'a[href*="checkout"]',
        'button:has-text("Zur Kasse")',
        'a:has-text("Zur Kasse")',
        'a:has-text("Proceed to Checkout")',
        'button:has-text("Proceed to Checkout")',
    ])

    return checkout is not None


def is_cart_url(url: str) -> bool:
    path = (urlparse(url).path or "/").casefold().rstrip("/") or "/"

    cart_fragments = (
        "/checkout/cart",
        "/cart",
        "/warenkorb",
        "/basket",
        "/bag",
    )

    return any(
        path == item or path.endswith(item)
        for item in cart_fragments
    )


async def is_checkout_destination(page: Page) -> bool:
    if is_cart_url(page.url):
        return False

    path = (urlparse(page.url).path or "").casefold()

    if "checkout" in path or "kasse" in path:
        return True

    postcode = await visible_locator(page, [
        'input[name*="postcode" i]:visible',
        'input[name*="postal" i]:visible',
        'input[name*="zipcode" i]:visible',
        'input[name*="zip" i]:visible',
        'input[autocomplete*="postal-code" i]:visible',
        'input[placeholder*="PLZ" i]:visible',
    ])

    city = await visible_locator(page, [
        'input[name*="city" i]:visible',
        'input[name*="town" i]:visible',
        'input[autocomplete*="address-level2" i]:visible',
    ])

    street = await visible_locator(page, [
        'input[name*="street" i]:visible',
        'input[autocomplete*="address-line1" i]:visible',
    ])

    return bool(postcode and city and street)


async def click_checkout_from_cart(page: Page, website_url: str) -> bool:
    start_url = page.url

    parsed = urlparse(website_url)
    base = f"{parsed.scheme}://{parsed.netloc}"

    strong_phrases = (
        "zur kasse gehen",
        "weiter zur kasse",
        "zur kasse",
        "proceed to checkout",
        "go to checkout",
        "continue to checkout",
        "checkout",
        "secure checkout",
        "перейти к оформлению",
        "к оформлению",
        "ir a la caja",
        "passer commande",
        "procedi al checkout",
        "vai alla cassa",
    )

    negative_phrases = (
        "place order",
        "buy now",
        "submit order",
        "complete purchase",
        "order now",
        "zahlungspflichtig bestellen",
        "zahlungspflichtig kaufen",
        "bestellung abschicken",
        "bestellung aufgeben",
        "jetzt kaufen",
        "continue shopping",
        "weiter einkaufen",
        "keep shopping",
        "zurück zum",
        "back to",
        "cancel",
        "abbrechen",
    )

    candidates = page.locator(
        'a[href], button, input[type="submit"], input[type="button"], '
        '[role="button"], [onclick], [data-href], [data-url]'
    )

    ranked: list[tuple[int, int, Locator, str, str]] = []

    try:
        count = min(await candidates.count(), 500)
    except Exception:
        count = 0

    for i in range(count):
        element = candidates.nth(i)

        try:
            if not await element.is_visible(timeout=250):
                continue

            if not await element.is_enabled(timeout=250):
                continue

            text = " ".join(
                (await element.inner_text(timeout=300)).split()
            ).casefold()

            aria = (
                await element.get_attribute("aria-label") or ""
            ).casefold()

            title = (
                await element.get_attribute("title") or ""
            ).casefold()

            value = (
                await element.get_attribute("value") or ""
            ).casefold()

            href = (
                await element.get_attribute("href") or ""
            ).strip()

            data_url = (
                await element.get_attribute("data-href")
                or await element.get_attribute("data-url")
                or ""
            ).strip()

            meta = " ".join((
                text,
                aria,
                title,
                value,
                href.casefold(),
                data_url.casefold(),
            ))

            if any(negative in meta for negative in negative_phrases):
                continue

            score = 0

            for phrase in strong_phrases:
                if phrase in meta:
                    score = max(
                        score,
                        100 if phrase != "checkout" else 65,
                    )

            if "checkout" in (href + " " + data_url).casefold():
                score = max(score, 85)

            if "kasse" in (href + " " + data_url).casefold():
                score = max(score, 85)

            if score:
                tag = await element.evaluate(
                    "el => el.tagName.toLowerCase()"
                )

                score += 5 if tag in ("a", "button", "input") else 0

                label = (
                    text or aria or title or value or href or data_url
                )[:120]

                ranked.append((
                    score,
                    i,
                    element,
                    label,
                    href or data_url,
                ))

        except Exception:
            continue

    ranked.sort(key=lambda item: (-item[0], item[1]))

    for score, index, element, label, target in ranked:
        try:
            LOG.info(
                "Кнопка Checkout найдена: score=%s text=%r target=%r",
                score,
                label,
                target,
            )

            await element.scroll_into_view_if_needed(timeout=5000)
            await element.click(timeout=12000)

            for _ in range(24):
                await page.wait_for_timeout(500)

                await ensure_not_cloudflare(page)
                await dismiss_overlays(page)

                if await is_checkout_destination(page):
                    LOG.info(
                        "Переход к Checkout подтверждён: %s",
                        page.url,
                    )
                    return True

        except CloudflareBlocked:
            raise

        except Exception as exc:
            LOG.warning(
                "Не удалось активировать checkout-контрол %r: %s",
                label,
                exc,
            )

    href_candidates: list[str] = []

    for _, _, _, _, target in ranked:
        if not target:
            continue

        absolute = urljoin(page.url, target)
        parsed_target = urlparse(absolute)

        if parsed_target.netloc.casefold() != parsed.netloc.casefold():
            continue

        if is_cart_url(absolute) or absolute in href_candidates:
            continue

        target_path = (
            parsed_target.path + "?" + parsed_target.query
        ).casefold()

        if any(token in target_path for token in (
            "checkout",
            "kasse",
        )):
            href_candidates.append(absolute)

    for target_url in href_candidates:
        try:
            LOG.info(
                "Открываю checkout-ссылку из DOM напрямую: %s",
                target_url,
            )

            await page.goto(
                target_url,
                wait_until="domcontentloaded",
                timeout=30000,
            )

            await page.wait_for_timeout(1000)
            await ensure_not_cloudflare(page)

            if await is_checkout_destination(page):
                return True

        except CloudflareBlocked:
            raise

        except Exception as exc:
            LOG.warning(
                "Checkout-ссылка не открылась (%s): %s",
                target_url,
                exc,
            )

    route_candidates = (
        "/checkout/register",
        "/checkout/",
        "/checkout",
        "/kasse/",
        "/kasse",
    )

    for route in route_candidates:
        target_url = urljoin(base, route)

        if is_cart_url(target_url):
            continue

        try:
            LOG.info(
                "Пробую стандартный маршрут Checkout: %s",
                target_url,
            )

            await page.goto(
                target_url,
                wait_until="domcontentloaded",
                timeout=25000,
            )

            await page.wait_for_timeout(900)
            await ensure_not_cloudflare(page)

            if await is_checkout_destination(page):
                return True

        except CloudflareBlocked:
            raise

        except Exception as exc:
            LOG.info(
                "Маршрут %s не подошёл: %s",
                target_url,
                exc,
            )

    LOG.error(
        "Checkout не подтверждён; исходный URL корзины был %s",
        start_url,
    )

    return False


async def reach_checkout(page: Page, website: str):
    url = website.strip()

    if not urlparse(url).scheme:
        url = "https://" + url

    await page.goto(
        url,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    await page.wait_for_timeout(1500)
    await ensure_not_cloudflare(page)
    await dismiss_overlays(page)

    candidate_pages = await find_product_pages(page, url)

    if not candidate_pages:
        raise RuntimeError(
            "Не удалось обнаружить карточку товара или стандартную кнопку покупки "
            "на главной странице и в найденных разделах каталога"
        )

    added = False

    for product_url in candidate_pages:
        try:
            if page.url != product_url:
                await page.goto(
                    product_url,
                    wait_until="domcontentloaded",
                    timeout=45000,
                )

                await page.wait_for_timeout(1000)

            await ensure_not_cloudflare(page)
            await dismiss_overlays(page)

            LOG.info("Проверяю товар: %s", page.url)

            if not await add_product_to_cart(page):
                continue

            if await open_cart_and_check(page, url):
                added = True

                LOG.info(
                    "Товар подтверждён в корзине: %s",
                    page.url,
                )

                break

            LOG.warning(
                "Корзина осталась пустой после попытки добавить товар: %s",
                product_url,
            )

        except CloudflareBlocked:
            raise

        except Exception as exc:
            LOG.warning(
                "Не удалось добавить товар %s: %s",
                product_url,
                exc,
            )

    if not added:
        raise RuntimeError(
            "Не удалось добавить товар в корзину. Проверены карточки: "
            + "; ".join(candidate_pages[:8])
        )

    if not await is_checkout_destination(page):
        opened = await click_checkout_from_cart(page, url)

        if not opened:
            raise RuntimeError(
                "Товар находится в корзине, но скрипт не смог самостоятельно открыть "
                f"Checkout. Текущая страница: {page.url}."
            )

    await wait_checkout_form(page)
    await ensure_not_cloudflare(page)

    LOG.info(
        "Форма адреса Checkout обнаружена автоматически: %s",
        page.url,
    )


async def wait_checkout_form(page: Page):
    address_selectors = [
        "#co-shipping-form",
        'form[name="checkout"]',
        '[data-step="shipping"]',
        ".checkout-shipping-address",
        'input[name*="postcode" i]:visible',
        'input[name*="postal" i]:visible',
        'input[name*="zipcode" i]:visible',
        'input[name*="zip" i]:visible',
        'input[autocomplete*="postal-code" i]:visible',
        'input[placeholder*="PLZ" i]:visible',
    ]

    for _ in range(60):
        await ensure_not_cloudflare(page)
        await dismiss_overlays(page)

        postcode = await visible_locator(page, address_selectors)

        if postcode:
            city = await visible_locator(page, [
                'input[name*="city" i]:visible',
                'input[name*="town" i]:visible',
                'input[autocomplete*="address-level2" i]:visible',
                'input[placeholder*="Ort" i]:visible',
            ])

            street = await visible_locator(page, [
                'input[name*="street" i]:visible',
                'input[autocomplete*="address-line1" i]:visible',
                'input[placeholder*="Straße" i]:visible',
                'input[placeholder*="Strasse" i]:visible',
            ])

            country = await visible_locator(page, [
                'select[name*="country" i]:visible',
                'select[id*="country" i]:visible',
                'input[name*="country" i]:visible',
            ])

            if city and street and country:
                LOG.info(
                    "Форма адреса Checkout подтверждена: URL=%s; postcode=%s",
                    page.url,
                    await postcode.get_attribute("name") or await postcode.get_attribute("id"),
                )

                await postcode.scroll_into_view_if_needed()
                return

        await page.wait_for_timeout(500)

    diagnostic_dir = TASK_DIR / "diagnostics"
    diagnostic_dir.mkdir(parents=True, exist_ok=True)

    stamp = __import__("datetime").datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    safe_host = re.sub(
        r"[^a-zA-Z0-9._-]+",
        "_",
        urlparse(page.url).netloc or "unknown",
    )

    prefix = diagnostic_dir / (
        f"checkout_not_found_{safe_host}_{stamp}"
    )

    try:
        await page.screenshot(
            path=str(prefix) + ".png",
            full_page=True,
        )
    except Exception:
        pass

    try:
        Path(str(prefix) + ".html").write_text(
            await page.content(),
            encoding="utf-8",
        )
    except Exception:
        pass

    try:
        body = (
            await page.locator("body").inner_text(timeout=3000)
        )[:5000]
    except Exception:
        body = "<body text unavailable>"

    try:
        title = await page.title()
    except Exception:
        title = ""

    raise RuntimeError(
        "Форма адреса Checkout не появилась. "
        f"URL={page.url!r}; title={title!r}; "
        f"body={body[:1200]!r}; diagnostic={prefix}"
    )


async def field(
    page: Page,
    patterns: list[str],
) -> Locator | None:
    for pattern in patterns:
        loc = page.locator(pattern).first

        try:
            if await loc.is_visible(timeout=500):
                return loc
        except Exception:
            continue

    return None


async def set_country(page: Page):
    selectors = [
        'select[name*="country" i]',
        'select[id*="country" i]',
        'input[name*="country" i]',
        'input[id*="country" i]',
    ]

    country = await field(page, selectors)

    if country is None:
        raise RuntimeError(
            "Поле страны не найдено: нельзя подтвердить Deutschland"
        )

    tag = await country.evaluate("(e) => e.tagName.toLowerCase()")

    if tag == "select":
        options = await country.locator("option").all()
        selected = False

        for option in options:
            txt = (
                (await option.inner_text())
                + " "
                + (await option.get_attribute("value") or "")
            ).lower()

            if "deutschland" in txt or "germany" in txt:
                option_value = await option.get_attribute("value")

                await country.select_option(value=option_value)

                selected_text = (
                    await country.locator("option:checked").inner_text()
                ).strip().lower()

                if (
                    "deutschland" not in selected_text
                    and "germany" not in selected_text
                ):
                    raise RuntimeError(
                        "Не удалось подтвердить страну Deutschland"
                    )

                selected = True
                break

        if not selected:
            raise RuntimeError(
                "В списке стран не найдено Deutschland/Germany"
            )

    else:
        await country.fill("Deutschland")
        await country.press("Enter")

    await page.wait_for_timeout(500)


async def input_by_name(
    page: Page,
    names: list[str],
) -> Locator | None:
    selectors = []

    for name in names:
        selectors += [
            f'input[name="{name}"]',
            f'input[id="{name}"]',
            f'input[name*="{name}" i]',
            f'input[id*="{name}" i]',
        ]

    return await field(page, selectors)


async def suggestions(
    page: Page,
    expected: str,
) -> Locator | None:
    selectors = [
        '[role="option"]',
        '[role="listbox"] [role="option"]',
        '[role="listbox"] li',
        '[aria-selected="true"]',
        ".pac-item",
        ".autocomplete-suggestion",
        ".ui-menu-item",
        ".qwf-suggestion",
        '[class*="suggestion" i]',
        '[class*="autocomplete" i] li',
        '[class*="autocomplete" i] [role="option"]',
        '[class*="qwf" i] li',
        '[class*="qaddress" i] li',
    ]

    expected_norm = re.sub(
        r"\s+",
        " ",
        expected,
    ).strip().casefold()

    if not expected_norm:
        return None

    for selector in selectors:
        locs = page.locator(selector)

        try:
            count = min(await locs.count(), 60)
        except Exception:
            continue

        for i in range(count):
            item = locs.nth(i)

            try:
                if not await item.is_visible(timeout=250):
                    continue

                text = re.sub(
                    r"\s+",
                    " ",
                    (await item.inner_text(timeout=500)).strip(),
                ).casefold()

                if not text:
                    continue

                if text == expected_norm or re.match(
                    r"^" + re.escape(expected_norm) + r"(?=$|[ ,])",
                    text,
                ):
                    return item

            except Exception:
                continue

    return None


async def _value_matches_expected(
    locator: Locator,
    expected: str,
) -> bool:
    actual = re.sub(
        r"\s+",
        " ",
        (await locator.input_value()).strip(),
    ).casefold()

    wanted = re.sub(
        r"\s+",
        " ",
        str(expected),
    ).strip().casefold()

    return bool(
        actual
        and wanted
        and (
            actual == wanted
            or actual.startswith(wanted + ",")
            or actual.startswith(wanted + " ")
        )
    )


async def _choose_autocomplete(
    page: Page,
    input_locator: Locator,
    expected: str,
    field_label: str,
) -> bool:
    option = None

    for _ in range(16):
        option = await suggestions(page, expected)

        if option is not None:
            break

        await page.wait_for_timeout(250)

    if option is not None:
        try:
            option_text = " ".join(
                (await option.inner_text()).split()
            )

            LOG.info(
                "Выбираю предложение %s кликом: %s",
                field_label,
                option_text,
            )

            await option.scroll_into_view_if_needed(timeout=3000)
            await option.click(timeout=5000)
            await page.wait_for_timeout(500)

            if await _value_matches_expected(input_locator, expected):
                return True

            LOG.warning(
                "После клика по подсказке %s значение поля не совпало: %r",
                field_label,
                (await input_locator.input_value()).strip(),
            )

        except Exception as exc:
            LOG.warning(
                "Не удалось выбрать подсказку %s кликом: %s",
                field_label,
                exc,
            )

    try:
        await input_locator.click()
        await input_locator.press("ArrowDown")
        await page.wait_for_timeout(250)
        await input_locator.press("Enter")
        await page.wait_for_timeout(700)

        if await _value_matches_expected(input_locator, expected):
            LOG.info(
                "Подсказка %s выбрана клавиатурой: %s",
                field_label,
                (await input_locator.input_value()).strip(),
            )
            return True

    except Exception as exc:
        LOG.warning(
            "Клавиатурный выбор подсказки %s не удался: %s",
            field_label,
            exc,
        )

    return False


async def fill_city(page: Page, city: str):
    city_input = await input_by_name(
        page,
        ["city", "town", "locality"],
    )

    if city_input is None:
        LOG.warning("Поле города не найдено")
        return False

    for _ in range(10):
        try:
            current = (await city_input.input_value()).strip()

            if current.casefold() == city.casefold():
                LOG.info("Город автоматически заполнен: %s", current)
                return True

        except Exception:
            pass

        await page.wait_for_timeout(300)

    try:
        await city_input.click()
        await city_input.fill("")

        for char in city:
            await page.keyboard.type(char, delay=55)
            await page.wait_for_timeout(120)

        await page.wait_for_timeout(1200)

        selected = await _choose_autocomplete(
            page,
            city_input,
            city,
            "города",
        )

        current = (await city_input.input_value()).strip()

        if selected:
            LOG.info("Подсказка города выбрана: %s", current)
        else:
            LOG.warning(
                "Подсказка города не выбрана. "
                "Оставляю введённое значение: %r",
                current,
            )

        return selected

    except Exception as exc:
        LOG.warning("Ошибка заполнения города: %s", exc)
        return False


async def fill_street(
    page: Page,
    street: str,
    house_no: str,
):
    street_input = await input_by_name(
        page,
        [
            "street",
            "address_1",
            "address1",
            "address-line1",
        ],
    )

    if street_input is None:
        LOG.warning("Поле улицы не найдено")
        return False

    selected = False

    try:
        await street_input.click()
        await street_input.fill("")

        for char in street:
            await page.keyboard.type(char, delay=55)
            await page.wait_for_timeout(120)

        await page.wait_for_timeout(1200)

        selected = await _choose_autocomplete(
            page,
            street_input,
            street,
            "улицы",
        )

    except Exception as exc:
        LOG.warning("Ошибка ввода улицы: %s", exc)

    house_input = await input_by_name(
        page,
        [
            "house_no",
            "house_number",
            "housenumber",
            "house-number",
            "houseNumber",
        ],
    )

    try:
        if house_input is not None:
            await house_input.fill(house_no)
            LOG.info(
                "Номер дома заполнен отдельным полем: %s",
                house_no,
            )

        else:
            current = (await street_input.input_value()).strip()

            if house_no.casefold() not in current.casefold():
                await street_input.fill(
                    f"{current} {house_no}".strip()
                )

            LOG.info(
                "Номер дома добавлен к полю улицы: %s",
                house_no,
            )

    except Exception as exc:
        LOG.warning(
            "Не удалось заполнить номер дома: %s",
            exc,
        )

    current = (await street_input.input_value()).strip()

    LOG.info(
        "Результат заполнения улицы: selected=%s, value=%r",
        selected,
        current,
    )

    return selected


def normalize_address_value(value: str) -> str:
    return re.sub(
        r"\s+",
        " ",
        str(value or ""),
    ).strip().casefold()


async def verify_address_fields(
    page: Page,
    address: dict,
):
    postcode = await input_by_name(
        page,
        ["postcode", "postal_code", "zip", "zipcode"],
    )

    city = await input_by_name(
        page,
        ["city", "town", "locality"],
    )

    street = await input_by_name(
        page,
        ["street", "address_1", "address1", "address-line1"],
    )

    house = await input_by_name(
        page,
        [
            "house_no",
            "house_number",
            "housenumber",
            "house-number",
            "houseNumber",
        ],
    )

    async def get_value(locator):
        if locator is None:
            return ""

        try:
            return (await locator.input_value()).strip()
        except Exception:
            return ""

    actual_postcode = await get_value(postcode)
    actual_city = await get_value(city)
    actual_street = await get_value(street)
    actual_house = await get_value(house)

    if house is None:
        actual_house = actual_street

    expected_postcode = str(address.get("postcode") or "").strip()
    expected_city = str(address.get("city") or "").strip()
    expected_street = str(address.get("street") or "").strip()
    expected_house = str(address.get("house_no") or "").strip()

    postcode_ok = (
        normalize_address_value(actual_postcode)
        == normalize_address_value(expected_postcode)
    )

    city_ok = (
        normalize_address_value(actual_city)
        == normalize_address_value(expected_city)
    )

    street_norm = normalize_address_value(actual_street)
    expected_street_norm = normalize_address_value(expected_street)

    street_ok = bool(
        expected_street_norm
        and expected_street_norm in street_norm
    )

    house_ok = bool(
        expected_house
        and expected_house.casefold() in actual_house.casefold()
    )

    verification = {
        "postcode": postcode_ok,
        "city": city_ok,
        "street": street_ok,
        "house_no": house_ok,
        "actual": {
            "postcode": actual_postcode,
            "city": actual_city,
            "street": actual_street,
            "house_no": actual_house,
        },
        "expected": {
            "postcode": expected_postcode,
            "city": expected_city,
            "street": expected_street,
            "house_no": expected_house,
        },
    }

    LOG.info("Проверка адреса: %s", verification)

    return verification


async def inspect_checkout_inputs(page: Page) -> list[dict[str, Any]]:
    try:
        return await page.locator(
            "input, textarea, select"
        ).evaluate_all(
            """elements => elements.slice(0, 100).map(el => {
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return {
                    tag: el.tagName.toLowerCase(),
                    type: el.getAttribute('type') || '',
                    name: el.getAttribute('name') || '',
                    id: el.id || '',
                    placeholder: el.getAttribute('placeholder') || '',
                    autocomplete: el.getAttribute('autocomplete') || '',
                    className: typeof el.className === 'string' ? el.className : '',
                    value: el.value || '',
                    visible: r.width > 0 && r.height > 0 &&
                        s.display !== 'none' && s.visibility !== 'hidden'
                };
            })"""
        )

    except Exception as exc:
        LOG.warning(
            "Не удалось получить список полей Checkout: %s",
            exc,
        )
        return []


async def inspect_autocomplete_ui(page: Page) -> list[dict[str, Any]]:
    try:
        return await page.locator("body").evaluate(
            """body => {
                const re = /qaddress|qwf|autocomplete|suggestion|listbox|option/i;
                const visible = el => {
                    const r = el.getBoundingClientRect();
                    const s = getComputedStyle(el);
                    return r.width > 0 && r.height > 0 &&
                        s.display !== 'none' && s.visibility !== 'hidden' &&
                        Number(s.opacity || 1) > 0;
                };
                const result = [];
                for (const el of body.querySelectorAll('*')) {
                    const id = el.id || '';
                    const cls = typeof el.className === 'string' ? el.className : '';
                    const role = el.getAttribute('role') || '';
                    if (!re.test(id + ' ' + cls + ' ' + role)) continue;
                    if (!visible(el)) continue;
                    const txt = (el.innerText || el.textContent || '')
                        .replace(/\\s+/g, ' ').trim();
                    result.push({
                        tag: el.tagName.toLowerCase(),
                        id,
                        className: cls.slice(0, 250),
                        role,
                        text: txt.slice(0, 250)
                    });
                    if (result.length >= 50) break;
                }
                return result;
            }"""
        )

    except Exception as exc:
        LOG.warning(
            "Не удалось исследовать интерфейс автодополнения: %s",
            exc,
        )
        return []


async def diagnose_qwfv(
    page: Page,
    address: dict,
    network_events: list[dict[str, Any]],
) -> dict[str, Any]:
    await ensure_not_cloudflare(page)

    fields_before = await inspect_checkout_inputs(page)

    LOG.info(
        "Поля Checkout до теста QWFV: %s",
        fields_before,
    )

    postcode = await input_by_name(
        page,
        ["postcode", "postal_code", "zip", "zipcode"],
    )

    city = await input_by_name(
        page,
        ["city", "town", "locality"],
    )

    street = await input_by_name(
        page,
        ["street", "address_1", "address1", "address-line1"],
    )

    if postcode is None:
        raise RuntimeError(
            "Диагностика QWFV: поле индекса не найдено"
        )

    if city is None:
        raise RuntimeError(
            "Диагностика QWFV: поле города не найдено"
        )

    if street is None:
        raise RuntimeError(
            "Диагностика QWFV: поле улицы не найдено"
        )

    city_before = (await city.input_value()).strip()
    street_before = (await street.input_value()).strip()

    network_start_index = len(network_events)

    await postcode.click()
    await postcode.fill("")

    await page.keyboard.type(
        str(address["postcode"]),
        delay=120,
    )

    LOG.info(
        "QWFV TEST 1: введён индекс %s; ожидаю реакцию расширения",
        address["postcode"],
    )

    await page.wait_for_timeout(5000)
    await ensure_not_cloudflare(page)

    city_after_postcode = (await city.input_value()).strip()
    postcode_after = (await postcode.input_value()).strip()

    ui_after_postcode = await inspect_autocomplete_ui(page)
    network_after_postcode = list(
        network_events[network_start_index:]
    )

    network_after_postcode_index = len(network_events)

    street_prefix = str(address["street"]).strip()[:6]

    await street.click()
    await street.fill("")

    await page.keyboard.type(
        street_prefix,
        delay=120,
    )

    LOG.info(
        "QWFV TEST 2: введён префикс улицы '%s'; ожидаю варианты",
        street_prefix,
    )

    await page.wait_for_timeout(6000)
    await ensure_not_cloudflare(page)

    street_after_prefix = (await street.input_value()).strip()

    ui_after_street = await inspect_autocomplete_ui(page)

    network_after_street = list(
        network_events[network_after_postcode_index:]
    )

    qaddress_network_events = [
        event
        for event in network_after_postcode + network_after_street
        if (
            "qaddress" in event.get("url", "").casefold()
            or "autocompleteac" in event.get("url", "").casefold()
        )
    ]

    result = {
        "page_url": page.url,
        "postcode_expected": str(address["postcode"]),
        "postcode_after_typing": postcode_after,
        "city_expected": str(address["city"]),
        "city_before_test": city_before,
        "city_after_postcode_wait": city_after_postcode,
        "city_autofilled_after_postcode": (
            city_after_postcode.casefold()
            == str(address["city"]).strip().casefold()
            and city_before.casefold()
            != str(address["city"]).strip().casefold()
        ),
        "street_expected": str(address["street"]),
        "street_before_test": street_before,
        "street_prefix_typed": street_prefix,
        "street_after_prefix_wait": street_after_prefix,
        "autocomplete_ui_after_postcode": ui_after_postcode,
        "autocomplete_ui_after_street": ui_after_street,
        "network_after_postcode": network_after_postcode,
        "network_after_street": network_after_street,
        "qaddress_network_events": qaddress_network_events,
        "checkout_inputs": fields_before,
        "note": (
            "Город и улица не заполнялись Python целиком; "
            "подсказки не выбирались. Проверка не отправляет заказ."
        ),
    }

    LOG.info(
        "QWFV DIAGNOSTIC SUMMARY: city_autofilled=%s, "
        "street_prefix='%s', visible_autocomplete_elements=%d, "
        "qaddress_events=%d, network_events_after_street=%d",
        result["city_autofilled_after_postcode"],
        street_prefix,
        len(ui_after_street),
        len(qaddress_network_events),
        len(network_after_street),
    )

    return result


def update_video_url(
    conn,
    company_name: str,
    video_url: str,
) -> bool:
    """
    Обновляет VideoUrl в уже существующей записи videos.
    Новую запись с неизвестной схемой таблицы не создаёт.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE videos
            SET "VideoUrl" = %s
            WHERE lower(trim("CompanyName")) = lower(trim(%s))
            """,
            (video_url, company_name),
        )

        updated = cur.rowcount

    conn.commit()

    if updated == 0:
        LOG.warning(
            "API вернул VideoUrl, но запись компании %r "
            "не найдена в таблице videos. Проверь API /upload.",
            company_name,
        )
        return False

    LOG.info(
        "VideoUrl обновлён в videos для %s. Строк обновлено: %d",
        company_name,
        updated,
    )

    return True


async def record_company(
    company,
    address,
    args,
    context,
    conn,
):
    result = CompanyResult(
        company_name=company["Name"],
        status="started",
    )

    safe_name = re.sub(
        r"[^a-zA-Z0-9._-]+",
        "_",
        company["Name"],
    ).strip("_")

    video_path = args.video_dir / f"{safe_name}.webm"

    page = await context.new_page()

    recording_started = False
    network_events: list[dict[str, Any]] = []

    def on_request(request):
        if request.resource_type in ("xhr", "fetch"):
            event = {
                "event": "request",
                "url": request.url,
                "method": request.method,
                "resource_type": request.resource_type,
            }

            network_events.append(event)
            LOG.info("Browser XHR/FETCH request: %s", event)

    def on_response(response):
        request = response.request

        if request.resource_type in ("xhr", "fetch"):
            event = {
                "event": "response",
                "url": response.url,
                "status": response.status,
                "resource_type": request.resource_type,
            }

            network_events.append(event)
            LOG.info("Browser XHR/FETCH response: %s", event)

    page.on("request", on_request)
    page.on("response", on_response)

    try:
        if not company.get("Website"):
            raise RuntimeError("У компании не указан Website")

        await reach_checkout(
            page,
            company["Website"],
        )

        if args.diagnose_qwfv:
            LOG.info(
                "Запущен изолированный режим диагностики QWFV"
            )

            await set_country(page)

            diagnostic = await diagnose_qwfv(
                page,
                address,
                network_events,
            )

            diagnostic_path = args.video_dir / (
                f"{safe_name}.qwfv-diagnostic.json"
            )

            screenshot_path = diagnostic_path.with_suffix(".png")

            await page.screenshot(
                path=str(screenshot_path),
                full_page=True,
            )

            diagnostic["screenshot_path"] = str(screenshot_path)

            diagnostic_path.write_text(
                json.dumps(
                    diagnostic,
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            result.status = "diagnosed"
            result.diagnostic_path = str(diagnostic_path)
            result.diagnostic = diagnostic

            LOG.info(
                "Диагностика QWFV сохранена: %s",
                diagnostic_path,
            )

            return result

        # Запись начинается только после появления формы адреса.
        await page.screencast.show_actions(
            cursor="pointer",
            duration=700,
        )

        await page.screencast.start(
            path=str(video_path),
            size={
                "width": 1280,
                "height": 720,
            },
        )

        recording_started = True

        await ensure_not_cloudflare(page)

        try:
            await set_country(page)
        except Exception as exc:
            LOG.warning(
                "Не удалось установить Deutschland: %s",
                exc,
            )

        postcode = await input_by_name(
            page,
            [
                "postcode",
                "postal_code",
                "zip",
                "zipcode",
            ],
        )

        if postcode is not None:
            try:
                LOG.info(
                    "Ввожу почтовый индекс: %s",
                    address["postcode"],
                )

                await postcode.click()
                await postcode.fill("")

                await page.keyboard.type(
                    str(address["postcode"]),
                    delay=55,
                )

                await page.wait_for_timeout(1000)

            except Exception as exc:
                LOG.warning(
                    "Ошибка ввода индекса: %s",
                    exc,
                )

        else:
            LOG.warning(
                "Поле почтового индекса не найдено"
            )

        await ensure_not_cloudflare(page)

        try:
            result.city_autofilled = await fill_city(
                page,
                str(address["city"]),
            )
        except Exception as exc:
            LOG.warning(
                "Ошибка заполнения города: %s",
                exc,
            )

        try:
            result.street_suggested = await fill_street(
                page,
                str(address["street"]),
                str(address["house_no"]),
            )
        except Exception as exc:
            LOG.warning(
                "Ошибка заполнения улицы: %s",
                exc,
            )

        await page.wait_for_timeout(1500)

        try:
            verification = await verify_address_fields(
                page,
                address,
            )

            result.city_filled = verification["city"]
            result.street_filled = verification["street"]
            result.house_no_filled = verification["house_no"]

            result.diagnostic = {
                "address_verification": verification,
                "network_events": network_events,
            }

            LOG.info(
                "Итоговая проверка адреса: %s",
                verification,
            )

        except Exception as exc:
            LOG.exception(
                "Не удалось проверить адрес: %s",
                exc,
            )

            result.diagnostic = {
                "address_verification_error": str(exc),
                "network_events": network_events,
            }

        # Заказ не оформляем. Только оставляем форму заполненной.
        await page.wait_for_timeout(1500)

        await page.screencast.stop()
        recording_started = False

        if not video_path.exists() or video_path.stat().st_size == 0:
            raise RuntimeError(
                "Запись завершилась, но видеофайл отсутствует или пуст"
            )

        result.video_path = str(video_path)
        result.status = "recorded"

        LOG.info(
            "Видео сохранено: %s (%d байт)",
            video_path,
            video_path.stat().st_size,
        )

        if args.no_upload:
            LOG.info(
                "--no-upload: видео оставлено локально, "
                "загрузка и обновление БД пропущены"
            )
            return result

        try:
            with open(video_path, "rb") as f:
                response = requests.post(
                    args.server.rstrip("/") + "/upload",
                    files={
                        "file": (
                            video_path.name,
                            f,
                            "video/webm",
                        )
                    },
                    data={
                        "company_name": company["Name"],
                    },
                    timeout=180,
                )

            response.raise_for_status()
            payload = response.json()

            result.video_url = (
                payload.get("videoUrl")
                or payload.get("video_url")
            )

            if not result.video_url:
                raise RuntimeError(
                    f"API не вернул videoUrl: {payload}"
                )

            updated = update_video_url(
                conn,
                company["Name"],
                result.video_url,
            )

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE companies
                    SET "UpdatedAt" = NOW()
                    WHERE "Id" = %s
                    """,
                    (company["Id"],),
                )

            conn.commit()

            result.status = (
                "uploaded"
                if updated
                else "uploaded_db_unverified"
            )

            LOG.info(
                "Видео загружено: %s",
                result.video_url,
            )

        except Exception as exc:
            conn.rollback()

            result.status = "upload_failed"
            result.error = str(exc)

            LOG.exception(
                "Не удалось загрузить видео для %s. "
                "Локальный файл сохранён: %s",
                company["Name"],
                video_path,
            )

    except CloudflareBlocked as exc:
        result.status = "blocked"
        result.error = str(exc)

        LOG.warning(
            "Компания %s заблокирована проверкой сайта: %s",
            company["Name"],
            exc,
        )

    except Exception as exc:
        result.status = "error"
        result.error = str(exc)

        LOG.exception(
            "Ошибка обработки %s",
            company["Name"],
        )

    finally:
        if recording_started:
            try:
                await page.screencast.stop()
            except Exception as exc:
                LOG.warning(
                    "Не удалось корректно остановить запись: %s",
                    exc,
                )

        if video_path.exists() and video_path.stat().st_size > 0:
            if result.video_path is None:
                result.video_path = str(video_path)

                if result.status == "error":
                    result.status = "recorded_with_error"

        await page.close()

    return result


async def main():
    load_dotenv(ROOT / ".env")
    load_dotenv(TASK_DIR / ".env", override=True)

    args = args_parser()

    args.video_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    args.profile_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    conn = db_connect()
    results: list[dict] = []

    try:
        companies = fetch_companies(
            conn,
            args.company,
            args.limit,
            args.force,
        )

        LOG.info(
            "Компаний для обработки: %d",
            len(companies),
        )

        if args.force:
            LOG.warning(
                "Включён --force: в выборку включены компании "
                "с существующими видео"
            )

        if args.no_upload:
            LOG.warning(
                "Включён --no-upload: видео останется локально. "
                "Загрузка, Task3 enrichment и изменения БД отключены."
            )

        for company in companies:
            address = get_company_address(
                conn,
                company["Id"],
            )

            address_source = "database"

            if not complete(address) and not args.no_upload:
                try:
                    LOG.warning(
                        "Для %s адрес неполный. Запускаю Task3 enrichment.",
                        company["Name"],
                    )

                    run_existing_enrichment(
                        company["Name"]
                    )

                    address = get_company_address(
                        conn,
                        company["Id"],
                    )

                    address_source = "impressum"

                except Exception as exc:
                    LOG.error(
                        "Task3 enrichment failed for %s: %s",
                        company["Name"],
                        exc,
                    )

            elif not complete(address) and args.no_upload:
                LOG.warning(
                    "--no-upload: Task3 enrichment пропущен, "
                    "база данных не изменяется"
                )

            if not complete(address):
                if not args.no_upload:
                    set_company_status(
                        conn,
                        company["Id"],
                        3,
                    )

                results.append(
                    asdict(
                        CompanyResult(
                            company_name=company["Name"],
                            status="address_incomplete",
                            address_source=address_source,
                            error=(
                                "Не удалось получить все поля: "
                                "postcode, city, street, house_no"
                            ),
                        )
                    )
                )

                args.output.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                args.output.write_text(
                    json.dumps(
                        results,
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )

                continue

            async with async_playwright() as playwright:
                ensure_extension(args.extension_dir)

                context = await playwright.chromium.launch_persistent_context(
                    user_data_dir=str(args.profile_dir),
                    headless=False,
                    viewport={
                        "width": 1280,
                        "height": 720,
                    },
                    args=[
                        (
                            "--disable-extensions-except="
                            f"{args.extension_dir.resolve()}"
                        ),
                        (
                            "--load-extension="
                            f"{args.extension_dir.resolve()}"
                        ),
                        "--no-first-run",
                    ],
                )

                try:
                    manifest_path = (
                        args.extension_dir / "manifest.json"
                    )

                    manifest = json.loads(
                        manifest_path.read_text(
                            encoding="utf-8",
                        )
                    )

                    if manifest.get("manifest_version") != 3:
                        raise RuntimeError(
                            "Ожидалось расширение Manifest V3"
                        )

                    if not manifest.get("content_scripts"):
                        raise RuntimeError(
                            "В QWFV отсутствуют content_scripts"
                        )

                    LOG.info(
                        "QWFV Manifest V3: найдено content_scripts: %d",
                        len(manifest["content_scripts"]),
                    )

                    res = await record_company(
                        company,
                        address,
                        args,
                        context,
                        conn,
                    )

                    res.address_source = address_source

                    results.append(asdict(res))

                finally:
                    await context.close()

            args.output.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            args.output.write_text(
                json.dumps(
                    results,
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            if (
                results[-1]["status"] in ("error", "blocked")
                and args.stop_on_first
            ):
                break

    finally:
        conn.close()

    args.output.write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    LOG.info(
        "Готово. Результаты: %s",
        args.output,
    )


if __name__ == "__main__":
    asyncio.run(main())
