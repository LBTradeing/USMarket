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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "he-IL,he;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.funder.co.il/",
}


def fetch_from_funder(fund_id: str) -> dict:
    url = f"https://www.funder.co.il/fund/{fund_id}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            return {"ok": False, "error": f"HTTP {resp.status_code}"}

        html = resp.text
        if "Just a moment..." in html or "cf-browser-verification" in html:
            return {"ok": False, "error": "Blocked by Cloudflare challenge"}

        soup = BeautifulSoup(html, "html.parser")
        title = soup.title.get_text(strip=True) if soup.title else "No title"

        # 1. חיפוש שדות בתוך JSON מוטמע בקוד הדף
        json_matches = {}
        for key in ["purchasePrice", "redemptionPrice", "unitPrice", "lastPrice", "price", "rateDate", "lastUpdate", "date"]:
            m = re.search(rf'"{key}"\s*:\s*"?([^",}}\s]+)"?', html, re.IGNORECASE)
            if m:
                json_matches[key] = m.group(1)

        # 2. חיפוש שורות רלוונטיות בטקסט הדף (מחיר קנייה / פדיון / תאריך)
        text = soup.get_text("\n", strip=True)
        lines = [line.strip() for line in text.splitlines() if line.strip()]

        price_candidates = []
        date_candidates = []

        for i, line in enumerate(lines):
            if any(k in line for k in ["מחיר קנייה", "מחיר פדיון", "שער", "נכון ל", "עדכון"]):
                context = " | ".join(lines[max(0, i - 1): min(len(lines), i + 3)])
                price_candidates.append(context)
            for dm in re.findall(r"\b\d{2}/\d{2}/\d{2,4}\b", line):
                if dm not in date_candidates:
                    date_candidates.append(dm)

        if json_matches or price_candidates:
            return {
                "ok": True,
                "url": url,
                "title": title,
                "json_fields": json_matches,
                "dates_found": date_candidates[:5],
                "price_snippets": price_candidates[:6],
            }

        return {
            "ok": False,
            "error": f"HTTP 200 (len={len(html)}), title='{title}', no price patterns matched",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


if __name__ == "__main__":
    for fid in TEST_FUNDS:
        print(f"\n=== בדיקת קרן {fid} ב-Funder ===")
        res = fetch_from_funder(fid)
        if res.get("ok"):
            print(f"  [SUCCESS] Title: {res['title']}")
            print(f"  JSON fields: {res['json_fields']}")
            print(f"  Dates found: {res['dates_found']}")
            for snip in res["price_snippets"]:
                print(f"    -> {snip}")
        else:
            print(f"  [FAILED] {res.get('error')}")
