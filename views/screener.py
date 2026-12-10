# === [SEC-01: IMPORTS & FILTER RESET CALLBACK] ===
import html
from datetime import datetime, timezone
import pandas as pd
import streamlit as st
from db import (
    load_market_dataframe,
    refresh_live_prices_tv,
    find_pending_new_symbols,
    sync_single_new_stock,
)
from ui_theme import render_logo_html, format_pct_color


def _reset_all_filters() -> None:
    """Resets all screener filter widgets in session_state cleanly."""
    st.session_state["flt_search"] = ""
    st.session_state["flt_exch"] = "הכל"
    st.session_state["flt_sector"] = "הכל"
    st.session_state["flt_ind"] = "הכל"
    st.session_state["flt_sub_ind"] = "הכל"
    st.session_state["flt_dir"] = "הכל"
    st.session_state["flt_earn"] = "הכל"
    st.session_state["flt_sort"] = "סימול (A-Z)"
    st.session_state["flt_rvol"] = 0.0
    st.session_state["flt_squeeze"] = 0.0
    st.session_state["flt_atr_pct"] = 0.0
    st.session_state["flt_rsi"] = (0, 100)
    for p in (20, 50, 150, 200):
        st.session_state[f"flt_use_ma_{p}"] = False
        st.session_state[f"flt_dir_ma_{p}"] = "מעל ▲"


# === [SEC-01B: QUARTER-SHARE (0.25 STEP) TRADE CALCULATOR MODAL] ===
ATR_MULTIPLIERS = [round(1.10 + 0.05 * i, 2) for i in range(10)]  # 1.10 -> 1.55


def _calc_quarter_share_plan(
    risk_budget: float,
    entry_price: float,
    stop_loss: float,
    take_profit: float,
    atr_val: float = 0.0,
) -> dict:
    """Calculates share size rounded strictly to 0.25 increments plus ATR multiples."""
    risk_per_share = entry_price - stop_loss
    reward_per_share = take_profit - entry_price
    if risk_budget <= 0 or entry_price <= 0 or stop_loss <= 0 or risk_per_share <= 0:
        return {"valid": False}

    raw_shares = risk_budget / risk_per_share
    shares_025 = max(0.25, round(raw_shares * 4.0) / 4.0)
    actual_risk_usd = shares_025 * risk_per_share
    pos_usd = shares_025 * entry_price
    sl_pct = ((stop_loss - entry_price) / entry_price) * 100.0

    has_tp = take_profit > entry_price and reward_per_share > 0
    actual_reward_usd = (shares_025 * reward_per_share) if has_tp else None
    rr_ratio = (reward_per_share / risk_per_share) if has_tp else None
    tp_pct = (((take_profit - entry_price) / entry_price) * 100.0) if has_tp else None

    has_atr = atr_val > 0
    sl_atr_mult = (risk_per_share / atr_val) if has_atr else None
    atr_table = (
        [
            {
                "mult": m,
                "atr_usd": round(atr_val * m, 2),
                "sl_price": round(max(0.01, entry_price - (atr_val * m)), 2),
            }
            for m in ATR_MULTIPLIERS
        ]
        if has_atr
        else []
    )

    return {
        "valid": True,
        "shares": shares_025,
        "raw_shares": raw_shares,
        "risk_per_share": risk_per_share,
        "reward_per_share": reward_per_share if has_tp else 0.0,
        "actual_risk_usd": actual_risk_usd,
        "actual_reward_usd": actual_reward_usd,
        "pos_usd": pos_usd,
        "rr_ratio": rr_ratio,
        "sl_pct": sl_pct,
        "tp_pct": tp_pct,
        "has_tp": has_tp,
        "has_atr": has_atr,
        "atr_val": atr_val,
        "sl_atr_mult": sl_atr_mult,
        "atr_table": atr_table,
    }


