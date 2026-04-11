import asyncio
import re
import json
import urllib.request
import urllib.parse

# ── Strategy 1: Google Places API (most reliable) ────────────────────────────

def scrape_via_places_api(query: str, api_key: str, max_reviews: int = 40) -> dict:
    """
    Use Google Places API to fetch place details and reviews.
    Free tier: $0 up to $200/month credit (~2800 detail lookups free per month).
    Get key at: console.cloud.google.com → Places API
    """
    try:
        # Step 1: Find Place ID
        find_url = (
            "https://maps.googleapis.com/maps/api/place/findplacefromtext/json?"
            + urllib.parse.urlencode({
                "input": query,
                "inputtype": "textquery",
                "fields": "place_id,name,rating,user_ratings_total",
                "key": api_key,
            })
        )
        with urllib.request.urlopen(find_url, timeout=10) as r:
            find_data = json.loads(r.read())

        candidates = find_data.get("candidates", [])
        if not candidates:
            return {"error": "Place not found via Places API", "reviews": []}

        place = candidates[0]
        place_id = place["place_id"]
        place_name = place.get("name", query)
        overall_rating = place.get("rating")
        total_count = place.get("user_ratings_total")

        # Step 2: Get reviews (Places API returns up to 5 reviews max — limitation)
        detail_url = (
            "https://maps.googleapis.com/maps/api/place/details/json?"
            + urllib.parse.urlencode({
                "place_id": place_id,
                "fields": "name,rating,user_ratings_total,reviews",
                "reviews_sort": "newest",
                "key": api_key,
            })
        )
        with urllib.request.urlopen(detail_url, timeout=10) as r:
            detail_data = json.loads(r.read())

        raw_reviews = detail_data.get("result", {}).get("reviews", [])
        reviews = []
        for i, r in enumerate(raw_reviews[:max_reviews]):
            reviews.append({
                "id": i,
                "reviewer": r.get("author_name", f"Reviewer {i+1}"),
                "stars": r.get("rating"),
                "text": r.get("text", ""),
                "time_posted": r.get("relative_time_description", ""),
                "reviewer_total_reviews": None,
            })

        return {
            "place_name": place_name,
            "overall_rating": overall_rating,
            "total_review_count": total_count,
            "scraped_count": len(reviews),
            "reviews": reviews,
            "error": None if reviews else "No reviews returned by Places API",
        }

    except Exception as e:
        return {"error": f"Places API error: {e}", "reviews": []}


# ── Strategy 2: Playwright scraper (fallback, less reliable) ─────────────────

