import os
import math
import time
import random
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import pandas_ta as ta
import requests
import yfinance as yf
from supabase import create_client, Client

# === [SEC-01: IMPORTS, ENV & SUPABASE CLIENT] ===
SUPABASE_URL = os.environ["SUPABASE_URL"].strip()
SUPABASE_KEY = os.environ["SUPABASE_KEY"].strip()

raw_limit = os.environ.get("EOD_LIMIT") or os.environ.get("LIMIT") or "0"
EOD_LIMIT = int(raw_limit.strip() or "0")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
BATCH_SIZE = 6
BASE_PAUSE_SEC = 10.0
MAX_HARD_SECONDS = 18600  # 5h 10m hard ceiling (below GitHub 6h limit)


def compute_deadline_monotonic() -> float:
    """Caps nightly run at 07:45 Israel Time (or MAX_HARD_SECONDS, whichever comes first)."""
    start_mono = time.monotonic()
    now_il = datetime.now(ISRAEL_TZ)
    target_il = now_il.replace(hour=7, minute=45, second=0, microsecond=0)
    if now_il >= target_il:
        return start_mono + MAX_HARD_SECONDS
    secs_left = max(300.0, (target_il - now_il).total_seconds())
    return start_mono + min(MAX_HARD_SECONDS, secs_left)


# === [SEC-02: NUMERIC SANITIZATION & WATCHLIST LOADER] ===
def clean_num(val, decimals: int = 4) -> float | None:
    """Converts numpy/pandas scalars to JSON-safe Python floats, turning NaN/Inf into None."""
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, decimals)
    except (TypeError, ValueError):
        return None


def fetch_active_watchlist(limit: int = 0) -> list[str]:
    """Loads active ticker symbols from Supabase watchlist."""
    resp = (
        supabase.table("watchlist")
        .select("symbol")
        .eq("is_active", True)
        .order("symbol")
        .execute()
    )
    symbols = [r["symbol"].strip().upper() for r in (resp.data or []) if r.get("symbol")]
    if limit > 0:
        symbols = symbols[:limit]
    print(f"Loaded {len(symbols)} active symbols from watchlist.")
    return symbols


# === [SEC-03: TRADINGVIEW SCREENER BATCH FETCH] ===
def fetch_tradingview_data(
    symbols: list[str], batch_size: int = 150, pause_sec: float = 2.5
) -> dict[str, dict]:
    """Fetches EOD snapshot metrics from TradingView Screener API in throttled batches."""
    url = "https://scanner.tradingview.com/america/scan"
    tv_columns = [
        "name",
        "close",
        "change",
        "volume",
        "Perf.W",
        "Perf.1M",
        "Perf.3M",
        "Perf.6M",
        "Perf.YTD",
        "Perf.Y",
        "SMA20",
        "SMA50",
        "SMA200",
        "RSI",
        "ATR",
    ]
    clean_to_orig: dict[str, list[str]] = {}
    for sym in symbols:
        base = sym.split(":")[-1].strip().upper()
        clean_to_orig.setdefault(base, []).append(sym)

    clean_names = list(clean_to_orig.keys())
    results: dict[str, dict] = {}
    total_batches = math.ceil(len(clean_names) / batch_size)

    for idx, i in enumerate(range(0, len(clean_names), batch_size), start=1):
        batch = clean_names[i : i + batch_size]
        payload = {
            "filter": [{"left": "name", "operation": "in_range", "right": batch}],
            "options": {"lang": "en"},
            "symbols": {"query": {"types": []}, "tickers": []},
            "columns": tv_columns,
            "range": [0, len(batch) + 50],
        }
        try:
            resp = requests.post(url, json=payload, timeout=25)
            resp.raise_for_status()
            for item in resp.json().get("data", []):
                d = item.get("d", [])
                if not d or len(d) < len(tv_columns):
                    continue
                row_dict = dict(zip(tv_columns, d))
                name = str(row_dict.get("name", "")).strip().upper()
                if name in clean_to_orig and name not in results:
                    for orig_sym in clean_to_orig[name]:
                        results[orig_sym] = row_dict
        except Exception as e:
            print(f"[WARN] TradingView batch {idx}/{total_batches} issue: {e}")

        if idx < total_batches:
            time.sleep(pause_sec)

    print(f"TradingView returned data for {len(results)}/{len(symbols)} symbols.")
    return results


