import os
import time
import json
import re
import requests
from datetime import datetime, timedelta, timezone
from supabase import create_client, Client
from google import genai
from google.genai import types

# === [SEC-01: ENVIRONMENT & CLIENTS] ===
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip()
FINNHUB_API_KEY = os.environ.get("FINNHUB_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
BACKOFFICE_LIMIT = int((os.environ.get("BACKOFFICE_LIMIT") or "0").strip() or "0")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("Missing SUPABASE_URL or SUPABASE_KEY environment variables.")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

TV_SCAN_URL = "https://scanner.tradingview.com/america/scan"
TV_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Content-Type": "application/json",
}

SP_SECTOR_MAP = {
    "Electronic Technology": "Information Technology",
    "Technology Services": "Information Technology",
    "Health Technology": "Health Care",
    "Health Services": "Health Care",
    "Finance": "Financials",
    "Retail Trade": "Consumer Discretionary",
    "Consumer Durables": "Consumer Discretionary",
    "Consumer Services": "Consumer Discretionary",
    "Consumer Non-Durables": "Consumer Staples",
    "Producer Manufacturing": "Industrials",
    "Industrial Services": "Industrials",
    "Transportation": "Industrials",
    "Commercial Services": "Industrials",
    "Communications": "Communication Services",
    "Energy Minerals": "Energy",
    "Non-Energy Minerals": "Materials",
    "Process Industries": "Materials",
    "Utilities": "Utilities",
    "Real Estate": "Real Estate",
    "Technology": "Information Technology",
    "Healthcare": "Health Care",
    "Financial Services": "Financials",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Basic Materials": "Materials",
}


# === [SEC-02: SYMBOL & EXCHANGE NORMALIZATION HELPERS] ===
def clean_ticker(raw_symbol: str) -> str:
    s = str(raw_symbol or "").strip().upper()
    return s.split(":", 1)[1] if ":" in s else s


def normalize_exchange(raw_exch: str) -> str:
    ex = str(raw_exch or "").strip().upper()
    if "NASDAQ" in ex:
        return "NASDAQ"
    if "NYSE ARCA" in ex or "ARCA" in ex:
        return "NYSE ARCA"
    if "NYSE MKT" in ex or "AMEX" in ex or "AMERICAN" in ex:
        return "AMEX"
    if "NYSE" in ex or "NEW YORK" in ex:
        return "NYSE"
    if "BATS" in ex or "CBOE" in ex:
        return "CBOE"
    return ex


def normalize_sp_sector(raw_sector: str) -> str:
    if not raw_sector:
        return ""
    s = str(raw_sector).strip()
    return SP_SECTOR_MAP.get(s, s)


# === [SEC-03: TRADINGVIEW METADATA FETCH (NEW/INCOMPLETE ONLY)] ===
def fetch_tv_company_meta(symbols: list[str]) -> dict[str, dict]:
    if not symbols:
        return {}
    tv_tickers = []
    for sym in symbols:
        c = clean_ticker(sym)
        for ex in ("NASDAQ", "NYSE", "AMEX"):
            tv_tickers.append(f"{ex}:{c}")

    out: dict[str, dict] = {}
    for i in range(0, len(tv_tickers), 150):
        chunk = tv_tickers[i : i + 150]
        payload = {
            "symbols": {"tickers": chunk, "query": {"types": []}},
            "columns": ["name", "description", "exchange", "sector", "industry"],
        }
        try:
            resp = requests.post(TV_SCAN_URL, json=payload, headers=TV_HEADERS, timeout=20)
            if resp.status_code != 200:
                continue
            for item in resp.json().get("data", []):
                full_s = str(item.get("s", "")).upper()
                d = item.get("d", [])
                if len(d) < 5:
                    continue
                base = clean_ticker(full_s)
                ex_from_prefix = full_s.split(":", 1)[0] if ":" in full_s else ""
                ex_val = normalize_exchange(d[2] or ex_from_prefix)
                if base not in out:
                    out[base] = {
                        "company_name": str(d[1] or base).strip(),
                        "exchange": ex_val,
                        "sector": normalize_sp_sector(d[3]),
                        "industry": str(d[4] or "").strip(),
                    }
        except Exception as e:
            print(f"[TV Meta] Warning: {e}")
    return out


