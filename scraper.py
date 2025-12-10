import argparse
import json
import re
import time
import os
import random
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager


def start_browser(headless=True):
    opts = Options()
    if headless:
        opts.add_argument('--headless=new')
    opts.add_argument('--no-sandbox')
    opts.add_argument('--disable-dev-shm-usage')
    opts.add_argument('--disable-gpu')
    opts.add_argument('--window-size=1920,1080')
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=opts)
    return driver


def extract_products_from_html(html, base_url="https://www.walmart.com"):
    soup = BeautifulSoup(html, 'html.parser')
    results = []

    # target carousel containers
    carousels = soup.select('ul[data-testid="carousel-container"]')
    if not carousels:
        # fallback: try product tiles anywhere
        carousels = [soup]

    for carousel in carousels:
        items = carousel.select('li')
        for li in items:
            try:
                tile = li

                # collect data-* attributes from the <li>
                data_attrs = {k: v for k, v in tile.attrs.items() if k.startswith('data-')}

                # basic ids
                item_id = data_attrs.get('data-item-id') or data_attrs.get('data-dca-guid') or data_attrs.get('data-dca-id')

                # link and title
                a = tile.find('a', href=True)
                href = urljoin(base_url, a['href']) if a else None
                link_identifier = a.get('link-identifier') if a else None

                title_tag = tile.find(lambda t: t.name == 'h3' and (t.get('data-automation-id') == 'product-title' or True))
                title = title_tag.get_text(strip=True) if title_tag else None

                # image (src, srcset, alt)
                img = tile.find('img', attrs={'data-testid': 'productTileImage'}) or tile.find('img')
                img_src = None
                img_srcset = None
                img_alt = None
                if img:
                    img_src = img.get('src') or img.get('data-src')
                    img_srcset = img.get('srcset')
                    img_alt = img.get('alt')

                # badge (Deal, Clearance, etc.)
                badge_el = tile.select_one('[data-testid="badgeTagComponent"]')
                badge = badge_el.get_text(strip=True) if badge_el else None

                # button aria-labels (favorite, add-to-cart, options)
                heart_btn = tile.select_one('[data-automation-id="heart-item"]')
                heart_aria = heart_btn.get('aria-label') if heart_btn else None
                add_btn = tile.select_one('[data-automation-id="add-to-cart"]') or tile.select_one('[data-automation-id="add-to-cart-btn"]')
                add_aria = add_btn.get('aria-label') if add_btn else None
                options_a = tile.select_one('a[aria-label^="Options"], a[aria-label*="Options -"]')
                options_href = urljoin(base_url, options_a['href']) if options_a and options_a.get('href') else None

                # price info
                price_now = None
                price_was = None
                price_range = None
                # explicit selectors used on Walmart tiles
                main_price_el = tile.select_one('[data-test-id="gpt-main-price-display"]')
                if main_price_el:
                    price_now = main_price_el.get_text(separator=' ', strip=True)

                was_el = tile.select_one('[data-test-id="gpt-was-price-value"]')
                if was_el:
                    price_was = was_el.get_text(strip=True)

                range_el = tile.select_one('[data-test-id="gpt-price-range-string"]')
                if range_el:
                    price_range = range_el.get_text(strip=True)

                # fallback: search textual price container for $ amounts
                if not price_now:
                    price_container = tile.select_one('[data-automation-id="product-price"]')
                    if price_container:
                        text = price_container.get_text(separator=' ', strip=True)
                        prices = re.findall(r"\$\s*[\d,]+(?:\.\d{1,2})?", text)
                        if prices:
                            price_now = price_now or prices[0]
                            if len(prices) > 1:
                                price_was = price_was or prices[1]

                result = {
                    'item_id': item_id,
                    'data_attrs': data_attrs,
                    'title': title,
                    'url': href,
                    'link_identifier': link_identifier,
                    'image_src': img_src,
                    'image_srcset': img_srcset,
                    'image_alt': img_alt,
                    'badge': badge,
                    'heart_aria_label': heart_aria,
                    'add_aria_label': add_aria,
                    'options_url': options_href,
                    'price_now': price_now,
                    'price_was': price_was,
                    'price_range': price_range,
                }
                results.append(result)
            except Exception:
                continue

    return results


