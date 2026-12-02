import html
import os
import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
from supabase import Client, create_client

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "he-IL,he;q=0.9,en-US;q=0.8,en;q=0.7",
}


def get_supabase_client() -> Client:
    """יוצר חיבור ל-Supabase מתוך משתני סביבה או Streamlit secrets."""
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = (
        os.environ.get("SUPABASE_KEY", "").strip()
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.environ.get("SUPABASE_ANON_KEY", "").strip()
    )

    if not url or not key:
        try:
            import streamlit as st
            url = url or st.secrets.get("SUPABASE_URL", "") or st.secrets.get("supabase", {}).get("url", "")
            key = key or st.secrets.get("SUPABASE_KEY", "") or st.secrets.get("supabase", {}).get("key", "")
        except Exception:
            pass

    if not url or not key:
        raise RuntimeError("חסרים מפתחות חיבור ל-Supabase (SUPABASE_URL / SUPABASE_KEY).")

    return create_client(url, key)


def _normalize_price_unit(
    price_val: float,
    last_known_price: Optional[float],
    max_daily_jump_pct: float = 0.25,
) -> float:
    """מנרמל שער משקלים לאגורות אם האתר החזיר ערך בשקלים (למשל 6.35 במקום 635)."""
    if not last_known_price or last_known_price <= 0:
        return price_val

    if abs(price_val - last_known_price) / last_known_price <= max_daily_jump_pct:
        return price_val

    if abs((price_val * 100.0) - last_known_price) / last_known_price <= max_daily_jump_pct:
        return price_val * 100.0

    return price_val


def _is_valid_price(
    price_agorot: Optional[float],
    fund_id: str,
    last_known_price: Optional[float],
    max_daily_jump_pct: float = 0.25,
) -> bool:
    """בדיקת שפיות: מוודא שהשער חיובי, לא שווה למספר הנייר, וללא קפיצה חריגה."""
    if price_agorot is None or price_agorot <= 5 or price_agorot > 50000:
        return False

    try:
        if int(round(price_agorot)) == int(fund_id):
            return False
    except ValueError:
        pass

    if last_known_price and last_known_price > 0:
        ratio = abs(price_agorot - last_known_price) / last_known_price
        if ratio > max_daily_jump_pct:
            return False

    return True