# === [SEC-04: THROTTLED HISTORICAL OHLCV DOWNLOADER WITH BACKOFF] ===
def extract_ticker_df(raw_df: pd.DataFrame, yf_sym: str) -> pd.DataFrame:
    """Safely extracts single-ticker OHLCV DataFrame from yf.download output."""
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()

    if isinstance(raw_df.columns, pd.MultiIndex):
        if yf_sym not in raw_df.columns.get_level_values(0):
            return pd.DataFrame()
        df = raw_df[yf_sym].copy()
    else:
        df = raw_df.copy()

    required = ["Open", "High", "Low", "Close", "Volume"]
    if not all(col in df.columns for col in required):
        return pd.DataFrame()

    df = df[required].dropna(subset=["Close"])
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df.sort_index()


def download_yf_batch_with_backoff(
    yf_tickers: list[str], deadline_mono: float
) -> dict[str, pd.DataFrame]:
    """Downloads 3y daily OHLCV bars for a small batch with exponential backoff + single fallback."""
    hist_map: dict[str, pd.DataFrame] = {}
    if not yf_tickers:
        return hist_map

    backoff_waits = [45.0, 120.0, 240.0]
    remaining = list(yf_tickers)

    for attempt in range(len(backoff_waits) + 1):
        if not remaining or time.monotonic() >= deadline_mono:
            break
        try:
            raw_df = yf.download(
                tickers=remaining,
                period="3y",
                interval="1d",
                auto_adjust=False,
                group_by="ticker",
                progress=False,
                threads=False,
            )
            for yf_sym in remaining:
                df = extract_ticker_df(raw_df, yf_sym)
                if not df.empty:
                    hist_map[yf_sym] = df
        except Exception as e:
            print(f"[WARN] Yahoo batch attempt {attempt + 1} issue on {remaining}: {e}")

        remaining = [s for s in remaining if s not in hist_map]
        if not remaining:
            break

        if attempt < len(backoff_waits):
            wait_s = backoff_waits[attempt] + random.uniform(2.0, 7.0)
            if time.monotonic() + wait_s >= deadline_mono:
                print("[Cutoff] Approaching 07:45 IL deadline, skipping further retries.")
                break
            print(f"[BACKOFF] Missing {remaining} — cooling down {wait_s:.1f}s before retry {attempt + 2}...")
            time.sleep(wait_s)

    # Single-ticker fallback for any stubborn symbol in the batch
    if remaining and time.monotonic() + 15.0 < deadline_mono:
        for yf_sym in list(remaining):
            if time.monotonic() + 10.0 >= deadline_mono:
                break
            try:
                time.sleep(5.0 + random.uniform(0.5, 2.0))
                t_df = yf.Ticker(yf_sym).history(period="3y", interval="1d", auto_adjust=False)
                df = extract_ticker_df(t_df, yf_sym)
                if not df.empty:
                    hist_map[yf_sym] = df
            except Exception as e:
                print(f"[WARN] Single-ticker fallback failed for {yf_sym}: {e}")

    return hist_map