def scrape(url, headless=True, wait=3):
    driver = start_browser(headless=headless)
    try:
        driver.get(url)
        # wait for content to load
        # wait until at least one carousel li is present (or timeout)
        try:
            WebDriverWait(driver, max(10, wait)).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'ul[data-testid="carousel-container"] li'))
            )
        except Exception:
            # not fatal; continue and try to parse what we have
            pass

        # collect HTML for all carousels, attempting to scroll them to trigger lazy-load
        carousel_els = driver.find_elements(By.CSS_SELECTOR, 'ul[data-testid="carousel-container"]')
        html_parts = []
        for idx, cel in enumerate(carousel_els):
            try:
                # try to progressively scroll the carousel to load images/items
                try:
                    scroll_width = driver.execute_script("return arguments[0].scrollWidth", cel) or 0
                    step = 300
                    pos = 0
                    while pos <= scroll_width:
                        driver.execute_script("arguments[0].scrollLeft = arguments[1]", cel, pos)
                        time.sleep(0.15)
                        pos += step
                except Exception:
                    # ignore scrolling errors
                    pass

                html_parts.append(cel.get_attribute('outerHTML'))
            except Exception:
                continue

        if html_parts:
            html = '<div>' + '\n'.join(html_parts) + '</div>'
        else:
            # fallback to full page source
            html = driver.page_source

        products = extract_products_from_html(html, base_url=url)
        return products
    finally:
        driver.quit()


