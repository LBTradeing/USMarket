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
}


def inspect_page(url: str, fund_id: str) -> dict:
    """מושך דף HTML ומחפש חסימות, תאריכים ושערי קרן."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
        if resp.status_code != 200:
            return {
                "ok": False,
                "error": f"HTTP {resp.status_code}",
                "final_url": resp.url,
            }

        # טיפול בקידוד עברי ישן אם קיים
        if resp.apparent_encoding and resp.apparent_encoding.lower() in ("windows-1255", "iso-8859-8"):
            resp.encoding = resp.apparent_encoding

        html = resp.text
        if "Just a moment..." in html or "cf-browser-verification" in html:
            return {
                "ok": False,
                "error": "Blocked by Cloudflare challenge",
                "final_url": resp.url,
            }

        soup = BeautifulSoup(html, "html.parser")
        title = soup.title.get_text(strip=True) if soup.title else "No title"
        text = soup.get_text("\n", strip=True)
        lines = [line.strip() for line in text.splitlines() if line.strip()]

        has_fund_id = fund_id in html
        price_snippets = []
        dates_found = []

        keywords = ["שער קנייה", "שער פדיון", "מחיר קנייה", "מחיר פדיון", "שער", "נכון ל", "עדכון", "אגורות"]
        for i, line in enumerate(lines):
            if any(k in line for k in keywords):
                context = " | ".join(lines[max(0, i - 1): min(len(lines), i + 3)])
                if context not in price_snippets:
                    price_snippets.append(context)
            for dm in re.findall(r"\b\d{2}[./]\d{2}[./]\d{2,4}\b", line):
                if dm not in dates_found:
                    dates_found.append(dm)

        return {
            "ok": True,
            "final_url": resp.url,
            "title": title,
            "fund_id_in_page": has_fund_id,
            "dates": dates_found[:6],
            "snippets": price_snippets[:6],
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def test_globes(fund_id: str):
    print(f"  [Globes] בודק קרן {fund_id}...")
    candidate_urls = [
        f"https://www.globes.co.il/portal/instrument.aspx?instrumentid={fund_id}",
        f"https://www.globes.co.il/portal/search.aspx?search={fund_id}",
    ]
    for url in candidate_urls:
        res = inspect_page(url, fund_id)
        if res.get("ok"):
            print(f"    -> HTTP 200 | URL: {res['final_url']}")
            print(f"       Title: {res['title']} | Fund ID found: {res['fund_id_in_page']}")
            print(f"       Dates: {res['dates']}")
            for s in res["snippets"]:
                print(f"       * {s}")
        else:
            print(f"    -> FAILED ({url}): {res.get('error')}")


def test_calcalist(fund_id: str):
    print(f"  [Calcalist] בודק קרן {fund_id}...")
    candidate_urls = [
        f"https://www.calcalist.co.il/stocks/home/0,7340,L-4061-{fund_id},00.html",
        f"https://www.calcalist.co.il/stocks/home/0,7340,L-3959-{fund_id},00.html",
        f"https://www.calcalist.co.il/stocks/home/0,7340,L-3965-{fund_id},00.html",
    ]
    for url in candidate_urls:
        res = inspect_page(url, fund_id)
        if res.get("ok"):
            print(f"    -> HTTP 200 | URL: {res['final_url']}")
            print(f"       Title: {res['title']} | Fund ID found: {res['fund_id_in_page']}")
            print(f"       Dates: {res['dates']}")
            for s in res["snippets"]:
                print(f"       * {s}")
        else:
            print(f"    -> FAILED ({url}): {res.get('error')}")


if __name__ == "__main__":
    for fid in TEST_FUNDS:
        print(f"\n==================== קרן {fid} ====================")
        test_globes(fid)
        test_calcalist(fid)