async def scrape_playwright(query: str, max_reviews: int = 40) -> dict:
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return {"error": "Playwright not installed. Run: pip install playwright && playwright install chromium", "reviews": []}

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,  # Non-headless is harder to detect
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900},
            locale="en-US",
        )
        await context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
        )
        page = await context.new_page()

        try:
            if query.startswith("http"):
                url = query
            else:
                encoded = urllib.parse.quote_plus(query)
                url = f"https://www.google.com/maps/search/{encoded}"

            print(f"[scraper] → {url}")
            await page.goto(url, wait_until="networkidle", timeout=45000)
            await page.wait_for_timeout(3000)

            # Consent
            for sel in ["button:has-text('Accept all')", "button:has-text('Agree')", "button[aria-label*='Accept']"]:
                try:
                    b = page.locator(sel).first
                    if await b.is_visible(timeout=1500):
                        await b.click()
                        await page.wait_for_timeout(2000)
                        break
                except Exception:
                    pass

            # Click first result if on search page
            try:
                first = page.locator("a[href*='/maps/place/']").first
                if await first.is_visible(timeout=3000):
                    await first.click()
                    await page.wait_for_timeout(4000)
                    print("[scraper] Navigated to place page")
            except Exception:
                pass

            # Place name
            place_name = query
            for sel in ["h1.DUwDvf", "h1"]:
                try:
                    t = await page.locator(sel).first.inner_text(timeout=3000)
                    if t.strip():
                        place_name = t.strip()
                        break
                except Exception:
                    pass

            # Overall rating
            overall_rating = None
            for sel in ["div.F7nice span[aria-hidden='true']", "span.ceNzKf", "div.fontDisplayLarge"]:
                try:
                    t = await page.locator(sel).first.inner_text(timeout=2000)
                    t = t.strip().replace(",", ".")
                    v = float(re.search(r"[\d.]+", t).group())
                    if 1.0 <= v <= 5.0:
                        overall_rating = v
                        break
                except Exception:
                    pass

            # Click Reviews tab
            for sel in ["button[aria-label*='Reviews']", "button[aria-label*='reviews']", "[role='tab']:has-text('Reviews')"]:
                try:
                    b = page.locator(sel).first
                    if await b.is_visible(timeout=3000):
                        await b.click()
                        await page.wait_for_timeout(3000)
                        print("[scraper] Clicked Reviews tab")
                        break
                except Exception:
                    pass

            # Expand "More" and scroll
            for _ in range(3):
                for sel in ["button.w8nwRe", "button[aria-label*='See more']"]:
                    try:
                        btns = page.locator(sel)
                        n = await btns.count()
                        for i in range(min(n, 10)):
                            try:
                                await btns.nth(i).click(timeout=400)
                                await page.wait_for_timeout(100)
                            except Exception:
                                pass
                    except Exception:
                        pass

                for feed_sel in ["div[role='feed']", "div.m6QErb.DxyBCb", "div.m6QErb"]:
                    try:
                        feed = page.locator(feed_sel).first
                        if await feed.is_visible(timeout=800):
                            await feed.evaluate("el => el.scrollTop += 2500")
                            await page.wait_for_timeout(1500)
                            break
                    except Exception:
                        pass

            # Extract using JavaScript — more reliable than Playwright locators
            print("[scraper] Extracting via JS...")
            reviews_raw = await page.evaluate("""() => {
                const results = [];

                // Try feed children
                const feed = document.querySelector('[role="feed"]');
                if (feed) {
                    const items = feed.querySelectorAll(':scope > div');
                    items.forEach((item, idx) => {
                        if (idx >= 50) return;
                        const obj = { id: idx };

                        // Name
                        const nameEl = item.querySelector('.d4r55, .DkEaL, [class*="fontBodyMedium"]:first-child');
                        obj.reviewer = nameEl ? nameEl.innerText.trim() : '';

                        // Stars
                        const starEl = item.querySelector('span[role="img"][aria-label*="star"], span[aria-label*="star"], .kvMYJc');
                        if (starEl) {
                            const label = starEl.getAttribute('aria-label') || '';
                            const m = label.match(/(\d)/);
                            obj.stars = m ? parseInt(m[1]) : null;
                        } else {
                            obj.stars = null;
                        }

                        // Text
                        const textEl = item.querySelector('.wiI7pd, span[jsname="bN97Pc"], .MyEned span');
                        obj.text = textEl ? textEl.innerText.trim() : '';

                        // Time
                        const timeEl = item.querySelector('.rsqaWe, span[class*="ago"]');
                        obj.time_posted = timeEl ? timeEl.innerText.trim() : '';

                        // Reviewer count
                        const cntEl = item.querySelector('.RfnDt span');
                        if (cntEl) {
                            const m = cntEl.innerText.match(/(\d+)/);
                            obj.reviewer_total_reviews = m ? parseInt(m[1]) : null;
                        } else {
                            obj.reviewer_total_reviews = null;
                        }

                        if (obj.reviewer || obj.text || obj.stars) {
                            results.push(obj);
                        }
                    });
                }

                // Fallback: look for data-review-id anywhere
                if (results.length === 0) {
                    document.querySelectorAll('[data-review-id]').forEach((item, idx) => {
                        if (idx >= 50) return;
                        const obj = { id: idx };
                        const nameEl = item.querySelector('.d4r55, .DkEaL');
                        obj.reviewer = nameEl ? nameEl.innerText.trim() : '';
                        const starEl = item.querySelector('span[aria-label*="star"]');
                        if (starEl) {
                            const m = (starEl.getAttribute('aria-label') || '').match(/(\d)/);
                            obj.stars = m ? parseInt(m[1]) : null;
                        } else { obj.stars = null; }
                        const textEl = item.querySelector('.wiI7pd');
                        obj.text = textEl ? textEl.innerText.trim() : '';
                        obj.time_posted = '';
                        obj.reviewer_total_reviews = null;
                        if (obj.reviewer || obj.text || obj.stars) results.push(obj);
                    });
                }

                return results;
            }""")

            reviews = reviews_raw[:max_reviews] if reviews_raw else []
            print(f"[scraper] Got {len(reviews)} reviews")

            if not reviews:
                print(f"[scraper] URL: {page.url}")
                print(f"[scraper] Title: {await page.title()}")

            await browser.close()
            return {
                "place_name": place_name,
                "overall_rating": overall_rating,
                "total_review_count": None,
                "scraped_count": len(reviews),
                "reviews": reviews,
                "error": None if reviews else "Scraper returned 0 reviews — Google may be blocking. Try using Google Places API key or paste reviews manually.",
            }

        except Exception as e:
            print(f"[scraper] Error: {e}")
            await browser.close()
            return {
                "place_name": query,
                "overall_rating": None,
                "total_review_count": None,
                "scraped_count": 0,
                "reviews": [],
                "error": str(e),
            }