# === [SEC-05: TECHNICAL INDICATORS (PANDAS-TA) & SWING S/R LEVELS (NUMPY)] ===
def compute_ta_indicators(df: pd.DataFrame) -> dict:
    """Computes CCI(20), MACD(12,26,9), RSI(14), ATR(14) series & SMA150 using pandas-ta."""
    out = {
        "cci_value": None,
        "cci_status": "נייטרלי (ללא איתות קיצון)",
        "macd_line": None,
        "macd_signal": None,
        "macd_hist": None,
        "macd_status": "נייטרלי",
        "rsi_ta": None,
        "atr_series": pd.Series(dtype=float),
        "sma_150": None,
    }
    if df is None or len(df) < 25:
        return out

    closes = df["Close"].astype(float)
    highs = df["High"].astype(float)
    lows = df["Low"].astype(float)

    # 1. CCI (20) via pandas-ta
    try:
        cci_s = ta.cci(high=highs, low=lows, close=closes, length=20)
        if cci_s is not None and len(cci_s.dropna()) >= 2:
            c_now = float(cci_s.iloc[-1])
            c_prev = float(cci_s.iloc[-2])
            out["cci_value"] = clean_num(c_now, 2)
            if c_prev < -100.0 <= c_now:
                out["cci_status"] = "יציאה ממכירת יתר (חצה 100- מעלה)"
            elif c_prev <= 0.0 < c_now:
                out["cci_status"] = "מומנטום חיובי (חצה 0 מעלה)"
            elif c_now >= 100.0:
                out["cci_status"] = "מומנטום חזק / קניית יתר (מעל 100+)"
            elif c_now <= -100.0:
                out["cci_status"] = "מכירת יתר (מתחת ל-100-)"
            elif c_now > 0:
                out["cci_status"] = "חיובי מתון (בין 0 ל-100)"
            else:
                out["cci_status"] = "שלילי מתון (בין 0 ל-100-)"
    except Exception:
        pass

    # 2. MACD (12, 26, 9) via pandas-ta
    try:
        macd_df = ta.macd(close=closes, fast=12, slow=26, signal=9)
        if macd_df is not None and len(macd_df.dropna()) >= 2:
            m_col = [c for c in macd_df.columns if c.startswith("MACD_")][0]
            h_col = [c for c in macd_df.columns if c.startswith("MACDh_")][0]
            s_col = [c for c in macd_df.columns if c.startswith("MACDs_")][0]

            m_now = float(macd_df[m_col].iloc[-1])
            s_now = float(macd_df[s_col].iloc[-1])
            h_now = float(macd_df[h_col].iloc[-1])
            h_prev = float(macd_df[h_col].iloc[-2])

            out["macd_line"] = clean_num(m_now, 4)
            out["macd_signal"] = clean_num(s_now, 4)
            out["macd_hist"] = clean_num(h_now, 4)

            if h_prev <= 0.0 < h_now:
                out["macd_status"] = "חצייה שורית חדשה (Bullish Cross)"
            elif h_prev >= 0.0 > h_now:
                out["macd_status"] = "חצייה דובית חדשה (Bearish Cross)"
            elif m_now > s_now and h_now >= h_prev:
                out["macd_status"] = "שורי מתחזק (מעל Signal)"
            elif m_now > s_now:
                out["macd_status"] = "שורי נחלש (מעל Signal)"
            elif m_now < s_now and h_now <= h_prev:
                out["macd_status"] = "דובי מתחזק (מתחת ל-Signal)"
            else:
                out["macd_status"] = "דובי מתמתן (מתחת ל-Signal)"
    except Exception:
        pass

    # 3. Wilder RSI (14) via pandas-ta
    try:
        rsi_s = ta.rsi(close=closes, length=14)
        if rsi_s is not None and pd.notna(rsi_s.iloc[-1]):
            out["rsi_ta"] = clean_num(rsi_s.iloc[-1], 2)
    except Exception:
        pass

    # 4. ATR (14) series via pandas-ta
    try:
        atr_s = ta.atr(high=highs, low=lows, close=closes, length=14)
        if atr_s is not None:
            out["atr_series"] = atr_s.dropna()
    except Exception:
        pass

    # 5. SMA 150 via pandas-ta
    try:
        if len(closes) >= 150:
            sma150_s = ta.sma(close=closes, length=150)
            if sma150_s is not None and pd.notna(sma150_s.iloc[-1]):
                out["sma_150"] = clean_num(sma150_s.iloc[-1], 2)
    except Exception:
        pass

    return out


