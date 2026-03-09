"""
IAA Deal Finder - Multi-Agent System
Uses Claude Agent SDK to orchestrate AI analysis of IAA vehicle auctions.

Usage:
    python main.py                          # Default: 5 pages, top 10 analyzed
    python main.py --pages 10 --top 15      # More pages, more analysis
    python main.py --make Toyota --top 5    # Filter by make
"""

import anyio
import json
import os
import sys
import argparse
from datetime import datetime

from claude_agent_sdk import (
    query,
    ClaudeAgentOptions,
    AgentDefinition,
    ResultMessage,
    SystemMessage,
)

sys.path.insert(0, os.path.dirname(__file__))
from iaa_scraper import scrape_iaa, filter_deals, save_to_csv, Vehicle
from dataclasses import asdict

WORK_DIR = os.path.dirname(os.path.abspath(__file__))


async def run_scraper(args) -> str:
    """Phase 1: Scrape IAA listings."""
    print("\n" + "=" * 70)
    print("  PHASE 1: SCRAPING IAA LISTINGS")
    print("=" * 70)

    vehicles = scrape_iaa(
        max_pages=args.pages,
        year_from=args.year_from,
        make=args.make,
    )

    deals = filter_deals(vehicles)

    os.makedirs(os.path.join(WORK_DIR, "data"), exist_ok=True)

    # Save all deals
    all_file = os.path.join(WORK_DIR, "data", "all_deals.json")
    with open(all_file, "w") as f:
        json.dump([asdict(v) for v in deals], f, indent=2)

    # Save CSV
    save_to_csv(deals, os.path.join(WORK_DIR, "data", "all_deals.csv"))

    # Save top N for AI analysis
    top_deals = deals[: args.top]
    top_file = os.path.join(WORK_DIR, "data", "top_deals.json")
    with open(top_file, "w") as f:
        json.dump([asdict(v) for v in top_deals], f, indent=2)

    print(f"\n  Deals found: {len(deals)}")
    print(f"  Top {len(top_deals)} saved for AI analysis")

    return top_file


async def run_analysis(top_deals_file: str) -> str:
    """Phase 2: AI agents analyze photos and score deals."""
    print("\n" + "=" * 70)
    print("  PHASE 2: AI PHOTO ANALYSIS & DEAL SCORING")
    print("=" * 70)

    with open(top_deals_file) as f:
        deals = json.load(f)

    print(f"  Analyzing {len(deals)} vehicles with AI...\n")

    vehicles_text = ""
    for i, d in enumerate(deals, 1):
        vehicles_text += f"""
--- Vehicle #{i} ---
Title: {d['title']}
Stock: {d['stock_number']} | Inventory ID: {d['inventory_id']}
Current Bid: ${d['current_bid']:,.0f} | Retail: ${d['estimated_retail']:,.0f} | Discount: {d['discount_pct']}%
Damage: {d['damage_primary']} | Secondary: {d['damage_secondary']} | Loss: {d['loss_type']}
Condition: {d['condition']} | Odometer: {d['odometer']}
Airbags: {d['airbags']} | Keys: {d['keys']} | Color: {d['color']}
Title/Doc: {d['title_doc']} | Type: {d['vehicle_type']}
Branch: {d['branch']} | Sale: {d['sale_date']}
Photo: {d['image_url']}
URL: {d['url']}
"""

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_file = os.path.join(WORK_DIR, "data", f"iaa_report_{timestamp}.md")

    prompt = f"""You are the IAA Deal Analysis Orchestrator. Analyze these {len(deals)} vehicles from IAA auctions.

For each vehicle:
1. Use the "photo-analyzer" agent: pass it the photo URL and vehicle details to assess visible damage and condition
2. Use the "deal-evaluator" agent: pass it all data + photo analysis for investment scoring

After analyzing all vehicles, write a comprehensive markdown report to: {report_file}

The report must include for each vehicle (sorted by investment score, best first):
- Investment score (1-100)
- Photo analysis summary
- Pros and cons
- Estimated repair cost
- BUY / WATCH / PASS recommendation
- Risk level (Low/Medium/High)

Vehicles to analyze:
{vehicles_text}
"""

    async for message in query(
        prompt=prompt,
        options=ClaudeAgentOptions(
            cwd=WORK_DIR,
            model="claude-sonnet-4-6",
            allowed_tools=["Read", "Write", "WebFetch", "Agent", "Bash"],
            permission_mode="bypassPermissions",
            allow_dangerously_skip_permissions=True,
            max_turns=100,
            env={"CLAUDECODE": ""},
            agents={
                "photo-analyzer": AgentDefinition(
                    description="Vehicle photo analyst - assesses damage from auction photos",
                    prompt="""You are an expert vehicle damage assessor. When given a photo URL and vehicle details:
1. Use WebFetch to retrieve the vehicle photo
2. Assess visible damage severity (Minor/Moderate/Severe)
3. Check if listed damage matches what you see
4. Look for hidden issues (frame damage, flood signs, airbag deployment)
5. Rate photo condition 1-10
6. List red flags and observations""",
                    tools=["WebFetch", "Read"],
                ),
                "deal-evaluator": AgentDefinition(
                    description="Automotive deal evaluator - scores deals for investment potential",
                    prompt="""You are a professional auction buyer with 20+ years experience. Evaluate each deal:
1. Is the retail value realistic for this year/make/model/mileage?
2. Estimate TRUE repair costs (include 20% hidden damage buffer)
3. Score the deal 1-100 for investment potential
4. Assess risk level considering title type, damage, and condition
5. Give a clear BUY/WATCH/PASS recommendation with reasoning
Be conservative - actual repair costs are usually 30-50% higher than estimates.""",
                    tools=["WebFetch", "Read"],
                ),
            },
        ),
    ):
        if isinstance(message, ResultMessage):
            print(f"\n  Agent completed. Stop reason: {message.stop_reason}")

    return report_file


async def main():
    parser = argparse.ArgumentParser(description="IAA Deal Finder - AI Multi-Agent System")
    parser.add_argument("--pages", type=int, default=5, help="Pages to scrape (100 vehicles/page)")
    parser.add_argument("--top", type=int, default=10, help="Top N deals to analyze with AI")
    parser.add_argument("--year-from", type=int, default=2015, help="Min vehicle year")
    parser.add_argument("--make", type=str, default=None, help="Filter by make")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip scraping, use existing data")
    parser.add_argument("--scrape-only", action="store_true", help="Only scrape, skip AI analysis")

    args = parser.parse_args()

    print("\n" + "=" * 70)
    print("  IAA DEAL FINDER - AI MULTI-AGENT SYSTEM")
    print("=" * 70)

    if args.skip_scrape:
        top_file = os.path.join(WORK_DIR, "data", "top_deals.json")
        if not os.path.exists(top_file):
            print("  No existing data. Run without --skip-scrape first.")
            return
    else:
        top_file = await run_scraper(args)

    if not args.scrape_only:
        report = await run_analysis(top_file)
        print(f"\n  Report: {report}")

    print("\n  DONE.")


if __name__ == "__main__":
    anyio.run(main)