def _fetch_from_themarker(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 1 (ראשי): דף הקרן באתר TheMarker Finance."""
    candidate_urls = [
        f"https://finance.themarker.com/mtf/{fund_id}",
        f"https://finance.themarker.com/etf/{fund_id}",
    ]
    patterns = [
        r"מחיר\s*קנייה\s*\|\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)",
        r"מחיר\s*פדיון\s*\|\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)",
        r"שער\s*\|\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)\s*\|\s*%\s*שינוי",
    ]

    for url in candidate_urls:
        try:
            resp = session.get(url, headers=BROWSER_HEADERS, timeout=12, allow_redirects=True)
            if resp.status_code != 200:
                continue

            cleaned = re.sub(
                r"<(script|style)[^>]*>.*?</\1>",
                " ",
                resp.text,
                flags=re.DOTALL | re.IGNORECASE,
            )
            text = html.unescape(re.sub(r"<[^>]+>", "\n", cleaned))
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            joined = " | ".join(lines)

            for pat in patterns:
                m = re.search(pat, joined)
                if m:
                    return float(m.group(1).replace(",", "")), "themarker"
        except Exception:
            continue

    return None


def _fetch_from_bizportal(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 2: דף הקרן באתר ביזפורטל."""
    section = "tradedfunds" if fund_id.startswith("11") else "mutualfunds"
    url = f"https://www.bizportal.co.il/{section}/quote/generalview/{fund_id}"
    resp = session.get(url, headers=BROWSER_HEADERS, timeout=10)
    if resp.status_code != 200:
        return None

    html_text = resp.text
    patterns = [
        r'class=["\']num["\'][^>]*>\s*([0-9]{2,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)\s*<',
        r'(?:מחיר\s*קנייה|שער\s*בסיס|שער\s*אחרון)[^0-9]{0,60}(?<!\d)([0-9]{2,4}(?:\.[0-9]{1,4})?)(?!\d)',
    ]
    for pat in patterns:
        m = re.search(pat, html_text)
        if m:
            return float(m.group(1).replace(",", "")), "bizportal"

    return None


def _fetch_from_sponser(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 3: דף הקרן/נייר באתר ספונסר (sponser.co.il)."""
    candidate_urls = [
        f"https://www.sponser.co.il/Fund.aspx?Id={fund_id}",
        f"https://www.sponser.co.il/Paper.aspx?Id={fund_id}",
    ]
    patterns = [
        r'(?:מחיר\s*קנייה|מחיר\s*פדיון|שער\s*אחרון|שער\s*בסיס)[^0-9]{0,80}(?<!\d)([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)(?!\d)',
        r'id=["\'][^"\']*(?:lblPrice|lblBuyPrice|LastRate)[^"\']*["\'][^>]*>\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)\s*<',
    ]

    for url in candidate_urls:
        try:
            resp = session.get(url, headers=BROWSER_HEADERS, timeout=6)
            if resp.status_code != 200:
                continue
            html_text = resp.text
            for pat in patterns:
                m = re.search(pat, html_text)
                if m:
                    return float(m.group(1).replace(",", "")), "sponser"
        except Exception:
            continue

    return None


def _fetch_from_investing(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 4: Investing.com (איתור הדף לפי ISIN או מספר נייר וחילוץ השער האחרון)."""
    search_terms = [t for t in [isin, fund_id] if t]
    quote_path: Optional[str] = None

    for term in search_terms:
        try:
            search_url = f"https://api.investing.com/api/search/v2/search?q={term}"
            headers = {
                **BROWSER_HEADERS,
                "Accept": "application/json",
                "domain-id": "il",
            }
            s_resp = session.get(search_url, headers=headers, timeout=6)
            if s_resp.status_code == 200:
                s_data = s_resp.json()
                quotes = s_data.get("quotes") or []
                for q in quotes:
                    url_candidate = q.get("url") or ""
                    if url_candidate.startswith("/"):
                        quote_path = url_candidate
                        break
            if quote_path:
                break
        except Exception:
            continue

    if not quote_path:
        return None

    page_url = f"https://il.investing.com{quote_path}"
    p_resp = session.get(page_url, headers=BROWSER_HEADERS, timeout=8)
    if p_resp.status_code != 200:
        return None

    html_text = p_resp.text
    patterns = [
        r'data-test=["\']instrument-price-last["\'][^>]*>\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)\s*<',
        r'id=["\']last_last["\'][^>]*>\s*([0-9]{1,4}(?:,[0-9]{3})*(?:\.[0-9]{1,4})?)\s*<',
        r'"last"\s*:\s*([0-9]+(?:\.[0-9]+)?)',
    ]
    for pat in patterns:
        m = re.search(pat, html_text)
        if m:
            return float(m.group(1).replace(",", "")), "investing"

    return None


def _fetch_from_maya(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 5: API של מאיה (הבורסה לניירות ערך בתל אביב)."""
    url = f"https://mayaapi.tase.co.il/api/fund/details?fundId={fund_id}"
    headers = {
        **BROWSER_HEADERS,
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://maya.tase.co.il",
        "Referer": f"https://maya.tase.co.il/fund/{fund_id}",
        "X-Maya-With": "allow",
    }
    resp = session.get(url, headers=headers, timeout=4)
    if resp.status_code != 200:
        return None

    data = resp.json()
    if not isinstance(data, dict):
        return None

    payload = data.get("FundDetails") or data.get("Data") or data
    raw_price = (
        payload.get("PurchasePrice")
        or payload.get("RedemptionPrice")
        or payload.get("UnitValue")
        or payload.get("LastPrice")
    )
    if raw_price is None:
        return None

    price_val = float(str(raw_price).replace(",", "").strip())
    return price_val, "maya_api"


def _fetch_from_funder(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 6: דף הקרן באתר Funder."""
    url = f"https://www.funder.co.il/fund/{fund_id}"
    resp = session.get(url, headers=BROWSER_HEADERS, timeout=4)
    if resp.status_code != 200:
        return None

    html_text = resp.text
    patterns = [
        r'"(?:buyPrice|PurchasePrice|redemptionPrice|RedemptionPrice)"\s*:\s*([0-9]+(?:\.[0-9]+)?)',
        r'מחיר\s*(?:קנייה|פדיון)[^0-9]{0,60}(?<!\d)([0-9]{2,4}(?:\.[0-9]{1,4})?)(?!\d)',
    ]
    for pat in patterns:
        m = re.search(pat, html_text)
        if m:
            return float(m.group(1)), "funder"

    return None


def _fetch_from_yahoo(
    fund_id: str,
    session: requests.Session,
    isin: Optional[str] = None,
) -> Optional[Tuple[float, str]]:
    """מקור 7: Yahoo Finance (רלוונטי בעיקר לקרנות סל סחירות עם סיומת .TA)."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{fund_id}.TA?range=5d&interval=1d"
    resp = session.get(url, headers=BROWSER_HEADERS, timeout=6)
    if resp.status_code != 200:
        return None

    data = resp.json()
    result = (data.get("chart") or {}).get("result")
    if not result:
        return None

    meta = result[0].get("meta") or {}
    closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []

    for close_val in reversed(closes):
        if close_val is not None and close_val > 0:
            price_val = float(close_val)
            if meta.get("currency") == "ILS" and price_val < 50:
                price_val *= 100.0
            return price_val, "yahoo_finance"

    return None


# רישום כל המקורות הזמינים במערכת (להוספת מקור עתידי: הוסף פונקציה למעלה ורשום כאן)
SOURCES_REGISTRY: Dict[str, Callable[..., Optional[Tuple[float, str]]]] = {
    "themarker": _fetch_from_themarker,
    "bizportal": _fetch_from_bizportal,
    "sponser": _fetch_from_sponser,
    "investing": _fetch_from_investing,
    "maya": _fetch_from_maya,
    "funder": _fetch_from_funder,
    "yahoo": _fetch_from_yahoo,
}

# סדר עדיפויות ברירת מחדל: TheMarker ראשון, אחריו Bizportal, ואז שאר מקורות הגיבוי
DEFAULT_SOURCE_ORDER: List[str] = [
    "themarker",
    "bizportal",
    "sponser",
    "investing",
    "maya",
    "funder",
    "yahoo",
]


def resolve_sources_list(source_spec: Optional[str] = None) -> List[str]:
    """ממיר מחרוזת מקור (כמו 'auto' או 'bizportal' או 'bizportal,themarker') לרשימת מפתחות תקינים."""
    if not source_spec or source_spec.strip().lower() in ("auto", "default", "all"):
        return list(DEFAULT_SOURCE_ORDER)

    requested = [s.strip().lower() for s in source_spec.split(",") if s.strip()]
    valid = [s for s in requested if s in SOURCES_REGISTRY]
    if not valid:
        raise ValueError(
            f"מקור לא מוכר: '{source_spec}'. המקורות הזמינים: {', '.join(SOURCES_REGISTRY.keys())}"
        )
    return valid


def fetch_single_fund_quote(
    fund_id: str,
    target_date: str,
    last_known_price: Optional[float] = None,
    isin: Optional[str] = None,
    session: Optional[requests.Session] = None,
    sources_order: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """מנסה למשוך את השער העדכני לקרן בודדת לפי סדר העדיפויות המבוקש ושומר תחת target_date."""
    own_session = session is None
    sess = session or requests.Session()

    active_keys = sources_order if sources_order else DEFAULT_SOURCE_ORDER
    fetchers = [SOURCES_REGISTRY[k] for k in active_keys if k in SOURCES_REGISTRY]

    try:
        for fetcher in fetchers:
            try:
                res = fetcher(fund_id, sess, isin=isin)
                if res:
                    raw_price, src_name = res
                    price_val = _normalize_price_unit(raw_price, last_known_price)
                    if _is_valid_price(price_val, fund_id, last_known_price):
                        return {
                            "fund_id": fund_id,
                            "price_date": target_date,
                            "price_agorot": round(price_val, 4),
                            "source": src_name,
                        }
            except Exception:
                continue
        return None
    finally:
        if own_session:
            sess.close()


def delete_prices_for_date(target_date: str, supabase: Optional[Client] = None) -> None:
    """מוחק שערים של תאריך מסוים (שימושי לבדיקות או איפוס יום מסחר)."""
    client = supabase or get_supabase_client()
    client.table("il_fund_prices").delete().eq("price_date", target_date).execute()
    print(f"נמחקו רשומות שערים עבור תאריך {target_date}.")


def sync_il_cpi_monthly(supabase: Optional[Client] = None) -> int:
    """
    מושך את נתוני מדד המחירים לצרכן הכללי (קוד 120010) מ-API הרשמי של הלמ"ס
    ומעדכן את טבלת il_cpi_monthly (מחזיר את מספר החודשים שסונכרנו).
    """
    client = supabase or get_supabase_client()
    cbs_url = "https://api.cbs.gov.il/index/data/price?id=120010&format=json&download=false&last=100"

    try:
        resp = requests.get(cbs_url, headers=BROWSER_HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"אזהרה: API הלמ\"ס החזיר סטטוס {resp.status_code}")
            return 0

        payload = resp.json()
        month_blocks = payload.get("month") or []
        if not month_blocks or not isinstance(month_blocks, list):
            return 0

        raw_dates = month_blocks[0].get("date") or []
        parsed_items: List[Dict[str, Any]] = []

        for item in raw_dates:
            y = item.get("year")
            m = item.get("month")
            if not y or not m:
                continue
            cpi_month = f"{int(y):04d}-{int(m):02d}"
            if cpi_month < "2019-12":
                continue

            val = float(item["value"]) if item.get("value") is not None else None
            pct = float(item["percent"]) if item.get("percent") is not None else None
            parsed_items.append({
                "cpi_month": cpi_month,
                "index_value": val,
                "monthly_change_pct": pct,
            })

        parsed_items.sort(key=lambda x: x["cpi_month"])
        records_to_upsert: List[Dict[str, Any]] = []

        for i, rec in enumerate(parsed_items):
            pct_val = rec["monthly_change_pct"]
            if pct_val is None and i > 0:
                prev_v = parsed_items[i - 1]["index_value"]
                curr_v = rec["index_value"]
                if prev_v and curr_v and prev_v > 0:
                    pct_val = ((curr_v / prev_v) - 1.0) * 100.0

            if pct_val is not None and rec["cpi_month"] >= "2020-01":
                records_to_upsert.append({
                    "cpi_month": rec["cpi_month"],
                    "index_value": round(rec["index_value"], 4) if rec["index_value"] is not None else None,
                    "monthly_change_pct": round(pct_val, 4),
                    "source": "cbs_api",
                })

        if records_to_upsert:
            client.table("il_cpi_monthly").upsert(records_to_upsert, on_conflict="cpi_month").execute()

        return len(records_to_upsert)
    except Exception as exc:
        print(f"אזהרה: לא ניתן היה לסנכרן נתוני אינפלציה מהלמ\"ס ({exc})")
        return 0


def sync_all_active_fund_prices(
    supabase: Optional[Client] = None,
    target_date: Optional[str] = None,
    include_cpi: bool = True,
    sources_order: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    מושך שער עדכני לכל הקרנות הפעילות (is_active = True) ושומר ב-il_fund_prices
    רק אם השער השתנה לעומת השער האחרון שלפני run_date (כדי למנוע כפילויות שמאפסות שינוי יומי,
    תוך דריסת רשומה קיימת של run_date במידה והתקבל שער מעודכן יותר).
    """
    client = supabase or get_supabase_client()
    run_date = target_date or datetime.now(ISRAEL_TZ).date().isoformat()
    active_sources = sources_order if sources_order else DEFAULT_SOURCE_ORDER

    funds_resp = client.table("il_funds").select("fund_id, name, isin").eq("is_active", True).execute()
    active_funds = funds_resp.data or []
    if not active_funds:
        return {
            "updated_count": 0,
            "unchanged_count": 0,
            "cleaned_duplicates_count": 0,
            "total_active": 0,
            "failed_funds": [],
            "details": [],
            "cpi_synced": 0,
            "target_date": run_date,
            "sources_used": active_sources,
            "timestamp": datetime.now(ISRAEL_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        }

    # שליפת השער האחרון שלפני run_date + בדיקה אם כבר קיימת רשומה עבור run_date
    last_prev_records: Dict[str, Tuple[str, float]] = {}
    existing_today_prices: Dict[str, float] = {}

    for f in active_funds:
        fid = f["fund_id"]
        p_resp = (
            client.table("il_fund_prices")
            .select("price_date, price_agorot")
            .eq("fund_id", fid)
            .lt("price_date", run_date)
            .order("price_date", desc=True)
            .limit(1)
            .execute()
        )
        if p_resp.data:
            last_prev_records[fid] = (
                str(p_resp.data[0]["price_date"]),
                float(p_resp.data[0]["price_agorot"]),
            )

        today_resp = (
            client.table("il_fund_prices")
            .select("price_agorot")
            .eq("fund_id", fid)
            .eq("price_date", run_date)
            .limit(1)
            .execute()
        )
        if today_resp.data:
            existing_today_prices[fid] = float(today_resp.data[0]["price_agorot"])

    records_to_upsert: List[Dict[str, Any]] = []
    failed_funds: List[Dict[str, str]] = []
    details: List[Dict[str, Any]] = []
    unchanged_count = 0
    cleaned_duplicates_count = 0

    with requests.Session() as sess:
        for f in active_funds:
            fid = f["fund_id"]
            fname = f["name"]
            fisin = f.get("isin")
            prev_rec = last_prev_records.get(fid)
            prev_date = prev_rec[0] if prev_rec else None
            prev_price = prev_rec[1] if prev_rec else None

            quote = fetch_single_fund_quote(
                fid,
                target_date=run_date,
                last_known_price=prev_price,
                isin=fisin,
                session=sess,
                sources_order=active_sources,
            )
            if quote:
                fetched_price = float(quote["price_agorot"])
                if prev_price is not None and abs(fetched_price - prev_price) < 0.0001:
                    # השער במקור שנבחר זהה ליום המסחר האחרון — לא שומרים שורה כפולה
                    unchanged_count += 1
                    if fid in existing_today_prices and abs(existing_today_prices[fid] - prev_price) < 0.0001:
                        client.table("il_fund_prices").delete().eq("fund_id", fid).eq("price_date", run_date).execute()
                        cleaned_duplicates_count += 1

                    details.append({
                        "fund_id": fid,
                        "name": fname,
                        "price_date": prev_date or run_date,
                        "price_agorot": round(prev_price, 4),
                        "source": quote["source"],
                        "status": "unchanged",
                    })
                else:
                    records_to_upsert.append(quote)
                    details.append({**quote, "name": fname, "status": "ok"})
            else:
                failed_funds.append({"fund_id": fid, "name": fname})
                details.append({"fund_id": fid, "name": fname, "status": "failed"})
            time.sleep(0.25)

    if records_to_upsert:
        client.table("il_fund_prices").upsert(records_to_upsert, on_conflict="fund_id,price_date").execute()

    cpi_count = sync_il_cpi_monthly(supabase=client) if include_cpi else 0

    return {
        "updated_count": len(records_to_upsert),
        "unchanged_count": unchanged_count,
        "cleaned_duplicates_count": cleaned_duplicates_count,
        "total_active": len(active_funds),
        "failed_funds": failed_funds,
        "details": details,
        "cpi_synced": cpi_count,
        "target_date": run_date,
        "sources_used": active_sources,
        "timestamp": datetime.now(ISRAEL_TZ).strftime("%Y-%m-%d %H:%M:%S"),
    }


if __name__ == "__main__":
    client = get_supabase_client()

    delete_date = os.environ.get("DELETE_TEST_DATE", "").strip()
    if delete_date:
        delete_prices_for_date(delete_date, supabase=client)

    source_env = os.environ.get("FETCH_SOURCE", "auto").strip()
    target_date_env = os.environ.get("TARGET_FETCH_DATE", "").strip() or None
    chosen_sources = resolve_sources_list(source_env)

    print(f"מתחיל סנכרון שערי קרנות ישראליות (מקורות פעילים: {', '.join(chosen_sources)})...")
    summary = sync_all_active_fund_prices(
        supabase=client,
        target_date=target_date_env,
        include_cpi=True,
        sources_order=chosen_sources,
    )
    print(
        f"עודכנו {summary['updated_count']} מתוך {summary['total_active']} קרנות "
        f"(ללא שינוי: {summary['unchanged_count']}) "
        f"עבור תאריך {summary['target_date']} | סונכרנו {summary['cpi_synced']} חודשי מדד ({summary['timestamp']})."
    )
    for item in summary["details"]:
        if item["status"] == "ok":
            print(f"  [OK] {item['fund_id']} ({item['name']}): {item['price_agorot']} אג' | מקור: {item['source']}")
        elif item["status"] == "unchanged":
            print(
                f"  [UNCHANGED] {item['fund_id']} ({item['name']}): {item['price_agorot']} אג' "
                f"(זהה לשער מ-{item['price_date']}) | מקור: {item['source']}"
            )
        else:
            print(f"  [FAIL] {item['fund_id']} ({item['name']}): לא נמצא שער תקין במקורות שנבחרו")
