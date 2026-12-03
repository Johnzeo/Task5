from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shutil
import socket
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from playwright.async_api import async_playwright, BrowserContext, Page

LOG = logging.getLogger("magento_cart_agent")

                                                                           
                                                                                     
CURRENT_URL = ""
CDP_URL = ""


def parse_args() -> argparse.Namespace:
    """Load an optional env file before argparse evaluates environment defaults."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--env-file", default=".env")
    pre_args, _ = pre.parse_known_args()
    load_dotenv(pre_args.env_file, override=False)

    parser = argparse.ArgumentParser(
        description="Use Browser-Use + DeepSeek to add a product to a shop cart and capture checkout."
    )
    parser.add_argument("--urls", default="urls.txt", help="Text file with one shop URL per line.")
    parser.add_argument("--llm", choices=["auto", "deepseek"], default="auto")
    parser.add_argument("--model", default=os.getenv("DEEPSEEK_MODEL", "deepseek-flash"))
    parser.add_argument("--api-key", default=os.getenv("DEEPSEEK_API_KEY"))
    parser.add_argument("--cdp-port", type=int, default=0, help="CDP port; 0 selects a free port.")
    parser.add_argument("--profile-dir", default=None)
    parser.add_argument("--channel", choices=["chrome", "msedge"], default=None)
    parser.add_argument("--executable-path", default=None)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--proxy", default=os.getenv("MAGENTO_PROXY"))
    parser.add_argument("--user-agent", default=os.getenv("MAGENTO_USER_AGENT"))
    parser.add_argument("--cookies", default=None, help="JSON file containing Playwright cookies.")
    parser.add_argument("--stealth-js", default=None, help="Optional JS file added with add_init_script.")
    parser.add_argument("--max-steps", type=int, default=int(os.getenv("MAGENTO_MAX_STEPS", "25")))
    parser.add_argument("--timeout", type=int, default=int(os.getenv("MAGENTO_TIMEOUT", "240")))
    parser.add_argument("--stop-on-success", action="store_true")
    parser.add_argument("--screenshot-dir", default="checkout_screenshots")
    parser.add_argument("--output", default="results.json")
    parser.add_argument("--viewport-width", type=int, default=1440)
    parser.add_argument("--viewport-height", type=int, default=1000)
    return parser.parse_args()


def normalize_url(value: str) -> str:
    value = value.strip()
    if not value:
        return value
    return value if "://" in value else "https://" + value


def read_urls(path: str) -> list[str]:
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"URL input file not found: {source.resolve()}")
    urls = []
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        urls.append(normalize_url(line))
    return urls


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def wait_for_cdp(port: int, timeout: float = 20.0) -> str:
    """Poll the Chromium DevTools endpoint until it is ready."""
    import urllib.request

    url = f"http://127.0.0.1:{port}/json/version"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as response:
                if response.status == 200:
                    return f"http://127.0.0.1:{port}"
        except Exception:
            await asyncio.sleep(0.25)
    raise TimeoutError(f"Chromium CDP endpoint did not become ready: {url}")


def host_matches(candidate_url: str, target_url: str) -> bool:
    candidate = (urlparse(candidate_url).hostname or "").lower().rstrip(".")
    target = (urlparse(target_url).hostname or "").lower().rstrip(".")
    if not candidate or not target:
        return False
    return candidate == target or candidate.endswith("." + target) or target.endswith("." + candidate)


async def build_tools():
    """Create the Browser-Use 1.0 custom tool set."""
    from browser_use import Tools

    tools = Tools()

    @tools.action(
        "Verify the Magento shopping cart. Reads mage-cache-storage from the current "
        "shop's localStorage and reports whether an item is in the cart. Call this as "
        "a tool/function, not as Python code."
    )
    async def verify_magento_cart() -> str:
        if not CDP_URL or not CURRENT_URL:
            return json.dumps({"found": False, "in_cart": False, "error": "CDP is not ready"})
        pw = await async_playwright().start()
        browser = None
        try:
            browser = await pw.chromium.connect_over_cdp(CDP_URL)
            pages: list[Page] = []
            for context in browser.contexts:
                pages.extend(context.pages)

            for page in reversed(pages):
                if not host_matches(page.url, CURRENT_URL):
                    continue
                try:
                    state = await page.evaluate("""() => {
                        const raw = localStorage.getItem('mage-cache-storage');
                        if (raw === null) return { found: false };
                        let data;
                        try { data = JSON.parse(raw); }
                        catch (e) { return { found: true, parse_error: String(e) }; }
                        const cart = data && data.cart ? data.cart : {};
                        const items = Array.isArray(cart.items) ? cart.items : [];
                        const summary = Number(cart.summary_count || 0);
                        return {
                            found: true,
                            summary_count: summary,
                            items_count: items.length,
                            subtotalAmount: cart.subtotalAmount ?? null,
                            items: items.slice(0, 10).map(x => ({
                                product_name: x.product_name || x.name || null,
                                qty: x.qty ?? null,
                                sku: x.product_sku || x.sku || null
                            }))
                        };
                    }""")
                    if not state.get("found"):
                        continue
                    summary = int(state.get("summary_count") or 0)
                    count = int(state.get("items_count") or 0)
                    state["in_cart"] = summary > 0 or count > 0
                    state["host"] = urlparse(page.url).hostname
                    return json.dumps(state, ensure_ascii=False)
                except Exception as exc:
                    LOG.debug("Cart read failed on %s: %s", page.url, exc)
            return json.dumps({
                "found": False,
                "in_cart": False,
                "summary_count": 0,
                "items_count": 0,
                "reason": "mage-cache-storage was not found on a page belonging to the current host",
                "current_url": CURRENT_URL,
            }, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"found": False, "in_cart": False, "error": str(exc)}, ensure_ascii=False)
        finally:
            if browser:
                try:
                    await browser.close()                                                       
                except Exception:
                    pass
            await pw.stop()

    return tools


def task_prompt(url: str) -> str:
    return f"""