# ── Strategy 3: Manual paste (always works) ──────────────────────────────────

def parse_manual_reviews(raw_text: str, place_name: str = "Unknown Place") -> dict:
    """
    Parse manually pasted reviews.
    Expected format (one review per block, separated by blank lines):
        Reviewer Name
        5 stars  (or just a number 1-5)
        Review text here...
        [optional: time ago]

    Also handles raw paste from Google Maps (messy text).
    """
    reviews = []
    blocks = [b.strip() for b in re.split(r"\n{2,}", raw_text.strip()) if b.strip()]

    for i, block in enumerate(blocks):
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        if not lines:
            continue

        name = lines[0] if lines else f"Reviewer {i+1}"

        # Find star rating
        stars = None
        text_lines = []
        time_posted = ""
        for line in lines[1:]:
            star_match = re.search(r"(\d)[- ]?star", line, re.IGNORECASE)
            num_match = re.match(r"^([1-5])$", line.strip())
            if star_match and stars is None:
                stars = int(star_match.group(1))
            elif num_match and stars is None:
                stars = int(num_match.group(1))
            elif re.match(r"^\d+ (month|year|week|day)", line, re.IGNORECASE):
                time_posted = line
            else:
                text_lines.append(line)

        text = " ".join(text_lines).strip()

        if name or text or stars:
            reviews.append({
                "id": i,
                "reviewer": name,
                "stars": stars,
                "text": text,
                "time_posted": time_posted,
                "reviewer_total_reviews": None,
            })

    # Compute rough overall rating
    rated = [r["stars"] for r in reviews if r["stars"]]
    overall = round(sum(rated) / len(rated), 1) if rated else None

    return {
        "place_name": place_name,
        "overall_rating": overall,
        "total_review_count": len(reviews),
        "scraped_count": len(reviews),
        "reviews": reviews,
        "error": None if reviews else "Could not parse any reviews from the pasted text.",
    }


# ── Main entry point ─────────────────────────────────────────────────────────

def scrape(
    query: str,
    max_reviews: int = 40,
    places_api_key: str = None,
    manual_text: str = None,
    manual_place_name: str = None,
) -> dict:
    """
    Smart scraper that tries strategies in order:
    1. Manual paste (if provided)
    2. Google Places API (if key provided)
    3. Playwright scraper (fallback)
    """
    if manual_text and manual_text.strip():
        print("[scraper] Using manual paste strategy")
        return parse_manual_reviews(manual_text, place_name=manual_place_name or query)

    if places_api_key and places_api_key.strip():
        print("[scraper] Using Google Places API strategy")
        result = scrape_via_places_api(query, places_api_key, max_reviews)
        if result.get("reviews"):
            return result
        print(f"[scraper] Places API failed: {result.get('error')}, falling back to Playwright")

    print("[scraper] Using Playwright strategy")
    return asyncio.run(scrape_playwright(query, max_reviews))


# ── CLI test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "Starbucks London"
    print(f"\n=== Testing: {q} ===\n")
    result = scrape(q, max_reviews=10)
    print(f"\nPlace: {result['place_name']}")
    print(f"Rating: {result['overall_rating']}")
    print(f"Reviews: {result['scraped_count']}")
    print(f"Error: {result['error']}")
    if result["reviews"]:
        print(f"\nFirst review:\n{json.dumps(result['reviews'][0], indent=2)}")