def fetch_detail_requests(url, headers=None, timeout=10):
    headers = headers or {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    try:
        r = requests.get(url, headers=headers, timeout=timeout)
        r.raise_for_status()
        return r.text
    except Exception:
        return None


def fetch_detail_selenium(url, headless=True, wait=3):
    driver = start_browser(headless=headless)
    try:
        driver.get(url)
        time.sleep(wait)
        return driver.page_source
    finally:
        driver.quit()


def parse_product_detail(html, url=None):
    soup = BeautifulSoup(html, 'html.parser')
    data = {}
    # title
    title = None
    h1 = soup.find('h1')
    if h1:
        title = h1.get_text(strip=True)
    else:
        meta_title = soup.find('meta', {'property': 'og:title'})
        if meta_title and meta_title.get('content'):
            title = meta_title.get('content')
    data['title'] = title

    # description
    desc = None
    # common selectors
    desc_sel = [
        '[data-automation-id="product-description"]',
        '[data-automation-id="about"]',
        '#product-overview',
        '[itemprop="description"]',
        'meta[name="description"]'
    ]
    for sel in desc_sel:
        el = soup.select_one(sel)
        if el:
            if el.name == 'meta':
                desc = el.get('content')
            else:
                desc = el.get_text(separator=' ', strip=True)
            break
    data['description'] = desc

    # price
    price = None
    price_selectors = ['[data-automation-id="product-price"]', '[itemprop="price"]', '.price-characteristic']
    for sel in price_selectors:
        el = soup.select_one(sel)
        if el:
            price = el.get_text(separator=' ', strip=True)
            break
    if not price:
        text = soup.get_text(separator=' ', strip=True)
        m = re.search(r"\$\s*[\d,]+(?:\.\d{1,2})?", text)
        if m:
            price = m.group(0)
    data['price'] = price

    # rating and reviews count
    rating = None
    reviews = None
    r_el = soup.select_one('[itemprop="ratingValue"]') or soup.select_one('.stars')
    if r_el:
        rating = r_el.get_text(strip=True)
    rv = soup.select_one('[itemprop="reviewCount"]')
    if rv:
        reviews = rv.get_text(strip=True)
    data['rating'] = rating
    data['reviews_count'] = reviews

    # images
    imgs = []
    # try hero image selectors
    for sel in ['[data-testid="hero-image"] img', 'img[itemprop="image"]', 'img']:
        for img in soup.select(sel):
            src = img.get('src') or img.get('data-src') or img.get('data-image-src') or img.get('data-uwm')
            if src and src not in imgs:
                imgs.append(src)
    data['images'] = imgs

    # sku / identifiers
    sku = None
    sku_el = soup.select_one('[data-automation-id="product-code"]') or soup.find(text=re.compile(r"Item #|SKU|UPC|model"))
    if sku_el:
        if hasattr(sku_el, 'get'):
            sku = sku_el.get_text(strip=True)
        else:
            sku = sku_el.strip()
    data['sku'] = sku

    # url
    data['url'] = url
    return data


def follow_and_fetch_details(products, max_products=None, concurrency=4, delay=1, headless=True, resume_file=None, output_jsonl='details.jsonl'):
    # Build URL list
    urls = [p.get('url') for p in products if p.get('url')]
    if max_products:
        urls = urls[:max_products]

    # resume: read existing jsonl to skip
    seen = set()
    if resume_file and os.path.exists(resume_file):
        with open(resume_file, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    obj = json.loads(line)
                    if obj.get('url'):
                        seen.add(obj['url'])
                except Exception:
                    continue

    # open output file for append
    out_f = open(output_jsonl, 'a', encoding='utf-8')

    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}

    def worker(url):
        if not url:
            return None
        if url in seen:
            return None
        # try requests
        html = fetch_detail_requests(url, headers=headers, timeout=10)
        parsed = None
        if html:
            parsed = parse_product_detail(html, url=url)
        # if key fields missing, fallback to selenium
        if not parsed or (not parsed.get('description') and not parsed.get('images')):
            html2 = fetch_detail_selenium(url, headless=headless, wait=2)
            if html2:
                parsed = parse_product_detail(html2, url=url)

        # write result
        if parsed:
            out_f.write(json.dumps(parsed, ensure_ascii=False) + '\n')
            out_f.flush()
            # add small random delay
            time.sleep(delay + random.random() * 0.5)
            return parsed
        return None

    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = {ex.submit(worker, u): u for u in urls}
        results = []
        for fut in as_completed(futures):
            try:
                res = fut.result()
                if res:
                    results.append(res)
            except Exception:
                continue

    out_f.close()
    return results


def main():
    parser = argparse.ArgumentParser(description='Walmart product carousel scraper')
    parser.add_argument('url', nargs='?', default='https://www.walmart.com/', help='Page URL to scrape')
    parser.add_argument('--headless', action='store_true', help='Run browser headless')
    parser.add_argument('--wait', type=int, default=3, help='Seconds to wait for page load')
    parser.add_argument('--json', dest='json_out', help='Save results to JSON file')
    parser.add_argument('--csv', dest='csv_out', help='Save results to CSV file')
    parser.add_argument('--follow-details', action='store_true', help='Follow product URLs and scrape detail pages')
    parser.add_argument('--max-products', type=int, help='Maximum number of product details to fetch')
    parser.add_argument('--concurrency', type=int, default=4, help='Number of concurrent workers for detail scraping')
    parser.add_argument('--delay', type=float, default=1.0, help='Base delay (seconds) between detail requests')
    parser.add_argument('--resume-file', help='Path to resume JSONL file to skip already scraped details')
    parser.add_argument('--details-json', default='details.jsonl', help='Output JSONL file for product details')
    parser.add_argument('--details-csv', help='Optional CSV output for details')
    args = parser.parse_args()

    print(f"Scraping: {args.url}")
    products = scrape(args.url, headless=args.headless, wait=args.wait)

    print(f"Found {len(products)} product tiles")

    if args.json_out:
        with open(args.json_out, 'w', encoding='utf-8') as f:
            json.dump(products, f, ensure_ascii=False, indent=2)
        print(f"Saved to {args.json_out}")
    else:
        print(json.dumps(products, ensure_ascii=False, indent=2))

    if args.csv_out:
        try:
            import csv
            # pick fields to write (flattened)
            fieldnames = [
                'item_id', 'title', 'url', 'link_identifier', 'image_src', 'image_alt', 'badge',
                'price_now', 'price_was', 'price_range', 'heart_aria_label', 'add_aria_label', 'options_url'
            ]
            with open(args.csv_out, 'w', newline='', encoding='utf-8') as cf:
                writer = csv.DictWriter(cf, fieldnames=fieldnames)
                writer.writeheader()
                for p in products:
                    row = {k: p.get(k) for k in fieldnames}
                    writer.writerow(row)
            print(f"Saved CSV to {args.csv_out}")
        except Exception as e:
            print(f"Failed to write CSV: {e}")

        if args.follow_details:
            print(f"Following details for up to {args.max_products or 'all'} products (concurrency={args.concurrency})")
            details = follow_and_fetch_details(
                products,
                max_products=args.max_products,
                concurrency=args.concurrency,
                delay=args.delay,
                headless=args.headless,
                resume_file=args.resume_file,
                output_jsonl=args.details_json,
            )
            print(f"Fetched {len(details)} details (appended to {args.details_json})")

            # optional CSV export for details
            if args.details_csv:
                try:
                    import csv as _csv
                    keys = ['url', 'title', 'price', 'rating', 'reviews_count', 'sku', 'images', 'description']
                    with open(args.details_csv, 'w', newline='', encoding='utf-8') as cf:
                        writer = _csv.DictWriter(cf, fieldnames=keys)
                        writer.writeheader()
                        for d in details:
                            row = {k: d.get(k) for k in keys}
                            # serialize lists
                            if isinstance(row.get('images'), list):
                                row['images'] = json.dumps(row['images'], ensure_ascii=False)
                            writer.writerow(row)
                    print(f"Saved details CSV to {args.details_csv}")
                except Exception as e:
                    print(f"Failed to write details CSV: {e}")


if __name__ == '__main__':
    main()