# === [SEC-04: FINNHUB PROFILE & LOGO VERIFICATION (NEW/INCOMPLETE ONLY)] ===
def _is_valid_image_url(url: str) -> bool:
    if not url or not str(url).startswith("http"):
        return False
    try:
        r = requests.get(url, timeout=6, allow_redirects=True, stream=True)
        ctype = str(r.headers.get("Content-Type", "")).lower()
        ok = r.status_code == 200 and ("image" in ctype or "svg" in ctype or "octet-stream" in ctype)
        r.close()
        return ok
    except Exception:
        return False


def fetch_finnhub_profile_and_logo(clean_sym: str) -> dict:
    res = {"company_name": "", "exchange": "", "industry": "", "logo_url": ""}
    if FINNHUB_API_KEY:
        url = f"https://finnhub.io/api/v1/stock/profile2?symbol={clean_sym}&token={FINNHUB_API_KEY}"
        for attempt in range(3):
            try:
                r = requests.get(url, timeout=12)
                if r.status_code == 429:
                    print(f"[Finnhub] Rate limit on {clean_sym}, cooling down 30s...")
                    time.sleep(30)
                    continue
                if r.status_code == 200:
                    data = r.json() or {}
                    res["company_name"] = str(data.get("name") or "").strip()
                    res["exchange"] = normalize_exchange(data.get("exchange") or "")
                    res["industry"] = str(data.get("finnhubIndustry") or "").strip()
                    raw_logo = str(data.get("logo") or "").strip()
                    if raw_logo and _is_valid_image_url(raw_logo):
                        res["logo_url"] = raw_logo
                break
            except Exception as e:
                print(f"[Finnhub] Error on {clean_sym}: {e}")
                time.sleep(2)

    if not res["logo_url"]:
        candidates = [
            f"https://financialmodelingprep.com/image-stock/{clean_sym}.png",
            f"https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/{clean_sym}.png",
            f"https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/{clean_sym}.svg",
        ]
        for cand in candidates:
            if _is_valid_image_url(cand):
                res["logo_url"] = cand
                break

    return res


# === [SEC-05: GEMINI SUB-INDUSTRY & HEBREW SUMMARY (NEW/INCOMPLETE ONLY)] ===
def generate_ai_profiles(rows_to_enrich: list[dict], existing_sub_industries: list[str]) -> dict[str, dict]:
    if not GEMINI_API_KEY or not rows_to_enrich:
        return {}

    client = genai.Client(api_key=GEMINI_API_KEY)
    canonical_hint = ", ".join(sorted(set(existing_sub_industries))[:120])
    out: dict[str, dict] = {}

    for i in range(0, len(rows_to_enrich), 15):
        batch = rows_to_enrich[i : i + 15]
        items_text = "\n".join(
            f"- {r['symbol']} ({r.get('company_name') or r['symbol']}): Sector={r.get('sector')}, Industry={r.get('industry')}"
            for r in batch
        )
        prompt = f"""
You are a senior Wall Street equity analyst writing for an Israeli swing trader.
For each company below, return a JSON object mapping the exact ticker symbol to:
1. "sub_industry": Standardized English sub-industry (2-4 words, Title Case). Prefer reusing an existing label if accurate: [{canonical_hint}]
2. "short_summary": Crisp 2-sentence business overview in natural Hebrew explaining core products/services, customers, and competitive positioning.

Companies:
{items_text}

Return ONLY valid JSON: {{"TICKER": {{"sub_industry": "...", "short_summary": "..."}}}}
""".strip()

        for model_name in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                )
                raw_txt = (resp.text or "").strip()
                raw_txt = re.sub(r"^```json\s*|\s*```$", "", raw_txt)
                parsed = json.loads(raw_txt)
                if isinstance(parsed, dict):
                    for sym_k, val in parsed.items():
                        if isinstance(val, dict):
                            out[sym_k.upper()] = {
                                "sub_industry": str(val.get("sub_industry") or "").strip(),
                                "short_summary": str(val.get("short_summary") or "").strip(),
                            }
                break
            except Exception as e:
                print(f"[Gemini] Attempt with {model_name} failed: {e}")
                time.sleep(5)

        if i + 15 < len(rows_to_enrich):
            time.sleep(4)

    return out


