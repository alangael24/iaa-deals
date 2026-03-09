"""
IAA (Insurance Auto Auctions) Deal Finder
Scrapes iaai.com search results and finds the best vehicle deals in USA.
"""

import httpx
import re
import csv
import math
import time
import html as html_module
from datetime import datetime
from dataclasses import dataclass, asdict


@dataclass
class Vehicle:
    inventory_id: str = ""
    stock_number: str = ""
    year: str = ""
    make: str = ""
    model: str = ""
    trim: str = ""
    title: str = ""
    damage_primary: str = ""
    damage_secondary: str = ""
    loss_type: str = ""
    title_doc: str = ""
    condition: str = ""
    odometer: str = ""
    airbags: str = ""
    keys: str = ""
    color: str = ""
    vehicle_type: str = ""
    current_bid: float = 0.0
    buy_now_price: float = 0.0
    estimated_retail: float = 0.0
    sale_date: str = ""
    sale_status: str = ""
    branch: str = ""
    image_url: str = ""
    url: str = ""
    deal_score: float = 0.0
    discount_pct: float = 0.0
    potential_profit: float = 0.0


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def unescape(text: str) -> str:
    """Clean HTML entities and whitespace from extracted text."""
    text = html_module.unescape(text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def extract_title_value(block: str, label: str) -> str:
    """Extract value from title='Label: Value' pattern."""
    pattern = rf'title="{re.escape(label)}:\s*([^"]*)"'
    m = re.search(pattern, block, re.I)
    if m:
        return unescape(m.group(1).strip())
    return ""


def extract_span_value(block: str, label: str) -> str:
    """Extract value from data-list item by label."""
    pattern = rf'title="{re.escape(label)}[^"]*"[^>]*>([^<]*)<'
    m = re.search(pattern, block, re.I)
    if m:
        return unescape(m.group(1).strip())
    return ""


def parse_vehicle_block(block: str) -> Vehicle:
    """Parse a single vehicle from an HTML table-row block."""
    v = Vehicle()

    # Inventory ID and detail link
    inv_match = re.search(r'VehicleDetail/(\d+)~US', block)
    if inv_match:
        v.inventory_id = inv_match.group(1)
        v.url = f"https://www.iaai.com/VehicleDetail/{v.inventory_id}~US"

    # Title (year make model trim) from the heading link
    heading = re.search(r'<h4[^>]*><a[^>]*>([^<]+)</a></h4>', block)
    if heading:
        v.title = unescape(heading.group(1))
        parts = v.title.split()
        if len(parts) >= 3:
            v.year = parts[0]
            v.make = parts[1]
            v.model = parts[2]
            v.trim = " ".join(parts[3:]) if len(parts) > 3 else ""

    # Stock number
    stock = re.search(r'Stock\s*#:\s*(\d+)', block)
    if stock:
        v.stock_number = stock.group(1)

    # Image URL
    img = re.search(r'data-src="([^"]*vis\.iaai\.com[^"]*)"', block)
    if img:
        v.image_url = unescape(img.group(1))

    # Extract data from title attributes
    v.title_doc = extract_title_value(block, "Title/Sale Doc")
    v.damage_primary = extract_title_value(block, "Primary Damage")
    v.damage_secondary = extract_title_value(block, "Secondary Damage")
    v.loss_type = extract_title_value(block, "Loss")
    v.vehicle_type = extract_title_value(block, "Vehicle Type")
    v.color = extract_title_value(block, "Exterior Color")
    v.airbags = extract_title_value(block, "Airbags")
    v.keys = extract_title_value(block, "Key")

    # Odometer
    odo = re.search(r'title="Odometer:\s*([^"]*)"', block)
    if odo:
        v.odometer = unescape(odo.group(1))

    # Condition (Run & Drive badge)
    if 'Run &amp; Drive' in block or 'Run & Drive' in block:
        v.condition = "Run & Drive"
    elif 'Enhanced Vehicles' in block:
        v.condition = "Enhanced"
    elif 'Start' in block and 'Engine' in block:
        v.condition = "Engine Start"

    # Current bid
    bid_match = re.search(r'Current\s*Bid[:\s]*\$?([\d,]+)', block)
    if bid_match and bid_match.group(1).strip():
        try:
            v.current_bid = float(bid_match.group(1).replace(",", ""))
        except ValueError:
            pass

    # Buy Now price
    bn_match = re.search(r'Buy\s*Now[:\s]*\$?([\d,]+)', block)
    if bn_match and bn_match.group(1).strip():
        try:
            v.buy_now_price = float(bn_match.group(1).replace(",", ""))
        except ValueError:
            pass

    # Estimated value / ACV
    acv_match = re.search(r'(?:Est\.?\s*Retail|ACV|Estimated)[:\s]*\$?([\d,]+)', block, re.I)
    if acv_match and acv_match.group(1).strip():
        try:
            v.estimated_retail = float(acv_match.group(1).replace(",", ""))
        except ValueError:
            pass

    # Sale date/time
    sale_match = re.search(r'title="Auction Date/Time:\s*([^"]*)"', block)
    if sale_match:
        v.sale_date = unescape(sale_match.group(1))
    else:
        # Try sale list link
        sale_link = re.search(r'/SalesList/\d+~US/(\d{8})', block)
        if sale_link:
            date_str = sale_link.group(1)
            v.sale_date = f"{date_str[:2]}/{date_str[2:4]}/{date_str[4:]}"

    # Branch/Location
    branch_match = re.search(r'title="Branch:\s*([^"]*)"', block)
    if branch_match:
        v.branch = unescape(branch_match.group(1))
    else:
        loc_match = re.search(r'title="Location:\s*([^"]*)"', block)
        if loc_match:
            v.branch = unescape(loc_match.group(1))

    # Extract VIN from ImageModalClicked call
    vin_match = re.search(r"ImageModalClicked\([^)]*'([A-Z0-9*]{17})'", block)
    if vin_match:
        vin = vin_match.group(1)
        if len(vin) == 17:
            v.title = v.title  # keep as is

    return v


def calculate_deal_score(v: Vehicle) -> Vehicle:
    """Calculate deal quality metrics for IAA vehicles."""
    if v.estimated_retail > 0 and v.current_bid > 0:
        v.discount_pct = round((1 - v.current_bid / v.estimated_retail) * 100, 1)
        v.potential_profit = v.estimated_retail - v.current_bid
    elif v.estimated_retail > 0:
        v.discount_pct = 100.0
        v.potential_profit = v.estimated_retail

    # Damage multiplier
    damage_mult = 1.0
    dmg = (v.damage_primary or "").upper()
    if any(d in dmg for d in ["MINOR", "NORMAL", "HAIL", "SCRATCH"]):
        damage_mult = 1.3
    elif any(d in dmg for d in ["BURN", "STRIP", "ROLLOVER", "TOTAL"]):
        damage_mult = 0.5

    # Condition multiplier
    cond_mult = 1.0
    if "RUN" in (v.condition or "").upper():
        cond_mult = 1.4
    elif "START" in (v.condition or "").upper():
        cond_mult = 1.1

    # Airbags bonus
    airbag_mult = 1.0
    if "INTACT" in (v.airbags or "").upper():
        airbag_mult = 1.1
    elif "DEPLOY" in (v.airbags or "").upper():
        airbag_mult = 0.8

    # Title bonus
    title_mult = 1.0
    doc = (v.title_doc or "").upper()
    if "CLEAR" in doc or "CLEAN" in doc:
        title_mult = 1.2
    elif "SALVAGE" in doc:
        title_mult = 0.9

    if v.estimated_retail > 0:
        discount_score = max(v.discount_pct, 0) * 0.4
        profit_score = min(max(v.potential_profit, 0) / 100, 50) * 0.4
        value_score = min(v.estimated_retail / 500, 20) * 0.2
        v.deal_score = round(
            (discount_score + profit_score + value_score)
            * damage_mult * cond_mult * airbag_mult * title_mult,
            1,
        )

    return v


def scrape_iaa(
    max_pages: int = 10,
    year_from: int = 2015,
    make: str = None,
) -> list[Vehicle]:
    """Scrape IAA vehicle search results."""
    all_vehicles = []

    print("=" * 60)
    print("  IAA DEAL FINDER")
    print("=" * 60)

    with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
        for page in range(max_pages):
            url = "https://www.iaai.com/VehicleSearch"
            if page > 0:
                url = f"https://www.iaai.com/VehicleSearch?pageNumber={page + 1}"

            params = {}
            if make:
                params["Make"] = make
            if year_from:
                params["YearFrom"] = str(year_from)

            print(f"  Fetching page {page + 1}...", end=" ", flush=True)

            try:
                if params:
                    # Build search URL with query filters
                    filter_parts = []
                    if make:
                        filter_parts.append(f"queryFilterValue={make}&queryFilterGroup=Make")
                    search_url = f"https://www.iaai.com/Search"
                    if page > 0:
                        search_url += f"?pageNumber={page + 1}"
                    if filter_parts:
                        sep = "&" if "?" in search_url else "?"
                        search_url += sep + "&".join(filter_parts)
                    r = client.get(search_url, timeout=20)
                else:
                    r = client.get(url, timeout=20)

                r.raise_for_status()
            except Exception as e:
                print(f"Error: {e}")
                continue

            html = r.text

            # Split into vehicle blocks
            rows = re.split(r'<div class="table-row table-row-border">', html)
            vehicle_count = len(rows) - 1

            if vehicle_count <= 0:
                print("No vehicles found on this page.")
                break

            seen_ids = {v.inventory_id for v in all_vehicles}
            for row_html in rows[1:]:
                v = parse_vehicle_block(row_html)
                if v.inventory_id and v.inventory_id not in seen_ids:
                    seen_ids.add(v.inventory_id)
                    v = calculate_deal_score(v)
                    # Filter by year
                    try:
                        if int(v.year) >= year_from:
                            all_vehicles.append(v)
                    except ValueError:
                        pass

            print(f"Got {vehicle_count} vehicles")

            if vehicle_count < 100:
                break

            time.sleep(1.5)

    print(f"\n  Total vehicles: {len(all_vehicles)}")
    return all_vehicles


def filter_deals(
    vehicles: list[Vehicle],
    min_discount: float = 40,
) -> list[Vehicle]:
    """Filter and rank deals. IAA doesn't always show retail values,
    so we also rank by condition + damage type."""
    scored = []
    for v in vehicles:
        # Include vehicles with good condition even without retail estimate
        if v.deal_score > 0:
            scored.append(v)
        elif v.condition == "Run & Drive" and v.airbags == "Intact":
            v.deal_score = 20.0  # Base score for run & drive
            scored.append(v)

    scored.sort(key=lambda v: v.deal_score, reverse=True)
    return scored


def save_to_csv(vehicles: list[Vehicle], filename: str = None) -> str:
    if not filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"iaa_deals_{timestamp}.csv"

    fields = [
        "deal_score", "title", "year", "make", "model", "trim",
        "current_bid", "estimated_retail", "discount_pct", "potential_profit",
        "damage_primary", "damage_secondary", "loss_type", "condition",
        "odometer", "airbags", "keys", "color", "title_doc", "vehicle_type",
        "branch", "sale_date", "stock_number", "inventory_id", "url", "image_url",
    ]

    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for v in vehicles:
            row = asdict(v)
            writer.writerow({k: row[k] for k in fields})

    return filename


def print_top_deals(deals: list[Vehicle], top_n: int = 25):
    print(f"\n{'=' * 90}")
    print(f"  TOP {min(top_n, len(deals))} BEST DEALS - IAA")
    print(f"{'=' * 90}")

    for i, v in enumerate(deals[:top_n], 1):
        print(f"\n  #{i} [Score: {v.deal_score}] {v.title}")
        if v.current_bid > 0 or v.estimated_retail > 0:
            print(f"     Bid: ${v.current_bid:>10,.0f} | Retail: ${v.estimated_retail:>10,.0f} | Discount: {v.discount_pct}%")
        print(f"     Damage: {v.damage_primary} | Condition: {v.condition} | Airbags: {v.airbags}")
        print(f"     Odo: {v.odometer} | Color: {v.color} | Title: {v.title_doc} | Loss: {v.loss_type}")
        print(f"     Branch: {v.branch} | Sale: {v.sale_date}")
        print(f"     Stock: {v.stock_number} | {v.url}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="IAA Deal Finder")
    parser.add_argument("--pages", type=int, default=5, help="Max pages to scrape")
    parser.add_argument("--year-from", type=int, default=2015, help="Min vehicle year")
    parser.add_argument("--make", type=str, default=None, help="Filter by make")
    parser.add_argument("--top", type=int, default=25, help="Top deals to display")
    parser.add_argument("--output", type=str, default=None, help="Output CSV filename")

    args = parser.parse_args()

    vehicles = scrape_iaa(
        max_pages=args.pages,
        year_from=args.year_from,
        make=args.make,
    )

    deals = filter_deals(vehicles)

    if deals:
        print_top_deals(deals, top_n=args.top)
        filename = save_to_csv(deals, filename=args.output)
        print(f"\n  Results saved to: {filename}")
        print(f"  Total deals exported: {len(deals)}")
    else:
        print("\n  No deals found.")


if __name__ == "__main__":
    main()