You are an autonomous shopping-site browser agent. The current target shop is: {url}

Your task is to inspect this unfamiliar shop, add one ordinary product to its cart,
verify the cart where applicable, and reach the delivery/shipping address form.
Do not place an order and do not enter or submit personal/payment data.

Follow these steps in order:
1. DETECT AND INSPECT. Determine the shop platform (Magento, Shopify, WooCommerce,
   Shopware, JTL, another platform, or unknown) and inspect the page you actually
   landed on (homepage, category, product, search, cart, CMS, or error page).
   Do not assume the URL's page type. Look for Cloudflare indicators such as
   "Just a moment…", "Attention Required", CAPTCHA/challenge pages, or access denied.
   If Cloudflare or a hard CAPTCHA/login wall blocks progress, report it and stop.
   Do not try to bypass CAPTCHA or anti-bot controls.
2. OVERLAYS. Dismiss cookie/consent banners, newsletter popups, age/region gates,
   and chat overlays where possible. Prefer "Accept all", "Alle akzeptieren",
   or "Alles akzeptieren". Re-check after navigation. Do not submit personal data.
3. FIND A PRODUCT. If on a product page, use that product. If on a listing or
   homepage, open a suitable ordinary product. Select required options such as
   size or color. Avoid subscriptions, bundles with unusual commitments, and
   obviously regulated goods. If the site requires login or cannot offer a
   purchasable product without personal information, report the blocker.
4. ADD TO CART. Use the site's normal Add to Cart action.
5. VERIFY. If the platform is Magento, call verify_magento_cart as a tool/function
   call (not as Python code). Only report a verified Magento cart when the tool
   returns in_cart: true. If the platform is not Magento, the missing Magento
   storage is expected: report the detected platform and the site's visible
   cart confirmation honestly; do not claim Magento verification.