def cluster_levels(levels: list[float], tolerance_pct: float = 0.004) -> list[float]:
    """Merges swing levels within 0.4% of each other to avoid stacked duplicate lines."""
    if not levels:
        return []
    sorted_lvls = sorted(levels)
    clustered = [sorted_lvls[0]]
    for lvl in sorted_lvls[1:]:
        if abs(lvl - clustered[-1]) / clustered[-1] <= tolerance_pct:
            clustered[-1] = (clustered[-1] + lvl) / 2.0
        else:
            clustered.append(lvl)
    return clustered


def extract_swing_sr(
    df: pd.DataFrame, current_price: float, left: int, right: int
) -> tuple[list[float | None], list[float | None]]:
    """Finds 5 closest supports below price and 5 closest resistances above price using NumPy."""
    if df is None or len(df) < (left + right + 1) or current_price <= 0:
        return [None] * 5, [None] * 5

    highs = df["High"].to_numpy(dtype=float)
    lows = df["Low"].to_numpy(dtype=float)
    n = len(df)

    raw_pivots: list[float] = []
    for idx in range(left, n - right):
        win_high = highs[idx - left : idx + right + 1]
        if highs[idx] == np.max(win_high):
            raw_pivots.append(float(highs[idx]))

        win_low = lows[idx - left : idx + right + 1]
        if lows[idx] == np.min(win_low):
            raw_pivots.append(float(lows[idx]))

    unique_pivots = cluster_levels(raw_pivots, tolerance_pct=0.004)

    supports = sorted([p for p in unique_pivots if p < current_price * 0.999], reverse=True)[:5]
    resistances = sorted([p for p in unique_pivots if p > current_price * 1.001])[:5]

    s_out = [clean_num(supports[i], 2) if i < len(supports) else None for i in range(5)]
    r_out = [clean_num(resistances[i], 2) if i < len(resistances) else None for i in range(5)]
    return s_out, r_out


def pct_return_bars(closes: pd.Series, lookback: int) -> float | None:
    if len(closes) <= lookback:
        return None
    base = float(closes.iloc[-(lookback + 1)])
    curr = float(closes.iloc[-1])
    if base == 0:
        return None
    return clean_num(((curr - base) / base) * 100.0, 2)


def daily_step_return(closes: pd.Series, days_ago: int) -> float | None:
    """Returns single-day % change `days_ago` sessions back (1 = yesterday's session)."""
    idx_curr = -(days_ago + 1)
    idx_prev = -(days_ago + 2)
    if len(closes) < abs(idx_prev):
        return None
    prev_val = float(closes.iloc[idx_prev])
    curr_val = float(closes.iloc[idx_curr])
    if prev_val == 0:
        return None
    return clean_num(((curr_val - prev_val) / prev_val) * 100.0, 2)