@st.dialog("חישוב עסקה וניהול סיכונים", width="small")
def _dialog_trade_calculator(df_market: pd.DataFrame) -> None:
    st.markdown(
        """
        <style>
        div[data-testid="stDialog"] div[role="dialog"] {
            background: #0B0F19 !important;
            border: 1px solid #1E293B !important;
            border-radius: 18px !important;
            max-width: 630px !important;
            width: 92vw !important;
            box-shadow: 0 24px 60px rgba(0, 0, 0, 0.78) !important;
        }
        div[data-testid="stDialog"] [data-testid="stVerticalBlock"] {
            gap: 0.45rem !important;
        }
        .tc-hero-card {
            background: linear-gradient(145deg, #101726 0%, #0B101B 100%);
            border: 1px solid #1E293B;
            border-radius: 14px;
            padding: 14px 16px;
            margin-top: 6px;
            direction: rtl;
        }
        .tc-hero-top {
            display: flex;
            justify-content: space-between;
            align-items: stretch;
            gap: 12px;
            padding-bottom: 12px;
            border-bottom: 1px solid #1E2638;
        }
        .tc-shares-box {
            display: flex;
            flex-direction: column;
            justify-content: center;
        }
        .tc-atr-badge-box {
            background: #090D16;
            border: 1px solid #1E293B;
            border-radius: 11px;
            padding: 9px 13px;
            min-width: 175px;
            display: flex;
            flex-direction: column;
            justify-content: center;
            text-align: right;
        }
        .tc-metrics-3 {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 8px;
            margin-top: 11px;
        }
        .tc-m-tile {
            background: #0D121E;
            border: 1px solid #1A2336;
            border-radius: 10px;
            padding: 8px 10px;
            text-align: center;
        }
        .tc-atr-panel {
            background: #0D121E;
            border: 1px solid #1E2638;
            border-radius: 14px;
            padding: 12px 14px;
            margin-top: 8px;
            direction: rtl;
        }
        .tc-atr-hdr {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 9px;
        }
        .tc-atr-grid {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 6px;
            direction: ltr;
        }
        .tc-atr-cell {
            background: #121827;
            border: 1px solid #1E293B;
            border-radius: 9px;
            padding: 7px 5px;
            text-align: center;
            transition: border-color 0.15s ease;
        }
        .tc-atr-cell-active {
            background: rgba(56, 189, 248, 0.12);
            border: 1px solid rgba(56, 189, 248, 0.65);
            box-shadow: 0 0 12px rgba(56, 189, 248, 0.14);
        }
        .tc-atr-mult {
            font-size: 0.73rem;
            font-weight: 800;
            color: #38BDF8;
            letter-spacing: 0.2px;
        }
        .tc-atr-usd {
            font-size: 0.94rem;
            font-weight: 800;
            color: #F8FAFC;
            margin: 2px 0 1px 0;
        }
        .tc-atr-sl {
            font-size: 0.69rem;
            font-weight: 600;
            color: #94A3B8;
        }
        @media (max-width: 600px) {
            .tc-hero-top { flex-direction: column; }
            .tc-metrics-3 { grid-template-columns: 1fr; }
            .tc-atr-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    symbols_list = ["הזנה ידנית"] + (
        sorted(df_market["symbol"].dropna().astype(str).unique().tolist())
        if not df_market.empty and "symbol" in df_market.columns
        else []
    )

    top_c1, top_c2 = st.columns([1.8, 1.0])
    with top_c1:
        sel_sym = st.selectbox(
            "מניה מרשימת המעקב (למילוי מחיר ו-ATR)",
            options=symbols_list,
            index=0,
            key="sc_dlg_calc_sym",
        )

    if sel_sym != "הזנה ידנית" and st.session_state.get("sc_dlg_last_sym") != sel_sym:
        st.session_state["sc_dlg_last_sym"] = sel_sym
        match_rows = df_market[df_market["symbol"] == sel_sym]
        if not match_rows.empty:
            r0 = match_rows.iloc[0]
            p_val = r0.get("display_price")
            atr_raw = r0.get("atr_14")
            atr_exact = round(float(atr_raw), 2) if (pd.notna(atr_raw) and float(atr_raw) > 0) else 0.0
            st.session_state["sc_dlg_atr"] = atr_exact
            if pd.notna(p_val) and float(p_val) > 0:
                ep_def = round(float(p_val), 2)
                base_dist = atr_exact if atr_exact > 0 else round(ep_def * 0.03, 2)
                st.session_state["sc_dlg_ep"] = ep_def
                st.session_state["sc_dlg_sl"] = round(max(0.01, ep_def - (1.25 * base_dist)), 2)
                st.session_state["sc_dlg_tp"] = round(ep_def + (3.5 * base_dist), 2)
    elif sel_sym == "הזנה ידנית" and st.session_state.get("sc_dlg_last_sym") != "הזנה ידנית":
        st.session_state["sc_dlg_last_sym"] = "הזנה ידנית"

    with top_c2:
        atr_in = st.number_input(
            "ATR (14) ($)",
            min_value=0.0,
            value=float(st.session_state.get("sc_dlg_atr", 2.50)),
            step=0.05,
            format="%.2f",
            key="sc_dlg_atr",
        )

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ep_in = st.number_input(
            "שער כניסה ($)",
            min_value=0.01,
            value=float(st.session_state.get("sc_dlg_ep", 100.0)),
            step=0.05,
            format="%.2f",
            key="sc_dlg_ep",
        )
    with c2:
        sl_in = st.number_input(
            "Stop Loss ($)",
            min_value=0.01,
            value=float(st.session_state.get("sc_dlg_sl", 96.85)),
            step=0.05,
            format="%.2f",
            key="sc_dlg_sl",
        )
    with c3:
        tp_in = st.number_input(
            "Take Profit ($)",
            min_value=0.0,
            value=float(st.session_state.get("sc_dlg_tp", 108.75)),
            step=0.05,
            format="%.2f",
            key="sc_dlg_tp",
        )
    with c4:
        risk_in = st.number_input(
            "תקציב סיכון ($)",
            min_value=1.0,
            value=float(st.session_state.get("sc_dlg_risk", 250.0)),
            step=25.0,
            format="%.0f",
            key="sc_dlg_risk",
        )

    res = _calc_quarter_share_plan(risk_in, ep_in, sl_in, tp_in, atr_in)

    if not res["valid"]:
        st.warning("ודא ששער הכניסה גבוה מ-Stop Loss ושהערכים גדולים מ-0.")
        return

    rr_str = f"1 : {res['rr_ratio']:.2f}" if res["has_tp"] else "--"
    rr_color = (
        "#10B981"
        if (res["rr_ratio"] or 0) >= 2.8
        else ("#F59E0B" if (res["rr_ratio"] or 0) >= 2.0 else "#EF4444")
    )
    tp_block = (
        f"+${res['actual_reward_usd']:,.2f} ({res['tp_pct']:+.2f}%)"
        if res["has_tp"]
        else "לא הוגדר TP"
    )

    if res["has_atr"] and res["sl_atr_mult"] is not None:
        m_val = res["sl_atr_mult"]
        if 1.10 <= m_val <= 1.55:
            m_color = "#10B981"
            m_note = "בטווח היעד (1.1x–1.55x)"
        elif m_val < 1.10:
            m_color = "#F59E0B"
            m_note = "סטופ צמוד מתחת ל-1.1x"
        else:
            m_color = "#F87171"
            m_note = "סטופ רחב מעל 1.55x"
        atr_sl_html = (
            f'<div class="tc-atr-badge-box" style="border-color:{m_color}55;">'
            f'<div style="font-size:0.73rem; color:#94A3B8; font-weight:600;">מרחק SL ביחס ל-ATR</div>'
            f'<div style="font-size:1.38rem; font-weight:900; color:{m_color}; line-height:1.15; margin:2px 0; direction:ltr; text-align:right; unicode-bidi:isolate;">'
            f'{m_val:.2f}x <span style="font-size:0.82rem; font-weight:700; color:#CBD5E1;">ATR</span>'
            f'</div>'
            f'<div style="font-size:0.71rem; color:{m_color}; font-weight:600;">{m_note} · <span style="direction:ltr; unicode-bidi:isolate;">${res["risk_per_share"]:.2f}</span>/מניה</div>'
            f'</div>'
        )
    else:
        atr_sl_html = (
            '<div class="tc-atr-badge-box">'
            '<div style="font-size:0.73rem; color:#94A3B8; font-weight:600;">מרחק SL ביחס ל-ATR</div>'
            '<div style="font-size:0.85rem; color:#64748B; margin-top:4px;">הזן ערך ATR למעלה</div>'
            '</div>'
        )

    st.markdown(
        f"""
        <div class="tc-hero-card">
            <div class="tc-hero-top">
                <div class="tc-shares-box">
                    <div style="font-size:0.78rem; color:#94A3B8; font-weight:600;">כמות מניות מומלצת לרכישה (קפיצות 0.25)</div>
                    <div style="font-size:2.1rem; font-weight:900; color:#38BDF8; line-height:1.1; margin:3px 0; direction:ltr; text-align:right; unicode-bidi:isolate;">
                        {res["shares"]:.2f} <span style="font-size:0.95rem; font-weight:700; color:#CBD5E1;">מניות</span>
                    </div>
                    <div style="font-size:0.75rem; color:#94A3B8;">
                        חישוב מדויק: <strong style="color:#CBD5E1; direction:ltr; unicode-bidi:isolate;">{res["raw_shares"]:.2f}</strong>
                        &nbsp;•&nbsp;
                        שווי פוזיציה: <strong style="color:#F8FAFC; direction:ltr; unicode-bidi:isolate;">${res["pos_usd"]:,.2f}</strong>
                    </div>
                </div>
                {atr_sl_html}
            </div>
            <div class="tc-metrics-3">
                <div class="tc-m-tile">
                    <div style="font-size:0.73rem; color:#94A3B8;">סיכון כולל ב-SL</div>
                    <div style="font-size:0.98rem; font-weight:800; color:#F87171; margin-top:2px; direction:ltr; unicode-bidi:isolate;">-${res["actual_risk_usd"]:,.2f} ({res["sl_pct"]:.2f}%)</div>
                </div>
                <div class="tc-m-tile">
                    <div style="font-size:0.73rem; color:#94A3B8;">רווח צפוי ב-TP</div>
                    <div style="font-size:0.98rem; font-weight:800; color:#34D399; margin-top:2px; direction:ltr; unicode-bidi:isolate;">{tp_block}</div>
                </div>
                <div class="tc-m-tile">
                    <div style="font-size:0.73rem; color:#94A3B8;">יחס סיכוי / סיכון (R:R)</div>
                    <div style="font-size:1.02rem; font-weight:800; color:{rr_color}; margin-top:2px; direction:ltr; unicode-bidi:isolate;">{rr_str}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if res["has_atr"]:
        closest_mult = min(
            ATR_MULTIPLIERS,
            key=lambda m: abs(m - (res["sl_atr_mult"] or -999.0)),
        )
        is_close_match = (
            res["sl_atr_mult"] is not None
            and abs(closest_mult - res["sl_atr_mult"]) <= 0.03
        )
        cells_html = []
        for item in res["atr_table"]:
            active_cls = " tc-atr-cell-active" if (is_close_match and item["mult"] == closest_mult) else ""
            cells_html.append(
                f'<div class="tc-atr-cell{active_cls}">'
                f'<div class="tc-atr-mult">{item["mult"]:.2f}x</div>'
                f'<div class="tc-atr-usd">${item["atr_usd"]:,.2f}</div>'
                f'<div class="tc-atr-sl">SL ${item["sl_price"]:,.2f}</div>'
                f'</div>'
            )
        st.markdown(
            f"""
            <div class="tc-atr-panel">
                <div class="tc-atr-hdr">
                    <span style="font-size:0.83rem; font-weight:800; color:#E2E8F0;">מכפילי ATR לחישוב Stop Loss (1.10x – 1.55x)</span>
                    <span style="font-size:0.74rem; color:#38BDF8; background:rgba(56,189,248,0.10); border:1px solid rgba(56,189,248,0.28); padding:2px 9px; border-radius:999px; font-weight:700; direction:ltr; unicode-bidi:isolate;">
                        ATR(14) = ${res["atr_val"]:,.2f}
                    </span>
                </div>
                <div class="tc-atr-grid">
                    {''.join(cells_html)}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


# === [SEC-02: TOP CONTROL BAR (LIVE MODE, TRADE CALC, NEW STOCKS SYNC)] ===
def render_top_controls(all_symbols: list[str], df_market: pd.DataFrame) -> tuple[bool, int]:
    c_live, c_freq, c_btn_now, c_btn_calc, c_new_box = st.columns([1.25, 1.15, 1.15, 1.15, 1.9])

    with c_live:
        live_on = st.toggle("מצב מסחר חי (LIVE)", value=False, key="screener_live_toggle")

    with c_freq:
        freq_map = {
            "רענון כל 30 שניות": 30,
            "רענון כל דקה": 60,
            "רענון כל 3 דקות": 180,
            "רענון כל 5 דקות": 300,
        }
        freq_label = st.selectbox(
            "תדירות רענון",
            options=list(freq_map.keys()),
            index=1,
            disabled=not live_on,
            label_visibility="collapsed",
            key="screener_live_freq",
        )
        run_every_sec = freq_map[freq_label]

    with c_btn_now:
        if st.button("רענון מחירים כעת", use_container_width=True):
            with st.spinner("מושך שערים חיים..."):
                updated = refresh_live_prices_tv(all_symbols)
                st.toast(f"עודכנו שערים חיים עבור {updated} מניות")

    with c_btn_calc:
        if st.button("חישוב עסקה", use_container_width=True):
            _dialog_trade_calculator(df_market)

    with c_new_box:
        with st.popover("הוספה / סנכרון מניות חדשות", use_container_width=True):
            st.markdown("**הוספת טיקר חדש או השלמת מניות שנוספו אחרי 05:00**")
            new_ticker_input = st.text_input(
                "הזן טיקר (לדוגמה: PLTR)",
                placeholder="לדוגמה: PLTR",
                key="new_ticker_field",
            )
            if st.button("הוסף וסנכרן טיקר זה", type="primary", use_container_width=True):
                if new_ticker_input.strip():
                    with st.spinner(f"מבצע סנכרון מלא עבור {new_ticker_input.upper()}..."):
                        ok, _status, msg = sync_single_new_stock(new_ticker_input)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

            st.divider()
            pending_syms = find_pending_new_symbols()
            if pending_syms:
                st.info(f"זוהו {len(pending_syms)} מניות חדשות הממתינות להשלמה: {', '.join(pending_syms[:8])}")
                if st.button("השלם נתונים לכל המניות החדשות", use_container_width=True):
                    prog = st.progress(0)
                    for idx, sym in enumerate(pending_syms, start=1):
                        sync_single_new_stock(sym)
                        prog.progress(idx / len(pending_syms))
                    st.success("כל המניות החדשות הושלמו בהצלחה!")
                    st.rerun()
            else:
                st.caption("כל המניות ברשימת המעקב מסונכרנות ומעודכנות.")

    return live_on, run_every_sec


# === [SEC-03: ADVANCED FILTER & SORT ENGINE (COLLAPSED BY DEFAULT)] ===
def render_filters_and_sort(df: pd.DataFrame) -> pd.DataFrame:
    active_count = 0
    if st.session_state.get("flt_search", "").strip():
        active_count += 1
    for k in ("flt_exch", "flt_sector", "flt_ind", "flt_sub_ind", "flt_dir", "flt_earn"):
        if st.session_state.get(k, "הכל") != "הכל":
            active_count += 1
    if st.session_state.get("flt_rvol", 0.0) > 0:
        active_count += 1
    if st.session_state.get("flt_squeeze", 0.0) > 0:
        active_count += 1
    if st.session_state.get("flt_atr_pct", 0.0) > 0:
        active_count += 1
    if st.session_state.get("flt_rsi", (0, 100)) != (0, 100):
        active_count += 1
    for p in (20, 50, 150, 200):
        if st.session_state.get(f"flt_use_ma_{p}", False):
            active_count += 1

    expander_label = (
        f"סינון ומיון מתקדם (פעילים: {active_count} מסננים)"
        if active_count > 0
        else "סינון ומיון מתקדם"
    )

    with st.expander(expander_label, expanded=False):
        # --- Row 1: Free Search, Exchange, Sector, Industry ---
        r1_c1, r1_c2, r1_c3, r1_c4 = st.columns([1.6, 1.0, 1.2, 1.3])

        with r1_c1:
            search_q = st.text_input(
                "חיפוש חופשי",
                placeholder="טיקר, שם חברה או מילת מפתח בתיאור...",
                key="flt_search",
            ).strip().lower()

        with r1_c2:
            exchanges = (
                ["הכל"] + sorted(df["exchange"].dropna().unique().tolist())
                if "exchange" in df.columns
                else ["הכל"]
            )
            if st.session_state.get("flt_exch") not in exchanges:
                st.session_state["flt_exch"] = "הכל"
            sel_exch = st.selectbox("בורסה", exchanges, key="flt_exch")

        with r1_c3:
            sectors = (
                ["הכל"] + sorted(df["sector"].dropna().unique().tolist())
                if "sector" in df.columns
                else ["הכל"]
            )
            if st.session_state.get("flt_sector") not in sectors:
                st.session_state["flt_sector"] = "הכל"
            sel_sector = st.selectbox("סקטור", sectors, key="flt_sector")

        with r1_c4:
            df_sec = df if sel_sector == "הכל" else df[df["sector"] == sel_sector]
            industries = (
                ["הכל"] + sorted(df_sec["industry"].dropna().unique().tolist())
                if "industry" in df_sec.columns
                else ["הכל"]
            )
            if st.session_state.get("flt_ind") not in industries:
                st.session_state["flt_ind"] = "הכל"
            sel_ind = st.selectbox("תעשייה", industries, key="flt_ind")

        # --- Row 2: Sub-Industry, Daily Direction, Earnings Shield, Sort ---
        r2_c1, r2_c2, r2_c3, r2_c4 = st.columns([1.4, 1.1, 1.3, 1.3])

        with r2_c1:
            df_ind = df_sec if sel_ind == "הכל" else df_sec[df_sec["industry"] == sel_ind]
            sub_inds = (
                ["הכל"] + sorted(df_ind["sub_industry"].dropna().unique().tolist())
                if "sub_industry" in df_ind.columns
                else ["הכל"]
            )
            if st.session_state.get("flt_sub_ind") not in sub_inds:
                st.session_state["flt_sub_ind"] = "הכל"
            sel_sub = st.selectbox("תת-תעשייה", sub_inds, key="flt_sub_ind")

        with r2_c2:
            sel_dir = st.selectbox(
                "כיוון היום",
                ["הכל", "ירוקות היום בלבד", "אדומות היום בלבד"],
                key="flt_dir",
            )

        with r2_c3:
            sel_earn = st.selectbox(
                "דוחות כספיים",
                [
                    "הכל",
                    "ללא דוחות ב-7 ימים קרובים",
                    "ללא דוחות ב-14 ימים קרובים",
                    "רק דוחות ב-7 ימים קרובים",
                ],
                key="flt_earn",
            )

        with r2_c4:
            sort_choice = st.selectbox(
                "מיון לפי",
                [
                    "סימול (A-Z)",
                    "% שינוי יומי (גבוה לנמוך)",
                    "% שינוי יומי (נמוך לגבוה)",
                    "Rel Vol 5D (גבוה לנמוך)",
                    "ATR Squeeze % (גבוה לנמוך)",
                    "ATR % (גבוה לנמוך)",
                    "RSI 14 (נמוך לגבוה)",
                    "RSI 14 (גבוה לנמוך)",
                    "קרבה לדוחות כספיים",
                ],
                key="flt_sort",
            )

        # --- Row 3: Numeric Technical Thresholds ---
        r3_c1, r3_c2, r3_c3, r3_c4 = st.columns([1.1, 1.1, 1.1, 1.8])

        with r3_c1:
            min_rvol = st.number_input(
                "מינימום Rel Vol 5D",
                min_value=0.0,
                value=0.0,
                step=0.2,
                key="flt_rvol",
            )

        with r3_c2:
            min_squeeze = st.number_input(
                "מינימום ATR Squeeze %",
                min_value=0.0,
                max_value=100.0,
                value=0.0,
                step=5.0,
                key="flt_squeeze",
            )

        with r3_c3:
            min_atr_pct = st.number_input(
                "מינימום ATR %",
                min_value=0.0,
                value=0.0,
                step=0.5,
                key="flt_atr_pct",
            )

        with r3_c4:
            rsi_range = st.slider(
                "טווח RSI (14)",
                min_value=0,
                max_value=100,
                value=(0, 100),
                key="flt_rsi",
            )

        st.markdown("---")
        st.markdown(
            "**סינון ממוצעים נעים** "
            "<span style='color:#94A3B8; font-size:0.84rem;'>"
            "(סמן כל ממוצע שברצונך לכלול ובחר מעל / מתחת — מתאים לשילובי פולבק ומגמה)"
            "</span>",
            unsafe_allow_html=True,
        )

        # --- Row 4: Modular Moving Averages Checkboxes + Above/Below ---
        ma_cols = st.columns(4)
        ma_conditions: list[tuple[int, str]] = []
        for idx, period in enumerate((20, 50, 150, 200)):
            with ma_cols[idx]:
                use_ma = st.checkbox(f"סנן MA {period}", key=f"flt_use_ma_{period}")
                ma_side = st.radio(
                    f"כיוון MA {period}",
                    options=["מעל ▲", "מתחת ▼"],
                    horizontal=True,
                    disabled=not use_ma,
                    label_visibility="collapsed",
                    key=f"flt_dir_ma_{period}",
                )
                if use_ma:
                    ma_conditions.append((period, "Above" if "מעל" in ma_side else "Below"))

        st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
        _, btn_reset_col = st.columns([4.2, 1.2])
        with btn_reset_col:
            st.button(
                "איפוס כל המסננים",
                on_click=_reset_all_filters,
                use_container_width=True,
            )

    # === APPLY FILTERS ===
    out = df.copy()

    if search_q:
        mask = (
            out["symbol"].fillna("").str.lower().str.contains(search_q, regex=False)
            | out.get("company_name", pd.Series("", index=out.index)).fillna("").str.lower().str.contains(search_q, regex=False)
            | out.get("short_summary", pd.Series("", index=out.index)).fillna("").str.lower().str.contains(search_q, regex=False)
        )
        out = out[mask]

    if sel_exch != "הכל" and "exchange" in out.columns:
        out = out[out["exchange"] == sel_exch]

    if sel_sector != "הכל" and "sector" in out.columns:
        out = out[out["sector"] == sel_sector]

    if sel_ind != "הכל" and "industry" in out.columns:
        out = out[out["industry"] == sel_ind]

    if sel_sub != "הכל" and "sub_industry" in out.columns:
        out = out[out["sub_industry"] == sel_sub]

    if sel_dir == "ירוקות היום בלבד" and "change_today_pct" in out.columns:
        out = out[out["change_today_pct"].fillna(0) > 0]
    elif sel_dir == "אדומות היום בלבד" and "change_today_pct" in out.columns:
        out = out[out["change_today_pct"].fillna(0) < 0]

    if sel_earn != "הכל" and "next_earnings_date" in out.columns:
        today_dt = datetime.now(timezone.utc).date()
        parsed_dates = pd.to_datetime(out["next_earnings_date"], errors="coerce").dt.date
        days_diff = parsed_dates.apply(lambda d: (d - today_dt).days if pd.notna(d) else None)
        if sel_earn == "ללא דוחות ב-7 ימים קרובים":
            out = out[days_diff.isna() | (days_diff < 0) | (days_diff > 7)]
        elif sel_earn == "ללא דוחות ב-14 ימים קרובים":
            out = out[days_diff.isna() | (days_diff < 0) | (days_diff > 14)]
        elif sel_earn == "רק דוחות ב-7 ימים קרובים":
            out = out[days_diff.notna() & (days_diff >= 0) & (days_diff <= 7)]

    if min_rvol > 0 and "rel_vol_5d" in out.columns:
        out = out[out["rel_vol_5d"].fillna(0) >= min_rvol]

    if min_squeeze > 0 and "atr_squeeze_pct" in out.columns:
        out = out[out["atr_squeeze_pct"].fillna(0) >= min_squeeze]

    if min_atr_pct > 0 and "atr_pct" in out.columns:
        out = out[out["atr_pct"].fillna(0) >= min_atr_pct]

    if rsi_range != (0, 100) and "rsi" in out.columns:
        low_rsi, high_rsi = rsi_range
        out = out[out["rsi"].notna() & (out["rsi"] >= low_rsi) & (out["rsi"] <= high_rsi)]

    for period, expected_status in ma_conditions:
        col_name = f"ma_{period}_status"
        if col_name in out.columns:
            out = out[out[col_name] == expected_status]

    # === APPLY SORTING ===
    if sort_choice == "% שינוי יומי (גבוה לנמוך)":
        out = out.sort_values("change_today_pct", ascending=False, na_position="last")
    elif sort_choice == "% שינוי יומי (נמוך לגבוה)":
        out = out.sort_values("change_today_pct", ascending=True, na_position="last")
    elif sort_choice == "Rel Vol 5D (גבוה לנמוך)" and "rel_vol_5d" in out.columns:
        out = out.sort_values("rel_vol_5d", ascending=False, na_position="last")
    elif sort_choice == "ATR Squeeze % (גבוה לנמוך)" and "atr_squeeze_pct" in out.columns:
        out = out.sort_values("atr_squeeze_pct", ascending=False, na_position="last")
    elif sort_choice == "ATR % (גבוה לנמוך)" and "atr_pct" in out.columns:
        out = out.sort_values("atr_pct", ascending=False, na_position="last")
    elif sort_choice == "RSI 14 (נמוך לגבוה)" and "rsi" in out.columns:
        out = out.sort_values("rsi", ascending=True, na_position="last")
    elif sort_choice == "RSI 14 (גבוה לנמוך)" and "rsi" in out.columns:
        out = out.sort_values("rsi", ascending=False, na_position="last")
    elif sort_choice == "קרבה לדוחות כספיים" and "next_earnings_date" in out.columns:
        out = out.sort_values("next_earnings_date", ascending=True, na_position="last")
    else:
        out = out.sort_values("symbol", ascending=True)

    return out.reset_index(drop=True)


# === [SEC-04: STOCK RECTANGLE CARDS GRID (4 PER ROW + WRAPPING NAMES + EXPANDED HEIGHT)] ===
def render_cards_grid(df_filtered: pd.DataFrame) -> None:
    if df_filtered.empty:
        st.warning("לא נמצאו מניות התואמות לסינון שנבחר.")
        return

    st.markdown(
        """
        <style>
        .stock-card {
            min-height: 224px !important;
            display: flex !important;
            flex-direction: column !important;
            justify-content: space-between !important;
            padding: 13px 13px 12px 13px !important;
        }
        .stock-card-top {
            display: flex !important;
            justify-content: space-between !important;
            align-items: flex-start !important;
            gap: 8px !important;
            margin-bottom: 10px !important;
        }
        .stock-identity {
            display: flex !important;
            align-items: flex-start !important;
            gap: 9px !important;
            flex: 1 1 auto !important;
            min-width: 0 !important;
            padding-left: 4px !important;
        }
        .stock-name {
            font-size: 0.85rem !important;
            font-weight: 700 !important;
            line-height: 1.24 !important;
            color: #F8FAFC !important;
            white-space: normal !important;
            word-break: break-word !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
            display: -webkit-box !important;
            -webkit-line-clamp: 2 !important;
            -webkit-box-orient: vertical !important;
            min-height: 2.12rem !important;
            max-height: 2.12rem !important;
        }
        .stock-ticker {
            font-size: 0.74rem !important;
            margin-top: 2px !important;
        }
        .stock-price-block {
            flex-shrink: 0 !important;
            text-align: left !important;
        }
        .stock-pct {
            font-size: 0.88rem !important;
        }
        .stock-price {
            font-size: 0.84rem !important;
        }
        .signal-inner-box {
            min-height: 132px !important;
            flex: 1 1 auto !important;
            display: flex !important;
            flex-direction: column !important;
            justify-content: space-between !important;
            padding: 11px 12px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    page_size = 32
    total_pages = max(1, (len(df_filtered) + page_size - 1) // page_size)
    if total_pages > 1:
        pg_num = st.number_input(
            f"עמוד (מתוך {total_pages})",
            min_value=1,
            max_value=total_pages,
            value=1,
            step=1,
            key="cards_page_num",
        )
    else:
        pg_num = 1

    start_idx = (pg_num - 1) * page_size
    page_df = df_filtered.iloc[start_idx : start_idx + page_size]

    cols_per_row = 4
    rows_list = [page_df.iloc[i : i + cols_per_row] for i in range(0, len(page_df), cols_per_row)]

    for row_chunk in rows_list:
        cols = st.columns(cols_per_row)
        for col_idx, (_, r) in enumerate(row_chunk.iterrows()):
            sym = str(r["symbol"])
            comp_name = html.escape(str(r.get("company_name") or sym))
            logo_html = render_logo_html(sym, r.get("logo_url"), size=36)

            price_val = r.get("display_price")
            price_str = f"${price_val:,.2f}" if pd.notna(price_val) else "--"
            pct_str, pct_color = format_pct_color(
                r.get("change_today_pct") if pd.notna(r.get("change_today_pct")) else None
            )

            with cols[col_idx]:
                st.markdown(
                    f"""
                    <div class="stock-card">
                        <div class="stock-card-top">
                            <div class="stock-identity">
                                {logo_html}
                                <div style="flex:1; min-width:0;">
                                    <div class="stock-name" title="{comp_name}">{comp_name}</div>
                                    <div class="stock-ticker">{html.escape(sym)}</div>
                                </div>
                            </div>
                            <div class="stock-price-block">
                                <div class="stock-pct" style="color:{pct_color};">{pct_str}</div>
                                <div class="stock-price">{price_str}</div>
                            </div>
                        </div>
                        <div class="signal-inner-box">
                            <div>
                                <div class="signal-inner-label">סטטוס איתות</div>
                                <div class="signal-inner-status">ממתין לאיתות</div>
                            </div>
                            <div>
                                <div class="signal-score-row">
                                    <span>ציון</span>
                                    <span class="ltr-num">--</span>
                                </div>
                                <div class="signal-bar-bg"></div>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button("ניתוח עומק", key=f"open_dd_{sym}", use_container_width=True):
                    st.session_state["selected_symbol"] = sym
                    st.switch_page("views/deep_dive.py")


# === [SEC-05: MAIN PAGE ORCHESTRATION WITH LIVE FRAGMENT] ===
def render_live_workspace(all_symbols: list[str], auto_refresh_live: bool) -> None:
    if auto_refresh_live:
        refresh_live_prices_tv(all_symbols)

    df = load_market_dataframe()
    if df.empty:
        st.info("אין עדיין נתונים להצגה. לחץ על 'הוספה / סנכרון מניות חדשות' למעלה.")
        return

    df_filtered = render_filters_and_sort(df)

    live_series = df["live_updated_at"].dropna() if "live_updated_at" in df.columns else pd.Series(dtype=str)
    eod_series = df["updated_at"].dropna() if "updated_at" in df.columns else pd.Series(dtype=str)
    last_ts = live_series.max() if not live_series.empty else (eod_series.max() if not eod_series.empty else "")
    ts_display = str(last_ts)[:19].replace("T", " ") if pd.notna(last_ts) and str(last_ts) else "--"

    st.markdown(
        f"""
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; flex-wrap:wrap; gap:8px;">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                {('<span class="live-pill"><span class="live-dot"></span>LIVE</span>' if auto_refresh_live else '<span class="badge-pill badge-slate">נתוני סגירה (EOD)</span>')}
                <span class="badge-pill badge-blue">מציג {len(df_filtered)} מתוך {len(df)} מניות</span>
            </div>
            <div style="color:#94A3B8; font-size:0.8rem;">
                עדכון אחרון: <span class="ltr-num">{ts_display} UTC</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    render_cards_grid(df_filtered)


def main() -> None:
    df_init = load_market_dataframe()
    all_symbols = df_init["symbol"].tolist() if not df_init.empty else []

    live_on, run_every_sec = render_top_controls(all_symbols, df_init)

    if live_on:
        @st.fragment(run_every=run_every_sec)
        def _live_fragment():
            render_live_workspace(all_symbols, auto_refresh_live=True)

        _live_fragment()
    else:
        render_live_workspace(all_symbols, auto_refresh_live=False)


main()