# === [SEC-06: FINNHUB EARNINGS CALENDAR (ALL ACTIVE STOCKS, FAST)] ===
def fetch_upcoming_earnings_map(active_clean_symbols: set[str]) -> dict[str, str]:
    if not FINNHUB_API_KEY or not active_clean_symbols:
        return {}

    today = datetime.now(timezone.utc).date()
    earnings_map: dict[str, str] = {}

    for step in range(7):
        start_dt = today + timedelta(days=step * 14)
        end_dt = start_dt + timedelta(days=13)
        url = (
            f"https://finnhub.io/api/v1/calendar/earnings"
            f"?from={start_dt.isoformat()}&to={end_dt.isoformat()}&token={FINNHUB_API_KEY}"
        )
        try:
            r = requests.get(url, timeout=15)
            if r.status_code == 200:
                for item in r.json().get("earningsCalendar", []):
                    sym = clean_ticker(item.get("symbol", ""))
                    ed = str(item.get("date") or "").strip()
                    if sym in active_clean_symbols and ed:
                        if sym not in earnings_map or ed < earnings_map[sym]:
                            earnings_map[sym] = ed
        except Exception as e:
            print(f"[Earnings] Window {start_dt}..{end_dt} warning: {e}")
        time.sleep(0.45)

    return earnings_map