6. CHECKOUT. After a successful add-to-cart, open the cart and proceed to checkout.
   Reach the delivery/shipping address form showing fields such as email, name,
   street, ZIP/postcode, city, country, and phone. Do not fill any field and do
   not submit the form. Scroll the form into view and leave the browser there.
7. FINAL REPORT. State platform, whether Cloudflare blocked access, whether the
   product was added, verification result, and checkout form status.

Important: do not invent results. Do not repeatedly retry a blocked action.
""".strip()


async def read_platform_and_blockers(page: Page, context: BrowserContext) -> dict[str, Any]:
    try:
        info = await page.evaluate("""() => {
            const html = (document.documentElement?.innerHTML || '').toLowerCase();
            const text = (document.body?.innerText || '').slice(0, 12000).toLowerCase();
            const title = document.title || '';
            const cookies = document.cookie || '';
            const markers = [];
            if (window.Shopify || html.includes('cdn.shopify.com') || html.includes('shopify')) markers.push('shopify');
            if (html.includes('woocommerce') || html.includes('/wp-content/') || html.includes('/wp-json/')) markers.push('woocommerce');
            if (window.shopware || html.includes('shopware')) markers.push('shopware');
            if (html.includes('jtl-') || html.includes('jtlshop')) markers.push('jtl');
            if (html.includes('mage-cache-storage') || html.includes('magento')) markers.push('magento');
            const cf = /just a moment|attention required|checking your browser|cloudflare|verify you are human/.test(title.toLowerCase() + ' ' + text)
                || !!document.querySelector('#challenge-form, #challenge-running, [name="cf-turnstile-response"]');
            return { title, markers, cloudflare_text: cf, body_excerpt: (document.body?.innerText || '').slice(0, 600) };
        }""")
    except Exception as exc:
        info = {"title": "", "markers": [], "cloudflare_text": False, "inspection_error": str(exc)}

    cookie_names = []
    try:
        cookie_names = [c.get("name", "") for c in await context.cookies()]
    except Exception:
        pass
    cf_cookie = any(name.lower() in {"__cf_bm", "cf_clearance"} for name in cookie_names)
    markers = info.get("markers", [])
    platform = next((p for p in ["magento", "shopify", "woocommerce", "shopware", "jtl"] if p in markers), "unknown")
                                                                              
                                                                             
    cloudflare_challenge = bool(info.get("cloudflare_text"))
    return {
        "platform": platform,
        "platform_markers": markers,
        "cloudflare": cloudflare_challenge,
        "cloudflare_markers": {
            "page_text_or_challenge": cloudflare_challenge,
            "cloudflare_cookie": cf_cookie,
        },
        "page_title": info.get("title", ""),
        "body_excerpt": info.get("body_excerpt", ""),
    }


async def independent_cart_read(
    context: BrowserContext, target_url: str, platform: str = "unknown"
) -> dict[str, Any]:
    """Independently inspect supported cart APIs/storage on the target shop.

    Magento uses the assignment-required mage-cache-storage key. Shopify and
    WooCommerce use their storefront cart endpoints. Other platforms are
    deliberately reported as unverified rather than guessed from page text.
    """
    for page in reversed(context.pages):
        if not host_matches(page.url, target_url):
            continue
        try:
            if platform == "magento":
                data = await page.evaluate("""() => {
                    const raw = localStorage.getItem('mage-cache-storage');
                    if (raw === null) return { found: false };
                    const parsed = JSON.parse(raw);
                    const cart = parsed?.cart || {};
                    const items = Array.isArray(cart.items) ? cart.items : [];
                    return {
                        found: true,
                        verification_method: 'magento_mage_cache_storage',
                        summary_count: Number(cart.summary_count || 0),
                        items_count: items.length,
                        subtotalAmount: cart.subtotalAmount ?? null,
                        items: items.slice(0, 10).map(x => ({
                            product_name: x.product_name || x.name || null,
                            qty: x.qty ?? null,
                            sku: x.product_sku || x.sku || null
                        }))
                    };
                }""")
                if data.get("found"):
                    data["in_cart"] = data.get("summary_count", 0) > 0 or data.get("items_count", 0) > 0
                    return data

            elif platform == "shopify":
                data = await page.evaluate("""async () => {
                    try {
                        const response = await fetch('/cart.js', {
                            credentials: 'same-origin',
                            headers: { 'Accept': 'application/json' }
                        });
                        if (!response.ok) return { found: false, http_status: response.status };
                        const cart = await response.json();
                        const items = Array.isArray(cart.items) ? cart.items : [];
                        return {
                            found: true,
                            verification_method: 'shopify_cart_ajax_api',
                            summary_count: Number(cart.item_count || 0),
                            items_count: items.length,
                            subtotalAmount: cart.total_price ?? null,
                            items: items.slice(0, 10).map(x => ({
                                product_name: x.product_title || x.title || null,
                                qty: x.quantity ?? null,
                                sku: x.sku || null
                            }))
                        };
                    } catch (error) {
                        return { found: false, error: String(error) };
                    }
                }""")
                if data.get("found"):
                    data["in_cart"] = data.get("summary_count", 0) > 0 or data.get("items_count", 0) > 0
                    return data

            elif platform == "woocommerce":
                data = await page.evaluate("""async () => {
                    try {
                        const response = await fetch('/wp-json/wc/store/v1/cart', {
                            credentials: 'same-origin',
                            headers: { 'Accept': 'application/json' }
                        });
                        if (!response.ok) return { found: false, http_status: response.status };
                        const cart = await response.json();
                        const items = Array.isArray(cart.items) ? cart.items : [];
                        return {
                            found: true,
                            verification_method: 'woocommerce_store_api',
                            summary_count: Number(cart.items_count || 0),
                            items_count: items.length,
                            subtotalAmount: cart.totals?.total_items ?? null,
                            items: items.slice(0, 10).map(x => ({
                                product_name: x.name || null,
                                qty: x.quantity ?? null,
                                sku: x.sku || null
                            }))
                        };
                    } catch (error) {
                        return { found: false, error: String(error) };
                    }
                }""")
                if data.get("found"):
                    data["in_cart"] = data.get("summary_count", 0) > 0 or data.get("items_count", 0) > 0
                    return data

        except Exception as exc:
            LOG.debug("Independent %s cart read failed on %s: %s", platform, page.url, exc)
            return {
                "found": False,
                "in_cart": None,
                "verification_method": None,
                "reason": f"Independent cart inspection failed: {type(exc).__name__}: {exc}",
            }

    return {
        "found": False,
        "in_cart": None,
        "verification_method": None,
        "reason": f"No supported independent cart data found for platform '{platform}'.",
    }


async def find_checkout_screenshot(
    context: BrowserContext, target_url: str, screenshot_dir: Path, index: int
) -> str | None:
    """Save a screenshot only from a page that looks like a real checkout page."""
    candidates: list[tuple[Page, dict[str, Any]]] = []

    checkout_parts = (
        "checkout", "onepage", "kasse", "cassa", "order",
        "bestellung", "commande", "checkoutnow",
    )

    for page in context.pages:
        if not host_matches(page.url, target_url):
            continue

        lower_url = page.url.lower()
        if not any(part in lower_url for part in checkout_parts):
            continue

        try:
            evidence = await page.evaluate("""() => {
                const text = (document.body?.innerText || '').toLowerCase();
                const form = document.querySelector(
                    '#co-shipping-form, form[name="checkout"], ' +
                    '[data-step="shipping"], .checkout-shipping-address'
                );
                const visibleInputs = [...document.querySelectorAll('input, select')]
                    .filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0;
                    });
                const addressWords = [
                    'street', 'postcode', 'postal code', 'zip code', 'city',
                    'shipping address', 'delivery address', 'straße', 'strasse',
                    'plz', 'versandadresse', 'lieferadresse', 'adresse',
                    'postleitzahl', 'stadt'
                ];
                return {
                    hasForm: !!form,
                    hasAddressText: addressWords.some(word => text.includes(word)),
                    inputCount: visibleInputs.length
                };
            }""")

                                                                                  
            if not evidence["hasForm"] and not (
                evidence["hasAddressText"] and evidence["inputCount"] >= 4
            ):
                continue

            candidates.append((page, evidence))
        except Exception as exc:
            LOG.debug("Checkout inspection failed on %s: %s", page.url, exc)

    if not candidates:
        LOG.warning(
            "No verified checkout shipping form found for %s; screenshot not saved.",
            target_url,
        )
        return None

                                                                                      
    page, _evidence = candidates[-1]

    try:
        await page.bring_to_front()
        await page.wait_for_timeout(1000)

        filename = f"{index:02d}_{urlparse(target_url).netloc.replace(':', '_')}.png"
        screenshot_path = screenshot_dir / filename
        await page.screenshot(path=str(screenshot_path), full_page=True)

        LOG.info("Verified checkout screenshot saved: %s", screenshot_path)
        return str(screenshot_path)
    except Exception as exc:
        LOG.warning("Checkout screenshot failed for %s: %s", target_url, exc)
        return None


async def launch_context(playwright, args: argparse.Namespace, profile_dir: str, port: int):
    launch_args = [
        f"--remote-debugging-port={port}",
        "--remote-allow-origins=*",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    proxy = None
    if args.proxy:
        proxy = {"server": args.proxy}
    options: dict[str, Any] = {
        "user_data_dir": profile_dir,
        "headless": args.headless,
        "args": launch_args,
        "viewport": {"width": args.viewport_width, "height": args.viewport_height},
        "proxy": proxy,
    }
    if args.channel:
        options["channel"] = args.channel
    if args.executable_path:
        options["executable_path"] = args.executable_path
    if args.user_agent:
        options["user_agent"] = args.user_agent

    context = await playwright.chromium.launch_persistent_context(**options)
    if args.cookies:
        cookie_data = json.loads(Path(args.cookies).read_text(encoding="utf-8"))
        if isinstance(cookie_data, dict):
            cookie_data = cookie_data.get("cookies", [])
        if cookie_data:
            await context.add_cookies(cookie_data)
    if args.stealth_js:
        await context.add_init_script(Path(args.stealth_js).read_text(encoding="utf-8"))
    return context


async def process_url(
    index: int,
    url: str,
    args: argparse.Namespace,
    playwright,
    tools,
    screenshot_dir: Path,
) -> dict[str, Any]:
    global CURRENT_URL, CDP_URL
    CURRENT_URL = url
    port = args.cdp_port or free_port()
    CDP_URL = f"http://127.0.0.1:{port}"

    temporary_profile = args.profile_dir is None
    profile_dir = args.profile_dir or tempfile.mkdtemp(prefix="browseragent-profile-")
    result: dict[str, Any] = {
        "url": url,
        "platform": "unknown",
        "cloudflare": False,
        "status": "started",
        "agent_success": False,
        "task_success": False,
        "error": None,
        "final_result": None,
        "cart": None,
        "screenshot": None,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }

    context = None
    browser_use_browser = None
    try:
        context = await launch_context(playwright, args, profile_dir, port)
        CDP_URL = await wait_for_cdp(port)
        page = context.pages[0] if context.pages else await context.new_page()

        cloudflare_responses: list[dict[str, Any]] = []
        page.on("response", lambda response: cloudflare_responses.append({
            "status": response.status,
            "url": response.url,
            "server": response.headers.get("server", ""),
        }) if response.status == 403 and "cloudflare" in response.headers.get("server", "").lower() else None)

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(1200)
        except Exception as exc:
            result["navigation_error"] = str(exc)

        initial = await read_platform_and_blockers(page, context)
        result.update({k: initial[k] for k in ("platform", "platform_markers", "cloudflare", "cloudflare_markers", "page_title") if k in initial})
        if cloudflare_responses:
            result["cloudflare"] = True
            result["cloudflare_http_403"] = cloudflare_responses

        if result["cloudflare"]:
            result["status"] = "blocked_by_cloudflare"
            result["final_result"] = "Cloudflare protection detected before agent run."
            return result

                                                                                  
        from browser_use import Agent, Browser
        browser_use_browser = Browser(cdp_url=CDP_URL, keep_alive=True)
        agent = Agent(
            task=task_prompt(url),
            llm=f"deepseek:{args.model}",
            browser=browser_use_browser,
            tools=tools,
        )
        agent_result = await agent.run(max_steps=args.max_steps, timeout=args.timeout)
        try:
            final_result = agent_result.final_result()
        except Exception:
            final_result = str(agent_result)
        result["final_result"] = final_result
        result["agent_success"] = bool(getattr(agent_result, "success", False))
        result["agent_status"] = str(getattr(agent_result, "status", "unknown"))
        if getattr(agent_result, "error", None):
            result["error"] = str(agent_result.error)

                                                                              
        result["cart"] = await independent_cart_read(context, url, result["platform"])
        if result["platform"] in {"magento", "shopify", "woocommerce"}:
            verified = result["cart"].get("in_cart") is True
            result["status"] = "cart_verified" if verified else "cart_not_verified"
        elif result["platform"] != "unknown":
            result["status"] = "cart_unverified_platform"
        else:
                                                                  
            latest_page = context.pages[-1] if context.pages else page
            latest = await read_platform_and_blockers(latest_page, context)
            result["platform"] = latest["platform"]
            result["platform_markers"] = latest["platform_markers"]
            result["cloudflare"] = latest["cloudflare"]
            result["status"] = "cloudflare_detected" if latest["cloudflare"] else (
                "cart_unverified_platform" if latest["platform"] != "unknown" else "completed_unclassified"
            )

        result["screenshot"] = await find_checkout_screenshot(context, url, screenshot_dir, index)
        if result["screenshot"] and result["status"] in {
            "cart_verified", "cart_unverified_platform", "completed_unclassified"
        }:
            result["status"] = "checkout_screenshot_saved"
        result["task_success"] = bool(
            result["cart"].get("in_cart") is True
            or (result["agent_success"] and result["screenshot"] is not None)
        )
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        return result

    except Exception as exc:
        LOG.exception("Failed processing %s", url)
        result["status"] = "error"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        return result
    finally:
        if browser_use_browser:
            try:
                await browser_use_browser.stop()
            except Exception:
                pass
        if context:
            try:
                await context.close()
            except Exception:
                pass
        if temporary_profile:
            shutil.rmtree(profile_dir, ignore_errors=True)


async def async_main(args: argparse.Namespace) -> int:
    if not args.api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is missing. Set it in .env or pass --api-key.")
    if args.llm not in ("auto", "deepseek"):
        raise ValueError("This project currently supports DeepSeek only.")

    urls = read_urls(args.urls)
    if not urls:
        LOG.warning("No URLs found in %s", args.urls)
        return 0

    screenshot_dir = Path(args.screenshot_dir)
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    tools = await build_tools()
    results: list[dict[str, Any]] = []

    async with async_playwright() as playwright:
        for index, url in enumerate(urls, start=1):
            LOG.info("[%d/%d] Processing %s", index, len(urls), url)
            result = await process_url(index, url, args, playwright, tools, screenshot_dir)
            results.append(result)
            Path(args.output).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            LOG.info("[%d/%d] Result: %s", index, len(urls), result["status"])
            if args.stop_on_success and result.get("task_success"):
                LOG.info("--stop-on-success: stopping after the first successful shopping workflow.")
                break

    Path(args.output).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    args = parse_args()
    try:
        raise SystemExit(asyncio.run(async_main(args)))
    except KeyboardInterrupt:
        LOG.warning("Interrupted by user.")
        raise SystemExit(130)


if __name__ == "__main__":
    main()