# === [SEC-06: SNAPSHOT BUILDER FOR SINGLE SYMBOL] ===
def build_snapshot_row(
    symbol: str,
    tv: dict,
    df: pd.DataFrame,
    now_iso: str,
) -> dict | None:
    has_df = df is not None and not df.empty
    closes = df["Close"] if has_df else pd.Series(dtype=float)
    vols = df["Volume"] if has_df else pd.Series(dtype=float)

    price = clean_num(tv.get("close"), 2)
    if price is None and has_df:
        price = clean_num(closes.iloc[-1], 2)
    if price is None or price <= 0:
        return None

    change_today = clean_num(tv.get("change"), 2)
    if change_today is None and len(closes) >= 2:
        change_today = pct_return_bars(closes, 1)

    c_1d = daily_step_return(closes, 1) if has_df else None
    c_2d = daily_step_return(closes, 2) if has_df else None
    c_3d = daily_step_return(closes, 3) if has_df else None
    c_4d = daily_step_return(closes, 4) if has_df else None

    wtd = None
    if has_df and len(df) >= 2:
        last_dt = df.index[-1]
        last_iso = last_dt.isocalendar()
        prior_weeks = df[
            [
                (d.isocalendar().year, d.isocalendar().week)
                < (last_iso.year, last_iso.week)
                for d in df.index
            ]
        ]
        if not prior_weeks.empty:
            prev_wk_close = float(prior_weeks["Close"].iloc[-1])
            if prev_wk_close > 0:
                wtd = clean_num(((price - prev_wk_close) / prev_wk_close) * 100.0, 2)

    weekly = clean_num(tv.get("Perf.W"), 2)
    if weekly is None and has_df:
        weekly = pct_return_bars(closes, 5)

    two_weeks = pct_return_bars(closes, 10) if has_df else None
    three_weeks = pct_return_bars(closes, 15) if has_df else None

    monthly = clean_num(tv.get("Perf.1M"), 2)
    if monthly is None and has_df:
        monthly = pct_return_bars(closes, 21)

    three_months = clean_num(tv.get("Perf.3M"), 2)
    if three_months is None and has_df:
        three_months = pct_return_bars(closes, 63)

    six_months = clean_num(tv.get("Perf.6M"), 2)
    if six_months is None and has_df:
        six_months = pct_return_bars(closes, 126)

    nine_months = pct_return_bars(closes, 189) if has_df else None

    ytd = clean_num(tv.get("Perf.YTD"), 2)
    if ytd is None and has_df:
        curr_year = df.index[-1].year
        prev_year_bars = df[df.index.year < curr_year]
        if not prev_year_bars.empty:
            yr_base = float(prev_year_bars["Close"].iloc[-1])
            if yr_base > 0:
                ytd = clean_num(((price - yr_base) / yr_base) * 100.0, 2)

    one_year = clean_num(tv.get("Perf.Y"), 2)
    if one_year is None and has_df:
        one_year = pct_return_bars(closes, 252)

    daily_vol = int(tv["volume"]) if tv.get("volume") is not None else (
        int(vols.iloc[-1]) if has_df else None
    )
    vol_1d = int(vols.iloc[-2]) if has_df and len(vols) >= 2 else None
    vol_2d = int(vols.iloc[-3]) if has_df and len(vols) >= 3 else None
    vol_3d = int(vols.iloc[-4]) if has_df and len(vols) >= 4 else None
    vol_4d = int(vols.iloc[-5]) if has_df and len(vols) >= 5 else None

    def calc_rel_vol(window: int) -> float | None:
        if not has_df or daily_vol is None or len(vols) < window + 1:
            return None
        avg_v = float(vols.iloc[-(window + 1) : -1].mean())
        if avg_v <= 0:
            return None
        return clean_num(daily_vol / avg_v, 2)

    rvol5 = calc_rel_vol(5)

    # Volume Trend classification
    volume_trend = "נפח שקט (נייטרלי)"
    if has_df and len(df) >= 2:
        hi_last = float(df["High"].iloc[-1])
        lo_last = float(df["Low"].iloc[-1])
        cl_last = float(closes.iloc[-1])
        prev_cl = float(closes.iloc[-2])
        close_pos = ((cl_last - lo_last) / (hi_last - lo_last)) if hi_last > lo_last else 0.5
        rv5_v = rvol5 or 1.0
        if rv5_v >= 1.15 and cl_last >= prev_cl and close_pos >= 0.55:
            volume_trend = "לחץ קונים (איסוף)"
        elif rv5_v >= 1.15 and cl_last < prev_cl and close_pos <= 0.45:
            volume_trend = "לחץ מוכרים (פיזור)"
        elif rv5_v >= 1.25:
            volume_trend = "נפח חריג (מאבק כוחות)"

    ta_pack = compute_ta_indicators(df) if has_df else {}

    def calc_ma_block(period: int, tv_key: str | None, precomputed: float | None = None) -> tuple[str | None, float | None, float | None]:
        ma_val = clean_num(tv.get(tv_key), 2) if tv_key else precomputed
        if ma_val is None and has_df and len(closes) >= period:
            s_ma = ta.sma(close=closes.astype(float), length=period)
            if s_ma is not None and pd.notna(s_ma.iloc[-1]):
                ma_val = clean_num(s_ma.iloc[-1], 2)
        if ma_val is None or ma_val <= 0:
            return None, None, None
        status = "Above" if price >= ma_val else "Below"
        dist_pct = clean_num(((price - ma_val) / ma_val) * 100.0, 2)
        return status, ma_val, dist_pct

    ma20_st, ma20_v, ma20_d = calc_ma_block(20, "SMA20")
    ma50_st, ma50_v, ma50_d = calc_ma_block(50, "SMA50")
    ma150_st, ma150_v, ma150_d = calc_ma_block(150, None, ta_pack.get("sma_150"))
    ma200_st, ma200_v, ma200_d = calc_ma_block(200, "SMA200")

    rsi = clean_num(tv.get("RSI"), 2) or ta_pack.get("rsi_ta")

    atr_series = ta_pack.get("atr_series", pd.Series(dtype=float))
    atr_14 = clean_num(tv.get("ATR"), 2)
    if atr_14 is None and not atr_series.empty:
        atr_14 = clean_num(atr_series.iloc[-1], 2)
    atr_pct = clean_num((atr_14 / price) * 100.0, 2) if (atr_14 is not None and price > 0) else None

    atr_squeeze_pct = None
    if not atr_series.empty and len(atr_series) >= 20:
        recent_atr = atr_series.iloc[-50:]
        peak_atr = float(recent_atr.max())
        curr_atr_val = float(atr_series.iloc[-1])
        if peak_atr > 0:
            raw_sq = max(0.0, min(100.0, (1.0 - (curr_atr_val / peak_atr)) * 100.0))
            atr_squeeze_pct = clean_num(raw_sq, 1)

    d_sup, d_res = extract_swing_sr(df, price, left=5, right=5) if has_df else ([None] * 5, [None] * 5)
    if has_df and len(df) >= 35:
        weekly_df = (
            df.resample("W-FRI")
            .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
            .dropna(subset=["Close"])
        )
        w_sup, w_res = extract_swing_sr(weekly_df, price, left=3, right=3)
    else:
        w_sup, w_res = [None] * 5, [None] * 5

    # Note: next_earnings_date is intentionally omitted so Deep Dive BackOffice's value is preserved
    return {
        "symbol": symbol,
        "price": price,
        "change_today_pct": change_today,
        "live_price": None,
        "live_updated_at": None,
        "change_1d": c_1d,
        "change_2d": c_2d,
        "change_3d": c_3d,
        "change_4d": c_4d,
        "start_of_the_week": wtd,
        "weekly": weekly,
        "two_weeks": two_weeks,
        "three_weeks": three_weeks,
        "monthly": monthly,
        "three_months": three_months,
        "six_months": six_months,
        "nine_months": nine_months,
        "ytd": ytd,
        "one_year": one_year,
        "daily_vol": daily_vol,
        "vol_1d": vol_1d,
        "vol_2d": vol_2d,
        "vol_3d": vol_3d,
        "vol_4d": vol_4d,
        "rel_vol_5d": rvol5,
        "rel_vol_10d": calc_rel_vol(10),
        "rel_vol_15d": calc_rel_vol(15),
        "rel_vol_20d": calc_rel_vol(20),
        "rel_vol_30d": calc_rel_vol(30),
        "ma_20_status": ma20_st,
        "ma_20_value": ma20_v,
        "ma_20_dist_pct": ma20_d,
        "ma_50_status": ma50_st,
        "ma_50_value": ma50_v,
        "ma_50_dist_pct": ma50_d,
        "ma_150_status": ma150_st,
        "ma_150_value": ma150_v,
        "ma_150_dist_pct": ma150_d,
        "ma_200_status": ma200_st,
        "ma_200_value": ma200_v,
        "ma_200_dist_pct": ma200_d,
        "rsi": rsi,
        "cci_value": ta_pack.get("cci_value"),
        "cci_status": ta_pack.get("cci_status"),
        "macd_line": ta_pack.get("macd_line"),
        "macd_signal": ta_pack.get("macd_signal"),
        "macd_hist": ta_pack.get("macd_hist"),
        "macd_status": ta_pack.get("macd_status"),
        "volume_trend": volume_trend,
        "atr_14": atr_14,
        "atr_pct": atr_pct,
        "atr_squeeze_pct": atr_squeeze_pct,
        "d_s_1": d_sup[0],
        "d_s_2": d_sup[1],
        "d_s_3": d_sup[2],
        "d_s_4": d_sup[3],
        "d_s_5": d_sup[4],
        "d_r_1": d_res[0],
        "d_r_2": d_res[1],
        "d_r_3": d_res[2],
        "d_r_4": d_res[3],
        "d_r_5": d_res[4],
        "w_s_1": w_sup[0],
        "w_s_2": w_sup[1],
        "w_s_3": w_sup[2],
        "w_s_4": w_sup[3],
        "w_s_5": w_sup[4],
        "w_r_1": w_res[0],
        "w_r_2": w_res[1],
        "w_r_3": w_res[2],
        "w_r_4": w_res[3],
        "w_r_5": w_res[4],
        "updated_at": now_iso,
    }


