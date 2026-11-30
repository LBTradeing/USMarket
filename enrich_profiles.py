# === [SEC-01: IMPORTS & CLIENT INITIALIZATION] ===
import os
import math
import time
from datetime import datetime, timezone, timedelta
import requests
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from supabase import create_client, Client

SUPABASE_URL = os.environ["SUPABASE_URL"].strip()
SUPABASE_KEY = os.environ["SUPABASE_KEY"].strip()
FINNHUB_API_KEY = os.environ.get("FINNHUB_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

ENRICH_LIMIT = int((os.environ.get("ENRICH_LIMIT") or "0").strip() or "0")
FORCE_PROFILES = str(os.environ.get("FORCE_PROFILES") or "false").strip().lower() in ("true", "1", "yes")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


# === [SEC-02: S&P GICS SECTOR & EXCHANGE NORMALIZATION] ===
SP_SECTOR_MAP = {
    "technology": "Information Technology",
    "information technology": "Information Technology",
    "healthcare": "Health Care",
    "health care": "Health Care",
    "financial services": "Financials",
    "financial": "Financials",
    "financials": "Financials",
    "consumer cyclical": "Consumer Discretionary",
    "consumer discretionary": "Consumer Discretionary",
    "consumer defensive": "Consumer Staples",
    "consumer staples": "Consumer Staples",
    "communication services": "Communication Services",
    "industrials": "Industrials",
    "industrial goods": "Industrials",
    "energy": "Energy",
    "utilities": "Utilities",
    "real estate": "Real Estate",
    "basic materials": "Materials",
    "materials": "Materials",
}


def normalize_sp_sector(raw_sector: str | None) -> str | None:
    if not raw_sector:
        return None
    cleaned = raw_sector.strip()
    return SP_SECTOR_MAP.get(cleaned.lower(), cleaned)


def normalize_exchange(raw_exch: str | None) -> str | None:
    if not raw_exch:
        return None
    ex = raw_exch.strip().upper()
    if "NASDAQ" in ex:
        return "NASDAQ"
    if "AMEX" in ex or "AMERICAN" in ex:
        return "AMEX"
    if "ARCA" in ex:
        return "NYSE ARCA"
    if "NYSE" in ex:
        return "NYSE"
    return ex


def is_missing(val) -> bool:
    if val is None:
        return True
    s = str(val).strip()
    return not s or s.lower() in ("none", "null", "nan", "--")


# === [SEC-03: TRADINGVIEW METADATA BATCH LOOKUP] ===
def fetch_tv_metadata(symbols: list[str], batch_size: int = 150, pause_sec: float = 2.0) -> dict[str, dict]:
    """Fetches company name, exchange, sector, and industry from TradingView Screener."""
    if not symbols:
        return {}

    url = "https://scanner.tradingview.com/america/scan"
    cols = ["name", "description", "exchange", "sector", "industry"]
    clean_to_orig: dict[str, list[str]] = {}
    meta_map: dict[str, dict] = {}

    for sym in symbols:
        if ":" in sym:
            prefix, base = sym.split(":", 1)
            norm_ex = normalize_exchange(prefix)
            if norm_ex:
                meta_map.setdefault(sym, {})["exchange"] = norm_ex
        else:
            base = sym
        clean_to_orig.setdefault(base.strip().upper(), []).append(sym)

    clean_names = list(clean_to_orig.keys())
    total_batches = math.ceil(len(clean_names) / batch_size)

    for idx, i in enumerate(range(0, len(clean_names), batch_size), start=1):
        batch = clean_names[i : i + batch_size]
        payload = {
            "filter": [{"left": "name", "operation": "in_range", "right": batch}],
            "options": {"lang": "en"},
            "symbols": {"query": {"types": []}, "tickers": []},
            "columns": cols,
            "range": [0, len(batch) + 50],
        }
        try:
            resp = requests.post(url, json=payload, timeout=25)
            resp.raise_for_status()
            for item in resp.json().get("data", []):
                d = item.get("d", [])
                if len(d) < len(cols) or not d[0]:
                    continue
                ticker = str(d[0]).strip().upper()
                if ticker not in clean_to_orig:
                    continue
                parsed = {
                    "company_name": str(d[1]).strip() if d[1] else None,
                    "exchange": normalize_exchange(str(d[2])) if d[2] else None,
                    "sector": normalize_sp_sector(str(d[3])) if d[3] else None,
                    "industry": str(d[4]).strip() if d[4] else None,
                }
                for orig_sym in clean_to_orig[ticker]:
                    existing = meta_map.setdefault(orig_sym, {})
                    for k, v in parsed.items():
                        if v and not existing.get(k):
                            existing[k] = v
        except Exception as e:
            print(f"[WARN] TradingView metadata batch {idx}/{total_batches} issue: {e}")

        if idx < total_batches:
            time.sleep(pause_sec)

    print(f"Resolved TradingView metadata for {len(meta_map)}/{len(symbols)} symbols.")
    return meta_map


# === [SEC-04: FINNHUB PROFILE2 & LOGO VALIDATOR] ===
def is_valid_image_url(url: str) -> bool:
    """Checks that a logo URL responds with HTTP 200 and an image content-type."""
    if not url or not url.startswith("http"):
        return False
    try:
        resp = requests.get(
            url,
            timeout=8,
            stream=True,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        ctype = resp.headers.get("Content-Type", "").lower()
        resp.close()
        return resp.status_code == 200 and ("image" in ctype or "svg" in ctype)
    except Exception:
        return False


def fetch_finnhub_profile(ticker: str) -> dict:
    """Queries Finnhub profile2 with automatic 429 rate-limit cooldown."""
    if not FINNHUB_API_KEY:
        return {}
    url = "https://finnhub.io/api/v1/stock/profile2"
    params = {"symbol": ticker, "token": FINNHUB_API_KEY}

    for attempt in (1, 2):
        try:
            resp = requests.get(url, params=params, timeout=15)
            if resp.status_code == 429:
                print(f"[RATE LIMIT] Finnhub 429 on {ticker}, sleeping 20s...")
                time.sleep(20.0)
                continue
            resp.raise_for_status()
            return resp.json() or {}
        except Exception as e:
            print(f"[WARN] Finnhub profile lookup failed for {ticker} (attempt {attempt}): {e}")
            if attempt == 1:
                time.sleep(3.0)
    return {}


def resolve_logo_and_profile(base_ticker: str, need_logo: bool, need_meta: bool) -> tuple[str | None, dict]:
    """Resolves verified logo URL and optional company profile fields."""
    profile = fetch_finnhub_profile(base_ticker) if (need_logo or need_meta) else {}
    if not need_logo:
        return None, profile

    candidates: list[str] = []
    fh_logo = str(profile.get("logo") or "").strip()
    if fh_logo:
        candidates.append(fh_logo)

    clean_fmp = base_ticker.replace(".", "-")
    candidates.extend(
        [
            f"https://financialmodelingprep.com/image-stock/{clean_fmp}.png",
            f"https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/{base_ticker}.png",
        ]
    )

    seen: set[str] = set()
    for url in candidates:
        if url in seen:
            continue
        seen.add(url)
        if is_valid_image_url(url):
            return url, profile

    return None, profile


# === [SEC-05: GEMINI STRUCTURED AI ENRICHMENT] ===
class CompanyEnrichmentItem(BaseModel):
    symbol: str = Field(description="Exact ticker symbol provided in the input.")
    sub_industry: str = Field(
        description=(
            "Concise, standardized sub-industry in English (2-4 words), e.g., "
            "'Photonics & Optical', 'AI Networking & Interconnects', "
            "'Neocloud & AI Infrastructure', 'Construction & Heavy Machinery'. "
            "For straightforward traditional businesses (e.g., regional banks, classic utilities), "
            "keep it clean and aligned with the broad industry."
        )
    )
    short_summary: str = Field(
        description=(
            "Factual business summary in Hebrew without marketing fluff. "
            "If the company is straightforward and traditional (e.g., commercial bank, classic utility, standard retailer), "
            "write ONLY ONE short sentence (10-15 words). "
            "If the company is in technology, biotech, specialized industrials, or a complex niche, "
            "write 2-3 crisp sentences (up to 70 words) covering core products/services, customers, and revenue focus."
        )
    )


class BatchEnrichmentResponse(BaseModel):
    items: list[CompanyEnrichmentItem]


def enrich_batch_with_gemini(
    batch_rows: list[dict], known_sub_industries: set[str]
) -> list[CompanyEnrichmentItem]:
    if not ai_client:
        return []

    existing_subs = ", ".join(sorted(known_sub_industries)) if known_sub_industries else "None yet"

    companies_block = "\n".join(
        f"- Ticker: {r['symbol']} | Name: {r.get('company_name') or 'Unknown'} | "
        f"Sector: {r.get('sector') or 'Unknown'} | Industry: {r.get('industry') or 'Unknown'}"
        for r in batch_rows
    )

    prompt = f"""
You are a senior equity research analyst. Classify and summarize each of the following US-listed companies.

Rules:
1. `symbol`: Return the exact ticker symbol as given.
2. `sub_industry`: Provide a sharp, standardized sub-industry label in English (2-4 words) that captures the true operational niche.
   - Reuse an existing label from this list whenever it accurately fits: [{existing_subs}]
   - Create a new concise label only when a distinct niche is needed.
3. `short_summary`: Write a crisp, factual summary in Hebrew (no hype or clichés):
   - For simple, self-explanatory businesses (e.g., regional banks, standard utilities, traditional retail/insurance): write ONLY 1 short sentence (10-15 words).
   - For technology, semiconductors, AI infrastructure, biotech, or specialized industrial niches: write 2-3 focused sentences (max 70 words) explaining what the company builds/delivers, who its customers are, and its main niche.

Companies to process:
{companies_block}
"""

    models_to_try = ("gemini-2.5-flash", "gemini-2.5-flash-lite")

    for attempt in range(1, 4):
        model_name = models_to_try[min(attempt - 1, len(models_to_try) - 1)]
        try:
            response = ai_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=BatchEnrichmentResponse,
                    temperature=0.2,
                ),
            )
            parsed = BatchEnrichmentResponse.model_validate_json(response.text)
            return parsed.items
        except Exception as e:
            wait_sec = 20 * attempt
            print(f"[WARN] Gemini batch attempt {attempt}/3 ({model_name}) failed: {e}. Waiting {wait_sec}s...")
            if attempt == 3:
                raise
            time.sleep(wait_sec)

    return []


