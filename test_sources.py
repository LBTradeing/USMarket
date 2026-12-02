import re
from urllib.parse import urljoin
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


def get_soup(session: requests.Session, url: str) -> tuple[BeautifulSoup, str]:
    resp = session.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
    resp.raise_for_status()
    if resp.apparent_encoding and resp.apparent_encoding.lower() in ("windows-1255", "iso-8859-8"):
        resp.encoding = resp.apparent_encoding
    return BeautifulSoup(resp.text, "html.parser"), resp.url


def inspect_globes_fund(fund_id: str):
    session = requests.Session()
    search_url = f"https://www.globes.co.il/portal/search.aspx?search={fund_id}"
    print(f"\n=== גלובס: קרן {fund_id} ===")

    try:
        soup, final_url = get_soup(session, search_url)
    except Exception as e:
        print(f"  [FAILED] Search request error: {e}")
        return

    # 1. איתור קישורים רלוונטיים בדף החיפוש
    candidate_links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(" ", strip=True)
        if "instrument" in href.lower() or "feeder" in href.lower() or fund_id in text or fund_id in href:
            full_url = urljoin(final_url, href)
            if full_url not in [c[0] for c in candidate_links]:
                candidate_links.append((full_url, text))

    print(f"  קישורים שנמצאו בדף החיפוש ({len(candidate_links)}):")
    for link_url, link_text in candidate_links[:8]:
        print(f"    -> [{link_text}] {link_url}")

    # 2. הצגת ההקשר סביב מספר הקרן בדף החיפוש
    matches = soup.find_all(string=re.compile(re.escape(fund_id)))
    print(f"  מופעים של {fund_id} בדף החיפוש: {len(matches)}")
    for m in matches[:4]:
        parent = m.parent
        row_or_box = parent.find_parent(["tr", "div", "li", "script"]) or parent
        snippet = " ".join(row_or_box.get_text(" ", strip=True).split())[:220]
        print(f"    * <{row_or_box.name}>: {snippet}")

    # 3. כניסה אוטומטית לדף הקרן הפנימי אם נמצא קישור instrument
    instrument_urls = [u for u, _ in candidate_links if "instrument" in u.lower()]
    if not instrument_urls:
        print("  [!] לא נמצא קישור instrument ישיר בדף החיפוש.")
        return

    inst_url = instrument_urls[0]
    print(f"\n  נכנס לדף הקרן: {inst_url}")
    try:
        inst_soup, inst_final = get_soup(session, inst_url)
    except Exception as e:
        print(f"  [FAILED] Instrument page error: {e}")
        return

    title = inst_soup.title.get_text(strip=True) if inst_soup.title else "No title"
    text = inst_soup.get_text("\n", strip=True)
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    dates = []
    for line in lines:
        for dm in re.findall(r"\b\d{2}[./]\d{2}[./]\d{2,4}\b", line):
            if dm not in dates:
                dates.append(dm)

    print(f"  Title: {title}")
    print(f"  Final URL: {inst_final}")
    print(f"  Dates found: {dates[:8]}")
    print("  שורות רלוונטיות מדף הקרן:")
    for i, line in enumerate(lines):
        if any(k in line for k in ["קנייה", "פדיון", "שער", "עדכון", "תאריך", "שינוי", fund_id]):
            ctx = " | ".join(lines[max(0, i - 1): min(len(lines), i + 3)])
            print(f"    -> {ctx}")


if __name__ == "__main__":
    for fid in TEST_FUNDS:
        inspect_globes_fund(fid)