# === [SEC-07: MAIN PIPELINE EXECUTION & INCREMENTAL CHECKPOINTING] ===
def main():
    deadline_mono = compute_deadline_monotonic()
    now_il = datetime.now(ISRAEL_TZ)
    print(f"=== Starting Deep Dive Technicals at {now_il.strftime('%Y-%m-%d %H:%M:%S %Z')} ===")

    symbols = fetch_active_watchlist(limit=EOD_LIMIT)
    if not symbols:
        print("No active symbols found in watchlist.")
        return

    tv_data = fetch_tradingview_data(symbols, batch_size=150, pause_sec=2.5)

    yf_map = {
        sym: sym.split(":")[-1].strip().upper().replace(".", "-")
        for sym in symbols
    }
    clean_to_orig_syms: dict[str, list[str]] = {}
    for sym, yf_sym in yf_map.items():
        clean_to_orig_syms.setdefault(yf_sym, []).append(sym)

    unique_yf_tickers = sorted(clean_to_orig_syms.keys())
    batches = [unique_yf_tickers[i : i + BATCH_SIZE] for i in range(0, len(unique_yf_tickers), BATCH_SIZE)]

    now_iso = datetime.now(timezone.utc).isoformat()
    total_saved = 0
    skipped_syms: list[str] = []

    for b_idx, batch in enumerate(batches, start=1):
        if time.monotonic() >= deadline_mono:
            print(f"[Cutoff] Reached 07:45 IL safety deadline at batch {b_idx}/{len(batches)}.")
            break

        print(f"[Batch {b_idx}/{len(batches)}] Fetching {batch}...")
        hist_map = download_yf_batch_with_backoff(batch, deadline_mono)

        batch_rows: list[dict] = []
        for yf_sym in batch:
            df_bars = hist_map.get(yf_sym, pd.DataFrame())
            for orig_sym in clean_to_orig_syms.get(yf_sym, []):
                row = build_snapshot_row(
                    symbol=orig_sym,
                    tv=tv_data.get(orig_sym, {}),
                    df=df_bars,
                    now_iso=now_iso,
                )
                if row:
                    batch_rows.append(row)
                else:
                    skipped_syms.append(orig_sym)

        if batch_rows:
            supabase.table("stocks_snapshot").upsert(batch_rows, on_conflict="symbol").execute()
            total_saved += len(batch_rows)
            print(f"[Batch {b_idx}/{len(batches)}] Saved {len(batch_rows)} rows (Total: {total_saved}/{len(symbols)}).")

        if b_idx < len(batches) and time.monotonic() < deadline_mono:
            time.sleep(BASE_PAUSE_SEC + random.uniform(1.0, 3.5))

    print(f"=== Deep Dive Technicals Completed | Saved: {total_saved}/{len(symbols)} ===")
    if skipped_syms:
        print(f"Skipped / incomplete tickers ({len(skipped_syms)}): {skipped_syms}")


if __name__ == "__main__":
    main()