# === [SEC-06: UPCOMING EARNINGS CALENDAR SYNC (ALL ACTIVE SYMBOLS)] ===
def sync_upcoming_earnings(active_symbols: list[str]) -> None:
    """Fetches upcoming earnings dates (next 98 days) from Finnhub and updates stocks_snapshot."""
    if not FINNHUB_API_KEY:
        print("FINNHUB_API_KEY not set; skipping upcoming earnings sync.")
        return

    today = datetime.now(timezone.utc).date()
    url = "https://finnhub.io/api/v1/calendar/earnings"
    earnings_map: dict[str, str] = {}

    for chunk_idx in range(7):
        win_start = today + timedelta(days=chunk_idx * 14)
        win_end = win_start + timedelta(days=13)
        params = {
            "from": win_start.isoformat(),
            "to": win_end.isoformat(),
            "token": FINNHUB_API_KEY,
        }
        try:
            resp = requests.get(url, params=params, timeout=25)
            if resp.status_code == 429:
                time.sleep(15.0)
                resp = requests.get(url, params=params, timeout=25)
            resp.raise_for_status()
            for item in resp.json().get("earningsCalendar", []):
                sym = str(item.get("symbol", "")).strip().upper()
                dt_str = str(item.get("date", "")).strip()
                if sym and dt_str:
                    if sym not in earnings_map or dt_str < earnings_map[sym]:
                        earnings_map[sym] = dt_str
        except Exception as e:
            print(f"[WARN] Finnhub earnings window {chunk_idx + 1}/7 issue: {e}")
        time.sleep(0.4)

    print(f"Finnhub loaded upcoming earnings dates for {len(earnings_map)} market tickers across 98 days.")

    existing_snaps = supabase.table("stocks_snapshot").select("symbol, next_earnings_date").execute().data or []
    snap_earn_map = {r["symbol"].strip(): r.get("next_earnings_date") for r in existing_snaps if r.get("symbol")}

    updated_earn = 0
    for sym in active_symbols:
        base_ticker = sym.split(":")[-1].strip().upper()
        new_dt = earnings_map.get(base_ticker)
        old_dt = snap_earn_map.get(sym)

        if sym in snap_earn_map:
            if new_dt != old_dt:
                supabase.table("stocks_snapshot").update({"next_earnings_date": new_dt}).eq("symbol", sym).execute()
                updated_earn += 1
        elif new_dt:
            supabase.table("stocks_snapshot").upsert(
                {"symbol": sym, "next_earnings_date": new_dt},
                on_conflict="symbol",
            ).execute()
            updated_earn += 1

    print(f"Upcoming earnings dates updated for {updated_earn}/{len(active_symbols)} active symbols.")