# === [SEC-07: MAIN ORCHESTRATION] ===
def main() -> None:
    print("=== Starting Deep Dive BackOffice Sync ===")

    wl_resp = supabase.table("watchlist").select("symbol, source, is_active").eq("is_active", True).execute()
    wl_rows = wl_resp.data or []
    if not wl_rows:
        print("No active symbols in watchlist.")
        return

    prof_resp = supabase.table("company_profiles").select("*").execute()
    prof_rows = prof_resp.data or []
    prof_by_sym = {str(r["symbol"]).upper(): r for r in prof_rows if r.get("symbol")}
    prof_by_clean = {clean_ticker(r["symbol"]): r for r in prof_rows if r.get("symbol")}

    existing_subs = [str(r["sub_industry"]).strip() for r in prof_rows if r.get("sub_industry")]

    # Identify ONLY new or incomplete profiles
    incomplete_items = []
    for w in wl_rows:
        sym = str(w["symbol"]).strip().upper()
        csym = clean_ticker(sym)
        existing = prof_by_sym.get(sym) or prof_by_clean.get(csym)

        if not existing:
            incomplete_items.append({"symbol": sym, "clean_sym": csym, "existing": {}})
            continue

        norm_sec = normalize_sp_sector(existing.get("sector") or "")
        needs_sector_fix = bool(existing.get("sector")) and norm_sec != str(existing.get("sector")).strip()
        missing_any = any(
            not str(existing.get(col) or "").strip()
            for col in ("company_name", "exchange", "sector", "industry", "sub_industry", "short_summary", "logo_url")
        )
        if missing_any or needs_sector_fix:
            incomplete_items.append({"symbol": sym, "clean_sym": csym, "existing": existing})

    if BACKOFFICE_LIMIT > 0:
        incomplete_items = incomplete_items[:BACKOFFICE_LIMIT]

    skipped_count = len(wl_rows) - len(incomplete_items)
    print(f"Watchlist total: {len(wl_rows)} | Complete (skipped): {skipped_count} | New/Incomplete: {len(incomplete_items)}")

    if incomplete_items:
        target_syms = [x["symbol"] for x in incomplete_items]
        tv_meta = fetch_tv_company_meta(target_syms)

        ai_candidates = []
        base_upserts = []

        for item in incomplete_items:
            sym = item["symbol"]
            csym = item["clean_sym"]
            ex_row = dict(item["existing"])
            tv = tv_meta.get(csym, {})

            company_name = str(ex_row.get("company_name") or tv.get("company_name") or "").strip()
            exchange = normalize_exchange(ex_row.get("exchange") or tv.get("exchange") or "")
            sector = normalize_sp_sector(ex_row.get("sector") or tv.get("sector") or "")
            industry = str(ex_row.get("industry") or tv.get("industry") or "").strip()
            logo_url = str(ex_row.get("logo_url") or "").strip()
            sub_industry = str(ex_row.get("sub_industry") or "").strip()
            short_summary = str(ex_row.get("short_summary") or "").strip()

            if not logo_url or not company_name or not industry or not exchange:
                fh = fetch_finnhub_profile_and_logo(csym)
                time.sleep(1.3)
                company_name = company_name or fh["company_name"] or csym
                exchange = exchange or fh["exchange"]
                industry = industry or fh["industry"]
                logo_url = logo_url or fh["logo_url"]

            record = {
                "symbol": sym,
                "company_name": company_name or csym,
                "exchange": exchange or None,
                "sector": sector or None,
                "industry": industry or None,
                "sub_industry": sub_industry or None,
                "short_summary": short_summary or None,
                "logo_url": logo_url or None,
            }
            base_upserts.append(record)

            if not sub_industry or not short_summary:
                ai_candidates.append(record)

        if base_upserts:
            supabase.table("company_profiles").upsert(base_upserts, on_conflict="symbol").execute()
            print(f"Upserted {len(base_upserts)} base company_profiles records.")

        if ai_candidates:
            print(f"Generating Gemini AI sub_industry & Hebrew summary for {len(ai_candidates)} stocks...")
            ai_map = generate_ai_profiles(ai_candidates, existing_subs)
            for rec in ai_candidates:
                sym = rec["symbol"]
                ai_res = ai_map.get(sym) or ai_map.get(clean_ticker(sym))
                if ai_res:
                    patch = {}
                    if not rec.get("sub_industry") and ai_res.get("sub_industry"):
                        patch["sub_industry"] = ai_res["sub_industry"]
                    if not rec.get("short_summary") and ai_res.get("short_summary"):
                        patch["short_summary"] = ai_res["short_summary"]
                    if patch:
                        supabase.table("company_profiles").update(patch).eq("symbol", sym).execute()
            print("Completed Gemini AI profile enrichment.")

    # Step 2: Refresh upcoming earnings dates for all active stocks
    clean_to_full: dict[str, list[str]] = {}
    for w in wl_rows:
        s = str(w["symbol"]).strip().upper()
        clean_to_full.setdefault(clean_ticker(s), []).append(s)

    earnings_map = fetch_upcoming_earnings_map(set(clean_to_full.keys()))
    snap_resp = supabase.table("stocks_snapshot").select("symbol").execute()
    existing_snap_syms = {str(r["symbol"]).upper() for r in (snap_resp.data or []) if r.get("symbol")}

    updated_earnings = 0
    for csym, ed_date in earnings_map.items():
        for full_sym in clean_to_full.get(csym, []):
            if full_sym in existing_snap_syms:
                supabase.table("stocks_snapshot").update({"next_earnings_date": ed_date}).eq("symbol", full_sym).execute()
                updated_earnings += 1

    print(f"Updated next_earnings_date for {updated_earnings} stocks in stocks_snapshot.")
    print("=== Deep Dive BackOffice Sync Finished Successfully ===")


if __name__ == "__main__":
    main()
