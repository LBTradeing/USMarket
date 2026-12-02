import re
import requests
from bs4 import BeautifulSoup

TEST_FUNDS = ["5119854", "5122957", "5135074"]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "he-IL,he;q=0.9,en-US;q=0.8,en;q=0.7",
}


def fetch_from_maya(fund_id: str) -> dict:
    """פנייה ל-JSON API של הבורסה (MAYA)."""
    url = f"https://mayaapi.tase.co.il/api/fund/details?fundId={fund_id}"
    maya_headers = {
        **HEADERS,
        "Accept": "application/json, text/plain, */*",
        "Referer": f"https://maya.tase.co.il/he/funds/mutual-funds/{fund_id}",
        "Origin": "https://maya.tase.co.il",
    }
    try:
        resp = requests.get(url, headers=maya_headers, timeout=12)
        if resp.status_code != 200:
            return {"ok": False, "error": f"HTTP {resp.status_code}"}
        data = resp.json()
        price = (
            data.get("PurchasePrice")
            or data.get("RedemptionPrice")
            or data.get("UnitValuePrice")
            or data.get("BasePrice")
        )
        rate_date = data.get("RatesDate") or data.get("BaseDate") or data.get("LastUpdateDate")
        if price:
            return {"ok": True, "price": float(price), "date": rate_date}
        return {"ok": False, "error": f"No price field in keys: {list(data.keys())[:8]}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def fetch_from_sponser(fund_id: str) -> dict:
    """חילוץ שער מדף הטבלה של ספונסר."""
    url = f"https://finance.sponser.co.il/finance/table/?s={fund_id}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return {"ok": False, "error": f"HTTP {resp.status_code}"}
        soup = BeautifulSoup(resp.text, "html.parser")
        for tbl in soup.find_all("table"):
            for row in tbl.find_all("tr"):
                cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
                if len(cells) >= 3:
                    for cell in cells:
                        clean = cell.replace(",", "").replace("₪", "").strip()
                        if re.fullmatch(r"\d+\.\d{1,4}", clean):
                            val = float(clean)
                            if 10 < val < 50000:
                                date_match = re.search(r"\d{2}/\d{2}/\d{2,4}", " ".join(cells))
                                return {
                                    "ok": True,
                                    "price": val,
                                    "date": date_match.group(0) if date_match else "unknown",
                                    "raw_row": cells[:6],
                                }
        return {"ok": False, "error": "No matching price row found in HTML tables"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def fetch_from_investing(fund_id: str) -> dict:
    """חיפוש ושליפת שער מאינווסטינג ישראל."""
    search_url = f"https://il.investing.com/search/?q={fund_id}"
    try:
        resp = requests.get(search_url, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return {"ok": False, "error": f"HTTP {resp.status_code} (likely Cloudflare block)"}
        soup = BeautifulSoup(resp.text, "html.parser")
        link = soup.find("a", href=re.compile(r"^/funds/"))
        if not link:
            return {"ok": False, "error": "Fund link not found in search results"}
        fund_url = f"https://il.investing.com{link['href']}"
        fund_resp = requests.get(fund_url, headers=HEADERS, timeout=12)
        if fund_resp.status_code != 200:
            return {"ok": False, "error": f"Fund page HTTP {fund_resp.status_code}"}
        fund_soup = BeautifulSoup(fund_resp.text, "html.parser")
        price_el = fund_soup.find(attrs={"data-test": "instrument-price-last"})
        if price_el:
            val = float(price_el.get_text(strip=True).replace(",", ""))
            return {"ok": True, "price": val, "url": fund_url}
        return {"ok": False, "error": "instrument-price-last element not found"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def test_fallback_chain(fund_id: str):
    print(f"\n=== בדיקת קרן {fund_id} ===")
    sources = [
        ("1. MAYA (TASE API)", fetch_from_maya),
        ("2. Sponser", fetch_from_sponser),
        ("3. Investing", fetch_from_investing),
    ]
    for name, fn in sources:
        res = fn(fund_id)
        if res.get("ok"):
            print(f"  [SUCCESS] {name} -> {res}")
            return
        print(f"  [FAILED]  {name} -> {res.get('error')}")
    print(f"  [!] כל המקורות נכשלו עבור {fund_id}")


if __name__ == "__main__":
    for fid in TEST_FUNDS:
        test_fallback_chain(fid)