# === [SEC-07: MAIN BACKOFFICE PIPELINE] ===
def main() -> None:
    wl_resp = (
        supabase.table("watchlist")
        .select("symbol")
        .eq("is_active", True)
        .order("symbol")
        .execute()
    )
    active_symbols = [r["symbol"].strip() for r in (wl_resp.data or []) if r.get("symbol")]
    if not active_symbols:
        print("No active symbols found in watchlist.")
        return

    prof_resp = (
        supabase.table("company_profiles")
        .select("symbol, company_name, exchange, sector, industry, sub_industry, short_summary, logo_url")
        .execute()
    )
    existing_profiles = {r["symbol"].strip(): r for r in (prof_resp.data or []) if r.get("symbol")}
    known_subs = {
        r["sub_industry"].strip()
        for r in existing_profiles.values()
        if not is_missing(r.get("sub_industry"))
    }

    # Determine ONLY symbols that are new or missing static profile fields
    pending_profiles: list[dict] = []
    for sym in active_symbols:
        row = existing_profiles.get(sym)
        if row is None:
            pending_profiles.append({"symbol": sym, "_is_new": True})
            continue

        norm_sec = normalize_sp_sector(row.get("sector"))
        sector_needs_norm = bool(norm_sec and norm_sec != row.get("sector"))
        needs_any = (
            FORCE_PROFILES
            or is_missing(row.get("company_name"))
            or is_missing(row.get("exchange"))
            or is_missing(row.get("sector"))
            or sector_needs_norm
            or is_missing(row.get("industry"))
            or is_missing(row.get("logo_url"))
            or is_missing(row.get("sub_industry"))
            or is_missing(row.get("short_summary"))
        )
        if needs_any:
            copy_row = dict(row)
            copy_row["_is_new"] = False
            pending_profiles.append(copy_row)

    skipped_count = len(active_symbols) - len(pending_profiles)
    print(
        f"Active watchlist: {len(active_symbols)} | "
        f"Complete profiles skipped: {skipped_count} | "
        f"Pending static enrichment: {len(pending_profiles)}"
    )

    if ENRICH_LIMIT > 0 and len(pending_profiles) > ENRICH_LIMIT:
        pending_profiles = pending_profiles[:ENRICH_LIMIT]
        print(f"Applying ENRICH_LIMIT={ENRICH_LIMIT}: processing {len(pending_profiles)} profiles.")

    # Step 1: Fetch TradingView metadata ONLY for pending symbols needing name/exchange/sector/industry
    need_tv_syms = [
        r["symbol"]
        for r in pending_profiles
        if r.get("_is_new")
        or is_missing(r.get("company_name"))
        or is_missing(r.get("exchange"))
        or is_missing(r.get("sector"))
        or is_missing(r.get("industry"))
    ]
    tv_meta_map = fetch_tv_metadata(need_tv_syms, batch_size=150, pause_sec=2.0)

    # Step 2: Resolve base metadata + logos for pending symbols
    for idx, r in enumerate(pending_profiles, start=1):
        sym = r["symbol"]
        base_ticker = sym.split(":")[-1].strip().upper()
        tv_m = tv_meta_map.get(sym, {})

        need_logo = is_missing(r.get("logo_url"))
        need_meta = (
            is_missing(r.get("company_name")) and not tv_m.get("company_name")
        ) or (
            is_missing(r.get("industry")) and not tv_m.get("industry")
        )

        logo_url, fh_prof = resolve_logo_and_profile(base_ticker, need_logo=need_logo, need_meta=need_meta)

        company_name = (
            (None if is_missing(r.get("company_name")) else r["company_name"].strip())
            or tv_m.get("company_name")
            or (str(fh_prof.get("name")).strip() if fh_prof.get("name") else None)
            or base_ticker
        )
        exchange = (
            (None if is_missing(r.get("exchange")) else normalize_exchange(r["exchange"]))
            or tv_m.get("exchange")
            or normalize_exchange(fh_prof.get("exchange"))
        )
        sector = (
            normalize_sp_sector(r.get("sector"))
            or tv_m.get("sector")
        )
        industry = (
            (None if is_missing(r.get("industry")) else r["industry"].strip())
            or tv_m.get("industry")
            or (str(fh_prof.get("finnhubIndustry")).strip() if fh_prof.get("finnhubIndustry") else None)
        )
        final_logo = (None if is_missing(r.get("logo_url")) else r["logo_url"].strip()) or logo_url

        r["company_name"] = company_name
        r["exchange"] = exchange
        r["sector"] = sector
        r["industry"] = industry
        r["logo_url"] = final_logo

        upsert_payload = {
            "symbol": sym,
            "company_name": company_name,
            "exchange": exchange,
            "sector": sector,
            "industry": industry,
            "logo_url": final_logo,
        }
        supabase.table("company_profiles").upsert(upsert_payload, on_conflict="symbol").execute()

        if need_logo or need_meta:
            time.sleep(1.35)

    # Step 3: Run Gemini AI enrichment ONLY for pending symbols missing sub_industry or short_summary
    ai_pending = [
        r
        for r in pending_profiles
        if FORCE_PROFILES or is_missing(r.get("sub_industry")) or is_missing(r.get("short_summary"))
    ]

    if ai_pending and ai_client:
        batch_size = 12
        total_batches = math.ceil(len(ai_pending) / batch_size)
        print(f"Starting Gemini enrichment for {len(ai_pending)} profiles in {total_batches} batches...")

        for idx, i in enumerate(range(0, len(ai_pending), batch_size), start=1):
            batch = ai_pending[i : i + batch_size]
            lookup = {r["symbol"].split(":")[-1].strip().upper(): r["symbol"] for r in batch}
            lookup.update({r["symbol"].strip().upper(): r["symbol"] for r in batch})

            try:
                enriched_items = enrich_batch_with_gemini(batch, known_subs)
                saved_count = 0
                for item in enriched_items:
                    orig_sym = lookup.get(item.symbol.strip().upper())
                    if not orig_sym:
                        continue
                    sub_clean = item.sub_industry.strip()
                    sum_clean = item.short_summary.strip()
                    known_subs.add(sub_clean)

                    supabase.table("company_profiles").update(
                        {
                            "sub_industry": sub_clean,
                            "short_summary": sum_clean,
                        }
                    ).eq("symbol", orig_sym).execute()
                    saved_count += 1

                print(f"[AI Batch {idx}/{total_batches}] Saved {saved_count}/{len(batch)} profiles.")
            except Exception as e:
                print(f"[ERROR] AI Batch {idx}/{total_batches} aborted: {e}")

            if idx < total_batches:
                time.sleep(4.5)
    else:
        print("No profiles require Gemini AI enrichment.")

    # Step 4: Refresh upcoming earnings dates for all active watchlist symbols
    sync_upcoming_earnings(active_symbols)
    print("Deep Dive BackOffice sync completed successfully.")


if __name__ == "__main__":
    main()
