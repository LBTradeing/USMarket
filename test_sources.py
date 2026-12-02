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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8",
    "Accept-Language": "he-IL,he;q=0.9,en-US;q=0.8,en;q=0.7",
}


def test_themarker(fund_id: str):
    print(f"\n=== TheMarker: קרן {fund_id} ===")
    urls = [
        f"https://finance.themarker.com/etf/{fund_id}",
        f"https://finance.themarker.com/fund/{fund_id}",
        f"https://finance.themarker.com/api/search?q={fund_id}",
    ]
    for url in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
            ct = resp.headers.get("Content-Type", "")
            print(f"  URL: {url} -> HTTP {resp.status_code} ({ct.split(';')[0]})")
            if resp.status_code != 200:
                continue

            if "json" in ct.lower():
                print(f"    JSON snippet: {resp.text[:300]}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            title = soup.title.get_text(strip=True) if soup.title else "No title"
            text = soup.get_text("\n", strip=True)
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            dates = list(dict.fromkeys(re.findall(r"\b\d{2}[./]\d{2}[./]\d{2,4}\b", text)))

            print(f"    Title: {title} | Final URL: {resp.url}")
            print(f"    Dates: {dates[:6]}")
            for i, line in enumerate(lines):
                if any(k in line for k in ["שער", "קנייה", "פדיון", "עדכון", "שינוי", fund_id]):
                    ctx = " | ".join(lines[max(0, i - 1): min(len(lines), i + 3)])
                    print(f"    -> {ctx[:180]}")
        except Exception as e:
            print(f"    ERROR: {e}")


if __name__ == "__main__":
    for fid in TEST_FUNDS:
        test_themarker(fid)
