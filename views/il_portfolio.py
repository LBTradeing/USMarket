import html
from datetime import date, datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import streamlit as st

from il_portfolio_helpers import (
    compute_il_portfolio_analytics,
    record_il_transaction,
    trigger_manual_price_sync,
)

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")

HEBREW_MONTHS = {
    1: "ינואר",
    2: "פברואר",
    3: "מרץ",
    4: "אפריל",
    5: "מאי",
    6: "יוני",
    7: "יולי",
    8: "אוגוסט",
    9: "ספטמבר",
    10: "אוקטובר",
    11: "נובמבר",
    12: "דצמבר",
}

SUBPAGES = [
    ("overview", "מבט כללי"),
    ("returns", "תשואות תיק"),
    ("holdings", "ניתוח אחזקות"),
    ("visuals", "ניתוח ויזואלי"),
]


def _clean_html(raw: str) -> str:
    """מסיר רווחים מתחילת שורה כדי למנוע מ-Streamlit/Markdown לפרש HTML כבלוק קוד."""
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def _fmt_nis(val: Optional[float], signed: bool = False) -> str:
    if val is None:
        return "—"
    rounded = int(round(val))
    if signed:
        if rounded > 0:
            return f"+₪{rounded:,}"
        if rounded < 0:
            return f"-₪{abs(rounded):,}"
        return "₪0"
    if rounded < 0:
        return f"-₪{abs(rounded):,}"
    return f"₪{rounded:,}"


def _fmt_pct(val: Optional[float], signed: bool = True, decimals: int = 2) -> str:
    if val is None:
        return "—"
    if signed:
        if val > 0.0001:
            return f"+{val:.{decimals}f}%"
        if val < -0.0001:
            return f"{val:.{decimals}f}%"
        return f"0.{'0' * decimals}%"
    return f"{val:.{decimals}f}%"


def _fmt_agorot(val: Optional[float]) -> str:
    if val is None or val <= 0:
        return "—"
    return f"{val:,.2f}"


def _val_color(val: Optional[float]) -> str:
    if val is None:
        return "#94a3b8"
    if val > 0.0001:
        return "#10b981"
    if val < -0.0001:
        return "#ef4444"
    return "#e2e8f0"


def _build_sparkline_svg(values: List[float], width: int = 112, height: int = 28) -> str:
    """מייצר גרף קו מגמה SVG עבור 21 ימי המסחר האחרונים."""
    if not values or len(values) < 2:
        return '<span style="color:#64748b;font-size:12px;">—</span>'

    min_v = min(values)
    max_v = max(values)
    span = (max_v - min_v) if max_v != min_v else 1.0
    pad_x = 3.0
    pad_y = 4.0
    usable_w = width - 2 * pad_x
    usable_h = height - 2 * pad_y

    pts: List[str] = []
    n = len(values)
    for idx, v in enumerate(values):
        x = pad_x + (idx / (n - 1)) * usable_w
        y = pad_y + usable_h - ((v - min_v) / span) * usable_h
        pts.append(f"{x:.1f},{y:.1f}")

    is_up = values[-1] >= values[0]
    stroke_color = "#10b981" if is_up else "#ef4444"
    fill_color = "rgba(16,185,129,0.14)" if is_up else "rgba(239,68,68,0.14)"
    area_pts = f"{pad_x:.1f},{height - pad_y:.1f} " + " ".join(pts) + f" {width - pad_x:.1f},{height - pad_y:.1f}"
    last_x, last_y = pts[-1].split(",")

    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'style="display:block;margin:0 auto;overflow:visible;">'
        f'<polygon points="{area_pts}" fill="{fill_color}" />'
        f'<polyline fill="none" stroke="{stroke_color}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round" points="{" ".join(pts)}" />'
        f'<circle cx="{last_x}" cy="{last_y}" r="2.4" fill="{stroke_color}" />'
        f"</svg>"
    )


def _inject_ilp_styles() -> None:
    css = _clean_html("""
    <style>
    .ilp-root, .ilp-root * {
        box-sizing: border-box;
        font-family: 'Rubik', 'Heebo', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .ilp-root {
        direction: rtl;
        text-align: right;
        color: #f8fafc;
    }
    .ilp-page-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        background: linear-gradient(135deg, #0f172a 0%, #162033 100%);
        border: 1px solid #1e293b;
        border-radius: 14px;
        padding: 14px 20px;
        margin-bottom: 16px;
    }
    .ilp-page-title {
        font-size: 21px;
        font-weight: 700;
        color: #f8fafc;
        margin: 0;
    }
    .ilp-date-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: rgba(56, 189, 248, 0.12);
        border: 1px solid rgba(56, 189, 248, 0.28);
        color: #7dd3fc;
        font-size: 13px;
        font-weight: 600;
        padding: 4px 12px;
        border-radius: 999px;
        margin-right: 12px;
    }
    .ilp-grid-4 {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 14px;
        margin-bottom: 14px;
    }
    .ilp-grid-7 {
        display: grid;
        grid-template-columns: repeat(7, minmax(0, 1fr));
        gap: 10px;
        margin-bottom: 20px;
    }
    .ilp-grid-8 {
        display: grid;
        grid-template-columns: repeat(8, minmax(0, 1fr));
        gap: 10px;
        margin-bottom: 20px;
    }
    .ilp-card {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 14px;
        padding: 16px 18px;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
    }
    .ilp-card-label {
        font-size: 13px;
        font-weight: 500;
        color: #94a3b8;
        margin-bottom: 8px;
    }
    .ilp-card-main {
        font-size: 23px;
        font-weight: 700;
        line-height: 1.25;
        font-variant-numeric: tabular-nums;
    }
    .ilp-card-sub {
        font-size: 14px;
        font-weight: 600;
        margin-top: 4px;
        font-variant-numeric: tabular-nums;
    }
    .ilp-daily-equal {
        display: flex;
        align-items: baseline;
        gap: 10px;
        font-size: 19px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        margin-top: 4px;
    }
    .ilp-mini-box {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 12px;
        padding: 12px 10px;
        text-align: center;
    }
    .ilp-mini-title {
        font-size: 12.5px;
        font-weight: 600;
        color: #94a3b8;
        margin-bottom: 6px;
        white-space: nowrap;
    }
    .ilp-mini-pct {
        font-size: 16px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }
    .ilp-mini-nis {
        font-size: 13px;
        font-weight: 600;
        margin-top: 3px;
        font-variant-numeric: tabular-nums;
    }
    .ilp-long-bar {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
        gap: 10px;
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 14px;
        padding: 14px 16px;
        margin-bottom: 12px;
    }
    .ilp-bar-item {
        border-left: 1px solid #1e293b;
        padding: 2px 10px;
    }
    .ilp-bar-item:last-child {
        border-left: none;
    }
    .ilp-bar-lbl {
        font-size: 12px;
        color: #94a3b8;
        margin-bottom: 4px;
    }
    .ilp-bar-val {
        font-size: 17px;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }
    .ilp-section-title {
        font-size: 16px;
        font-weight: 700;
        color: #e2e8f0;
        margin: 18px 0 10px 0;
        display: flex;
        align-items: center;
        justify-content: space-between;
    }
    .ilp-table-wrap {
        width: 100%;
        overflow-x: auto;
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 14px;
        margin-bottom: 18px;
    }
    .ilp-table {
        width: 100%;
        border-collapse: collapse;
        table-layout: fixed;
        direction: rtl;
        font-variant-numeric: tabular-nums;
    }
    .ilp-table th {
        background: #131c31;
        color: #94a3b8;
        font-size: 12.5px;
        font-weight: 700;
        padding: 12px 8px;
        border-bottom: 1px solid #1e293b;
        text-align: center;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .ilp-table th.ilp-col-right, .ilp-table td.ilp-col-right {
        text-align: right;
        padding-right: 14px;
    }
    .ilp-table td {
        padding: 11px 8px;
        border-bottom: 1px solid rgba(30, 41, 59, 0.65);
        font-size: 13.5px;
        font-weight: 500;
        color: #f1f5f9;
        text-align: center;
        vertical-align: middle;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .ilp-table tbody tr:hover {
        background: rgba(30, 41, 59, 0.45);
    }
    .ilp-fund-name {
        font-weight: 700;
        font-size: 13.5px;
        color: #f8fafc;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }
    .ilp-fund-id {
        font-size: 11px;
        color: #64748b;
        margin-top: 2px;
    }
    .ilp-daily-cell {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 8px;
        font-size: 13.5px;
        font-weight: 700;
    }
    .ilp-ll-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 14px;
        margin-bottom: 18px;
    }
    .ilp-ll-card {
        background: #0f172a;
        border: 1px solid #1e293b;
        border-radius: 14px;
        padding: 14px 16px;
    }
    .ilp-ll-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 8px 4px;
        border-bottom: 1px solid rgba(30, 41, 59, 0.55);
        font-size: 13.5px;
    }
    .ilp-ll-row:last-child {
        border-bottom: none;
    }
    .ilp-heat-pos {
        background: rgba(16, 185, 129, 0.12);
        color: #10b981 !important;
        font-weight: 700 !important;
    }
    .ilp-heat-neg {
        background: rgba(239, 68, 68, 0.12);
        color: #ef4444 !important;
        font-weight: 700 !important;
    }
    @media (max-width: 1100px) {
        .ilp-grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .ilp-grid-7, .ilp-grid-8 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
        .ilp-ll-grid { grid-template-columns: 1fr; }
    }
    </style>
    """)
    st.markdown(css, unsafe_allow_html=True)


def render_il_sidebar_navigation() -> str:
    """
    מציג את תפריט המשנה האנכי של 'תיק ישראל' בסרגל הצדדי.
    מחזיר את מזהה תת-העמוד הפעיל ('overview' כברירת מחדל).
    """
    if "ilp_subpage" not in st.session_state:
        st.session_state["ilp_subpage"] = "overview"

    st.sidebar.markdown(
        '<div style="direction:rtl;text-align:right;font-size:12px;font-weight:700;'
        'color:#7dd3fc;margin:8px 4px 6px 4px;letter-spacing:0.3px;">תפריט תיק ישראל</div>',
        unsafe_allow_html=True,
    )

    for key, label in SUBPAGES:
        is_current = st.session_state["ilp_subpage"] == key
        btn_type = "primary" if is_current else "secondary"
        if st.sidebar.button(
            label,
            key=f"ilp_nav_{key}",
            use_container_width=True,
            type=btn_type,
        ):
            st.session_state["ilp_subpage"] = key
            st.rerun()

    return st.session_state["ilp_subpage"]


def _render_top_bar_and_tx_modal(data: Dict[str, Any], subpage_label: str) -> None:
    """סרגל כותרת עליון עם תאריך עדכון + כפתורי הזנת פעולה וסנכרון שערים."""
    if "ilp_show_tx_form" not in st.session_state:
        st.session_state["ilp_show_tx_form"] = False

    col_title, col_tx_btn, col_sync_btn = st.columns([6.5, 1.7, 1.8])
    with col_title:
        header_html = _clean_html(f"""
        <div class="ilp-root">
            <div class="ilp-page-header" style="margin-bottom:0;padding:11px 18px;">
                <div style="display:flex;align-items:center;flex-wrap:wrap;gap:8px;">
                    <span class="ilp-page-title">תיק השקעות ישראל — {html.escape(subpage_label)}</span>
                    <span class="ilp-date-badge">עודכן: {html.escape(data['as_of_date'])}</span>
                </div>
            </div>
        </div>
        """)
        st.markdown(header_html, unsafe_allow_html=True)

    with col_tx_btn:
        st.markdown('<div style="height:6px;"></div>', unsafe_allow_html=True)
        if st.button("+ הזנת פעולה", key="ilp_btn_toggle_tx", use_container_width=True):
            st.session_state["ilp_show_tx_form"] = not st.session_state["ilp_show_tx_form"]
            st.rerun()

    with col_sync_btn:
        st.markdown('<div style="height:6px;"></div>', unsafe_allow_html=True)
        if st.button("רענן שערים עכשיו", key="ilp_btn_sync_now", use_container_width=True):
            with st.spinner("מסנכרן שערים מביזפורטל ומדד מהלמ\"ס..."):
                res = trigger_manual_price_sync()
            updated_cnt = res.get("updated_count", 0)
            unchanged_cnt = res.get("unchanged_count", 0)
            total_act = res.get("total_active", 0)
            cpi_cnt = res.get("cpi_synced", 0)

            if updated_cnt > 0:
                st.session_state["ilp_sync_feedback"] = (
                    "success",
                    f"עודכנו שערים חדשים עבור {updated_cnt} מתוך {total_act} קרנות (וסונכרנו {cpi_cnt} חודשי מדד).",
                )
            elif unchanged_cnt > 0:
                st.session_state["ilp_sync_feedback"] = (
                    "info",
                    f"השערים בבורסה טרם התעדכנו להיום ({unchanged_cnt} קרנות ללא שינוי מהשער האחרון) — "
                    f"מוצג השינוי היומי האחרון הקיים. סונכרנו {cpi_cnt} חודשי מדד.",
                )
            else:
                st.session_state["ilp_sync_feedback"] = (
                    "warning",
                    f"לא נמצאו שערים חדשים לעדכון (סונכרנו {cpi_cnt} חודשי מדד).",
                )
            st.rerun()

    feedback = st.session_state.pop("ilp_sync_feedback", None)
    if feedback:
        level, msg = feedback
        if level == "success":
            st.success(msg)
        elif level == "info":
            st.info(msg)
        else:
            st.warning(msg)

    if st.session_state["ilp_show_tx_form"]:
        with st.container(border=True):
            st.markdown(
                '<div style="direction:rtl;text-align:right;font-weight:700;font-size:16px;'
                'color:#f8fafc;margin-bottom:8px;">הזנת פעולת קנייה / מכירה חדשה</div>',
                unsafe_allow_html=True,
            )
            is_new_fund = st.checkbox("קרן חדשה (שאינה מופיעה ברשימה)", key="ilp_tx_is_new")

            all_funds = data.get("all_funds") or []
            fund_options = {f"{f['name']} ({f['fund_id']})": str(f["fund_id"]) for f in all_funds}

            c1, c2, c3 = st.columns([2.2, 1.2, 1.3])
            with c1:
                if is_new_fund:
                    new_name = st.text_input("שם הקרן החדשה *", key="ilp_tx_new_name")
                    new_fid = st.text_input("מספר נייר / סימבול *", key="ilp_tx_new_fid")
                    selected_fid = new_fid.strip()
                else:
                    chosen_label = st.selectbox(
                        "בחר קרן",
                        options=list(fund_options.keys()),
                        key="ilp_tx_existing_fund",
                    )
                    selected_fid = fund_options.get(chosen_label, "")
                    new_name = ""
            with c2:
                action_heb = st.selectbox("סוג פעולה", ["קנייה", "מכירה"], key="ilp_tx_action")
                action_code = "BUY" if action_heb == "קנייה" else "SELL"
            with c3:
                tx_date_val = st.date_input(
                    "תאריך ביצוע",
                    value=datetime.now(ISRAEL_TZ).date(),
                    key="ilp_tx_date",
                )

            if is_new_fund:
                nc1, nc2, nc3, nc4 = st.columns(4)
                with nc1:
                    new_isin = st.text_input("ISIN (אופציונלי)", key="ilp_tx_new_isin")
                with nc2:
                    new_geo = st.selectbox(
                        "גיאוגרפיה",
                        ['ארה"ב', "ישראל", "גלובלי", "אירופה", "הודו", "קריפטו", "אחר"],
                        key="ilp_tx_new_geo",
                    )
                with nc3:
                    new_type = st.selectbox(
                        "סוג קרן",
                        ["מחקה מדד", "מחקה סקטור", "קרן נאמנות", "קריפטו", "אחר"],
                        key="ilp_tx_new_type",
                    )
                with nc4:
                    new_hedged_str = st.selectbox('נטרול מט"ח', ["לא", "כן"], key="ilp_tx_new_hedged")
                    new_hedged = new_hedged_str == "כן"
            else:
                new_isin, new_geo, new_type, new_hedged = "", "אחר", "מחקה מדד", None

            m1, m2, m3, m4 = st.columns(4)
            with m1:
                amount_nis = st.number_input("סכום העסקה (₪) *", min_value=0.0, step=100.0, key="ilp_tx_amt")
            with m2:
                exec_price_ag = st.number_input("שער ביצוע (אגורות)", min_value=0.0, step=1.0, key="ilp_tx_price")
            with m3:
                default_qty = (amount_nis / (exec_price_ag / 100.0)) if (amount_nis > 0 and exec_price_ag > 0) else 0.0
                qty_val = st.number_input(
                    "כמות יחידות",
                    min_value=0.0,
                    value=round(default_qty, 2),
                    step=1.0,
                    key="ilp_tx_qty",
                )
            with m4:
                fee_nis = st.number_input("עמלת פעולה (₪)", min_value=0.0, step=1.0, key="ilp_tx_fee")

            notes_val = st.text_input("הערות (אופציונלי)", key="ilp_tx_notes")

            b_save, b_cancel, _ = st.columns([1.4, 1.2, 5.4])
            with b_save:
                if st.button("שמור פעולה", type="primary", key="ilp_tx_submit", use_container_width=True):
                    if amount_nis <= 0:
                        st.error("יש להזין סכום עסקה גדול מ-0.")
                    else:
                        meta = (
                            {
                                "name": new_name,
                                "isin": new_isin,
                                "geography": new_geo,
                                "fund_type": new_type,
                                "currency_hedged": new_hedged,
                            }
                            if is_new_fund
                            else None
                        )
                        ok, msg = record_il_transaction(
                            tx_date=tx_date_val,
                            fund_id=selected_fid,
                            action_type=action_code,
                            amount_nis=amount_nis,
                            quantity=qty_val,
                            exec_price_agorot=exec_price_ag,
                            fee_nis=fee_nis,
                            notes=notes_val,
                            new_fund_meta=meta,
                        )
                        if ok:
                            st.session_state["ilp_show_tx_form"] = False
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
            with b_cancel:
                if st.button("ביטול", key="ilp_tx_cancel", use_container_width=True):
                    st.session_state["ilp_show_tx_form"] = False
                    st.rerun()


def _render_overview_page(data: Dict[str, Any]) -> None:
    """טאב 1: מבט כללי."""
    tot_val = data["total_value"]
    ov_prof = data["overall_profit_all"]
    ov_yld = data["overall_yield_all"]
    act_prof = data["total_profit"]
    act_yld = data["total_yield"]
    d_nis = data["agg_daily_nis"]
    d_pct = data["agg_daily_pct"]

    # 1. ארבעת המלבנים הראשיים לפי הסדר המדויק
    top_cards_html = _clean_html(f"""
    <div class="ilp-root">
        <div class="ilp-grid-4">
            <div class="ilp-card">
                <div class="ilp-card-label">שווי תיק נוכחי</div>
                <div class="ilp-card-main" style="color:#f8fafc;">{_fmt_nis(tot_val)}</div>
                <div class="ilp-card-sub" style="color:#94a3b8;">הון מושקע פעיל: {_fmt_nis(data['total_cost'])}</div>
            </div>
            <div class="ilp-card">
                <div class="ilp-card-label">רווח / הפסד כולל</div>
                <div class="ilp-card-main" style="color:{_val_color(ov_prof)};">{_fmt_nis(ov_prof, signed=True)}</div>
                <div class="ilp-card-sub" style="color:{_val_color(ov_yld)};">{_fmt_pct(ov_yld)}</div>
            </div>
            <div class="ilp-card">
                <div class="ilp-card-label">רווח / הפסד פעיל</div>
                <div class="ilp-card-main" style="color:{_val_color(act_prof)};">{_fmt_nis(act_prof, signed=True)}</div>
                <div class="ilp-card-sub" style="color:{_val_color(act_yld)};">{_fmt_pct(act_yld)}</div>
            </div>
            <div class="ilp-card">
                <div class="ilp-card-label">שינוי יומי</div>
                <div class="ilp-daily-equal" style="color:{_val_color(d_nis)};">
                    <span>{_fmt_pct(d_pct)}</span>
                    <span>{_fmt_nis(d_nis, signed=True)}</span>
                </div>
                <div class="ilp-card-sub" style="color:#94a3b8;">מול יום מסחר קודם</div>
            </div>
        </div>
    </div>
    """)
    st.markdown(top_cards_html, unsafe_allow_html=True)

    # 2. שבעת מלבני טווחי הזמן (שבועי = 5 ימי מסחר, ללא סוגריים בכותרת)
    tf_keys = [
        ("w", "שבועי"),
        ("mStart", "מתחילת החודש"),
        ("m", "חודשי"),
        ("m3", "3 חודשים"),
        ("m6", "חצי שנה"),
        ("m9", "9 חודשים"),
        ("ytd", "מתחילת השנה (YTD)"),
    ]
    tf_boxes: List[str] = ['<div class="ilp-root"><div class="ilp-grid-7">']
    for k, title in tf_keys:
        pct_v = data["timeframes_returns"].get(k)
        nis_v = data["timeframes_profit"].get(k)
        clr = _val_color(pct_v)
        tf_boxes.append(
            f'<div class="ilp-mini-box">'
            f'<div class="ilp-mini-title">{html.escape(title)}</div>'
            f'<div class="ilp-mini-pct" style="color:{clr};">{_fmt_pct(pct_v)}</div>'
            f'<div class="ilp-mini-nis" style="color:{clr};">{_fmt_nis(nis_v, signed=True)}</div>'
            f"</div>"
        )
    tf_boxes.append("</div></div>")
    st.markdown("".join(tf_boxes), unsafe_allow_html=True)

    # 3. טבלת פירוט החזקות (רוחב עמודות אחיד, ללא תאריך תחת שער נוכחי, ללא פס כחול, 21 ימי מגמה)
    st.markdown('<div class="ilp-root"><div class="ilp-section-title">פירוט החזקות</div></div>', unsafe_allow_html=True)

    rows_html: List[str] = [
        '<div class="ilp-root"><div class="ilp-table-wrap"><table class="ilp-table">',
        "<colgroup>",
        '<col style="width:20%;">',  # שם קרן
        '<col style="width:9.5%;">',  # עלות ממוצעת
        '<col style="width:10%;">',  # הון מושקע
        '<col style="width:9.5%;">',  # שער נוכחי
        '<col style="width:13%;">',  # שינוי יומי (% ו-₪ באותו גודל)
        '<col style="width:10%;">',  # שווי נוכחי
        '<col style="width:10%;">',  # רווח / הפסד
        '<col style="width:8%;">',  # אחוז מהתיק
        '<col style="width:10%;">',  # מגמה 21 ימי מסחר
        "</colgroup>",
        "<thead><tr>",
        '<th class="ilp-col-right">שם קרן</th>',
        "<th>עלות ממוצעת</th>",
        "<th>הון מושקע</th>",
        "<th>שער נוכחי</th>",
        "<th>שינוי יומי</th>",
        "<th>שווי נוכחי</th>",
        "<th>רווח / הפסד</th>",
        "<th>אחוז מהתיק</th>",
        "<th>מגמה (21 ימים)</th>",
        "</tr></thead><tbody>",
    ]

    for f in data["fund_analysis"]:
        d_clr = _val_color(f["daily_change_nis"])
        p_clr = _val_color(f["total_profit"])
        spark_svg = _build_sparkline_svg(f.get("sparkline") or [])
        rows_html.append(
            "<tr>"
            f'<td class="ilp-col-right" title="{html.escape(f["name"])}">'
            f'<div class="ilp-fund-name">{html.escape(f["name"])}</div>'
            f'<div class="ilp-fund-id">{html.escape(f["id"])} • {f["qty"]:,.0f} יח׳</div>'
            "</td>"
            f"<td>{_fmt_agorot(f['avg_cost_agorot'])}</td>"
            f"<td>{_fmt_nis(f['cost_nis'])}</td>"
            f'<td style="font-weight:700;">{_fmt_agorot(f["current_price_agorot"])}</td>'
            f'<td><div class="ilp-daily-cell" style="color:{d_clr};">'
            f'<span>{_fmt_pct(f["daily_change_pct"])}</span>'
            f'<span>{_fmt_nis(f["daily_change_nis"], signed=True)}</span>'
            "</div></td>"
            f'<td style="font-weight:700;">{_fmt_nis(f["cur_val"])}</td>'
            f'<td style="color:{p_clr};font-weight:700;">{_fmt_nis(f["total_profit"], signed=True)}</td>'
            f'<td style="font-weight:600;color:#cbd5e1;">{f["weight_pct"]:.2f}%</td>'
            f"<td>{spark_svg}</td>"
            "</tr>"
        )

    rows_html.append("</tbody></table></div></div>")
    st.markdown("".join(rows_html), unsafe_allow_html=True)


def _render_returns_page(data: Dict[str, Any]) -> None:
    """טאב 2: תשואות תיק (שני מלבנים ארוכים + 8 ריבועים + טבלה שנתית וחודשית עם מתג נומינלי/ריאלי)."""
    if "ilp_returns_mode" not in st.session_state:
        st.session_state["ilp_returns_mode"] = "nominal"

    totals = data["totals"]
    tot_val = data["total_value"]
    net_inv = data["net_invested_all"]
    ov_prof = data["overall_profit_all"]
    act_prof = data["total_profit"]
    real_prof = data["overall_real_profit"]
    erosion = data["total_inflation_erosion"]
    cpi_pct = data["latest_cpi_annual_pct"]

    # מלבן ארוך ראשון: נתוני שווי ורווח
    bar1_html = _clean_html(f"""
    <div class="ilp-root">
        <div class="ilp-long-bar">
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">שווי תיק</div>
                <div class="ilp-bar-val" style="color:#f8fafc;">{_fmt_nis(tot_val)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">יתרת סגירה</div>
                <div class="ilp-bar-val" style="color:#f8fafc;">{_fmt_nis(tot_val)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">השקעה נטו</div>
                <div class="ilp-bar-val" style="color:#e2e8f0;">{_fmt_nis(net_inv)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">רווח / הפסד כולל</div>
                <div class="ilp-bar-val" style="color:{_val_color(ov_prof)};">{_fmt_nis(ov_prof, signed=True)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">רווח / הפסד פעיל</div>
                <div class="ilp-bar-val" style="color:{_val_color(act_prof)};">{_fmt_nis(act_prof, signed=True)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">רווח / הפסד נומינלי</div>
                <div class="ilp-bar-val" style="color:{_val_color(ov_prof)};">{_fmt_nis(ov_prof, signed=True)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">רווח / הפסד ריאלי</div>
                <div class="ilp-bar-val" style="color:{_val_color(real_prof)};">{_fmt_nis(real_prof, signed=True)}</div>
            </div>
        </div>
    </div>
    """)
    st.markdown(bar1_html, unsafe_allow_html=True)

    # מלבן ארוך שני: עמלות, מיסים ואינפלציה
    bar2_html = _clean_html(f"""
    <div class="ilp-root">
        <div class="ilp-long-bar">
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">עמלות מסחר</div>
                <div class="ilp-bar-val" style="color:#f59e0b;">{_fmt_nis(totals['trading_fees'])}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">דמי ניהול נטו</div>
                <div class="ilp-bar-val" style="color:#f59e0b;">{_fmt_nis(totals['net_mgmt_fees'])}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">מס ששולם</div>
                <div class="ilp-bar-val" style="color:#ef4444;">{_fmt_nis(totals['taxes'])}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">שחיקת אינפלציה</div>
                <div class="ilp-bar-val" style="color:#ef4444;">{_fmt_nis(erosion)}</div>
            </div>
            <div class="ilp-bar-item">
                <div class="ilp-bar-lbl">מדד הלמ״ס (12 חודשים)</div>
                <div class="ilp-bar-val" style="color:#38bdf8;">{cpi_pct:.2f}%</div>
            </div>
        </div>
    </div>
    """)
    st.markdown(bar2_html, unsafe_allow_html=True)

    # 8 ריבועי תקופות
    tf_8 = [
        ("w", "שבועי"),
        ("mStart", "מתחילת החודש"),
        ("m", "חודשי"),
        ("m3", "3 חודשים"),
        ("m6", "חצי שנה"),
        ("m9", "9 חודשים"),
        ("ytd", "מתחילת השנה (YTD)"),
        ("all", "תשואה כוללת"),
    ]
    sq_html: List[str] = ['<div class="ilp-root"><div class="ilp-grid-8">']
    for k, title in tf_8:
        if k == "all":
            pct_v = data["overall_yield_all"]
            nis_v = data["overall_profit_all"]
        else:
            pct_v = data["timeframes_returns"].get(k)
            nis_v = data["timeframes_profit"].get(k)
        clr = _val_color(pct_v)
        sq_html.append(
            f'<div class="ilp-mini-box">'
            f'<div class="ilp-mini-title">{html.escape(title)}</div>'
            f'<div class="ilp-mini-pct" style="color:{clr};">{_fmt_pct(pct_v)}</div>'
            f'<div class="ilp-mini-nis" style="color:{clr};">{_fmt_nis(nis_v, signed=True)}</div>'
            f"</div>"
        )
    sq_html.append("</div></div>")
    st.markdown("".join(sq_html), unsafe_allow_html=True)

    # מתג מעבר בין נומינלי לריאלי עבור עמודות תשואה ורווח
    is_real = st.session_state["ilp_returns_mode"] == "real"
    mode_label = "ריאלי (בניכוי מדד הלמ״ס)" if is_real else "נומינלי"

    hdr_c1, hdr_c2 = st.columns([6.5, 3.5])
    with hdr_c1:
        st.markdown(
            f'<div class="ilp-root"><div class="ilp-section-title" style="margin:6px 0;">'
            f"ביצועים שנתיים — מצב {mode_label}</div></div>",
            unsafe_allow_html=True,
        )
    with hdr_c2:
        b_nom, b_real = st.columns(2)
        with b_nom:
            if st.button(
                "תשואה / רווח נומינלי",
                key="ilp_btn_mode_nom",
                type="primary" if not is_real else "secondary",
                use_container_width=True,
            ):
                st.session_state["ilp_returns_mode"] = "nominal"
                st.rerun()
        with b_real:
            if st.button(
                "תשואה / רווח ריאלי",
                key="ilp_btn_mode_real",
                type="primary" if is_real else "secondary",
                use_container_width=True,
            ):
                st.session_state["ilp_returns_mode"] = "real"
                st.rerun()

    # טבלה שנתית
    years_sorted = sorted(data["annual_stats"].keys(), reverse=True)
    ann_html: List[str] = [
        '<div class="ilp-root"><div class="ilp-table-wrap"><table class="ilp-table">',
        "<colgroup>",
        '<col style="width:9%;">',
        '<col style="width:12%;">',
        '<col style="width:13%;">',
        '<col style="width:13%;">',
        '<col style="width:14%;">',
        '<col style="width:13%;">',
        '<col style="width:13%;">',
        '<col style="width:13%;">',
        "</colgroup>",
        "<thead><tr>",
        "<th>שנה</th>",
        f"<th>תשואה ({'ריאלית' if is_real else 'נומינלית'})</th>",
        f"<th>רווח ({'ריאלי' if is_real else 'נומינלי'})</th>",
        "<th>תחילת שנה</th>",
        "<th>הפקדות / משיכות</th>",
        "<th>סוף שנה</th>",
        "<th>עמלות</th>",
        "<th>מיסים</th>",
        "</tr></thead><tbody>",
    ]

    for y in years_sorted:
        st_y = data["annual_stats"][y]
        yld = st_y["real_yield"] if is_real else st_y["yield"]
        prof = st_y["real_profit"] if is_real else st_y["profit"]
        clr = _val_color(prof)
        flow_clr = "#38bdf8" if st_y["investment"] > 0 else ("#f59e0b" if st_y["investment"] < 0 else "#94a3b8")

        ann_html.append(
            "<tr>"
            f'<td style="font-weight:700;color:#f8fafc;">{y}</td>'
            f'<td style="color:{clr};font-weight:700;">{_fmt_pct(yld)}</td>'
            f'<td style="color:{clr};font-weight:700;">{_fmt_nis(prof, signed=True)}</td>'
            f"<td>{_fmt_nis(st_y['start_balance'])}</td>"
            f'<td style="color:{flow_clr};font-weight:600;">{_fmt_nis(st_y["investment"], signed=True)}</td>'
            f'<td style="font-weight:700;">{_fmt_nis(st_y["end_balance"])}</td>'
            f'<td style="color:#f59e0b;">{_fmt_nis(st_y["total_fees"])}</td>'
            f'<td style="color:#ef4444;">{_fmt_nis(st_y["taxes"])}</td>'
            "</tr>"
        )

    ann_html.append("</tbody></table></div></div>")
    st.markdown("".join(ann_html), unsafe_allow_html=True)

    # פירוט חודשי לשנה נבחרת
    st.markdown(
        '<div class="ilp-root"><div class="ilp-section-title">פירוט חודשי לפי שנה</div></div>',
        unsafe_allow_html=True,
    )
    selected_year = st.selectbox(
        "בחר שנה להצגת פירוט חודשי",
        options=years_sorted,
        index=0,
        key="ilp_selected_month_year",
        label_visibility="collapsed",
    )

    m_dict = data["monthly_stats"].get(selected_year, {})
    mon_html: List[str] = [
        '<div class="ilp-root"><div class="ilp-table-wrap"><table class="ilp-table">',
        "<colgroup>",
        '<col style="width:11%;">',
        '<col style="width:12%;">',
        '<col style="width:13%;">',
        '<col style="width:13%;">',
        '<col style="width:14%;">',
        '<col style="width:13%;">',
        '<col style="width:12%;">',
        '<col style="width:12%;">',
        "</colgroup>",
        "<thead><tr>",
        f"<th>חודש ({selected_year})</th>",
        f"<th>תשואה ({'ריאלית' if is_real else 'נומינלית'})</th>",
        f"<th>רווח ({'ריאלי' if is_real else 'נומינלי'})</th>",
        "<th>תחילת חודש</th>",
        "<th>הפקדות / משיכות</th>",
        "<th>סוף חודש</th>",
        "<th>עמלות</th>",
        "<th>מיסים</th>",
        "</tr></thead><tbody>",
    ]

    for m_num in sorted(m_dict.keys()):
        st_m = m_dict[m_num]
        yld_m = st_m["real_yield"] if is_real else st_m["yield"]
        prof_m = st_m["real_profit"] if is_real else st_m["profit"]
        clr_m = _val_color(prof_m)
        flow_m_clr = "#38bdf8" if st_m["investment"] > 0 else ("#f59e0b" if st_m["investment"] < 0 else "#94a3b8")

        mon_html.append(
            "<tr>"
            f'<td style="font-weight:700;color:#e2e8f0;">{HEBREW_MONTHS.get(m_num, str(m_num))}</td>'
            f'<td style="color:{clr_m};font-weight:700;">{_fmt_pct(yld_m)}</td>'
            f'<td style="color:{clr_m};font-weight:700;">{_fmt_nis(prof_m, signed=True)}</td>'
            f"<td>{_fmt_nis(st_m['start_balance'])}</td>"
            f'<td style="color:{flow_m_clr};font-weight:600;">{_fmt_nis(st_m["investment"], signed=True)}</td>'
            f'<td style="font-weight:700;">{_fmt_nis(st_m["end_balance"])}</td>'
            f'<td style="color:#f59e0b;">{_fmt_nis(st_m["total_fees"])}</td>'
            f'<td style="color:#ef4444;">{_fmt_nis(st_m["taxes"])}</td>'
            "</tr>"
        )

    mon_html.append("</tbody></table></div></div>")
    st.markdown("".join(mon_html), unsafe_allow_html=True)


def _render_holdings_analysis_page(data: Dict[str, Any]) -> None:
    """טאב 3: ניתוח החזקות (כרטיסיות קיצון + מובילות/מפגרות באחוז ובשקלים + מטריצת ביצועים מיושרת)."""
    if "ilp_matrix_unit" not in st.session_state:
        st.session_state["ilp_matrix_unit"] = "pct"

    funds = data["fund_analysis"]
    if not funds:
        st.info("אין קרנות פעילות להצגה.")
        return

    # 1. כרטיסיות קיצון כלליות
    best_nis = max(funds, key=lambda x: x["total_profit"])
    best_pct = max(funds, key=lambda x: x["total_yield"])
    worst_pct = min(funds, key=lambda x: x["total_yield"])
    worst_nis = min(funds, key=lambda x: x["total_profit"])

    extremes_html = _clean_html(f"""
    <div class="ilp-root">
        <div class="ilp-grid-4">
            <div class="ilp-card">
                <div class="ilp-card-label">הרווחית ביותר (₪)</div>
                <div class="ilp-card-main" style="color:{_val_color(best_nis['total_profit'])};">{_fmt_nis(best_nis['total_profit'], signed=True)}</div>
                <div class="ilp-card-sub" style="color:#cbd5e1;">{html.escape(best_nis['name'])} ({_fmt_pct(best_nis['total_yield'])})</div>
            </div>
            <div class="ilp-card">
                <div class="ilp-card-label">התשואה הגבוהה ביותר (%)</div>
                <div class="ilp-card-main" style="color:{_val_color(best_pct['total_yield'])};">{_fmt_pct(best_pct['total_yield'])}</div>
                <div class="ilp-card-sub" style="color:#cbd5e1;">{html.escape(best_pct['name'])} ({_fmt_nis(best_pct['total_profit'], signed=True)})</div>
            </div>
            <div class="ilp-card">
                <div class="ilp-card-label">התשואה הנמוכה ביותר (%)</div>
                <div class="ilp-card-main" style="color:{_val_color(worst_pct['total_yield'])};">{_fmt_pct(worst_pct['total_yield'])}</div>
                <div class="ilp-card-sub" style="color:#cbd5e1;">{html.escape(worst_pct['name'])} ({_fmt_nis(worst_pct['total_profit'], signed=True)})</div>
            </div>
            <div class="ilp-card">
                <div class="ilp-card-label">המופסדת ביותר (₪)</div>
                <div class="ilp-card-main" style="color:{_val_color(worst_nis['total_profit'])};">{_fmt_nis(worst_nis['total_profit'], signed=True)}</div>
                <div class="ilp-card-sub" style="color:#cbd5e1;">{html.escape(worst_nis['name'])} ({_fmt_pct(worst_nis['total_yield'])})</div>
            </div>
        </div>
    </div>
    """)
    st.markdown(extremes_html, unsafe_allow_html=True)

    # 2. קרנות מובילות ומפגרות לפי טווח זמן (כולל אחוז + שקלים)
    tf_list = [
        ("w", "שבועי"),
        ("mStart", "מתחילת החודש"),
        ("m", "חודשי"),
        ("m3", "3 חודשים"),
        ("m6", "חצי שנה"),
        ("m9", "9 חודשים"),
        ("ytd", "YTD"),
    ]

    leaders_rows: List[str] = []
    laggards_rows: List[str] = []

    for k, label in tf_list:
        valid = [f for f in funds if f["periods"].get(f"{k}Yield") is not None]
        if not valid:
            continue
        top_f = max(valid, key=lambda x: x["periods"][f"{k}Yield"])
        bot_f = min(valid, key=lambda x: x["periods"][f"{k}Yield"])

        t_pct = top_f["periods"][f"{k}Yield"]
        t_nis = top_f["periods"][f"{k}Profit"]
        t_clr = _val_color(t_pct)

        b_pct = bot_f["periods"][f"{k}Yield"]
        b_nis = bot_f["periods"][f"{k}Profit"]
        b_clr = _val_color(b_pct)

        leaders_rows.append(
            f'<div class="ilp-ll-row">'
            f'<span style="color:#94a3b8;font-weight:600;min-width:95px;">{html.escape(label)}</span>'
            f'<span style="color:#f8fafc;font-weight:600;flex:1;padding:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{html.escape(top_f["name"])}</span>'
            f'<span style="color:{t_clr};font-weight:700;white-space:nowrap;">{_fmt_pct(t_pct)} &nbsp;|&nbsp; {_fmt_nis(t_nis, signed=True)}</span>'
            f"</div>"
        )
        laggards_rows.append(
            f'<div class="ilp-ll-row">'
            f'<span style="color:#94a3b8;font-weight:600;min-width:95px;">{html.escape(label)}</span>'
            f'<span style="color:#f8fafc;font-weight:600;flex:1;padding:0 8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{html.escape(bot_f["name"])}</span>'
            f'<span style="color:{b_clr};font-weight:700;white-space:nowrap;">{_fmt_pct(b_pct)} &nbsp;|&nbsp; {_fmt_nis(b_nis, signed=True)}</span>'
            f"</div>"
        )

    ll_html = _clean_html(f"""
    <div class="ilp-root">
        <div class="ilp-ll-grid">
            <div class="ilp-ll-card">
                <div style="font-size:15px;font-weight:700;color:#10b981;margin-bottom:8px;">קרנות מובילות לפי טווח זמן</div>
                {''.join(leaders_rows)}
            </div>
            <div class="ilp-ll-card">
                <div style="font-size:15px;font-weight:700;color:#ef4444;margin-bottom:8px;">קרנות מפגרות לפי טווח זמן</div>
                {''.join(laggards_rows)}
            </div>
        </div>
    </div>
    """)
    st.markdown(ll_html, unsafe_allow_html=True)

    # 3. מטריצת ביצועי קרנות (מתג % מול ₪; במצב ₪ מופיעה עמודת 'הון מושקע' ראשונה)
    is_nis = st.session_state["ilp_matrix_unit"] == "nis"

    m_hdr1, m_hdr2 = st.columns([6.5, 3.5])
    with m_hdr1:
        st.markdown(
            '<div class="ilp-root"><div class="ilp-section-title" style="margin:6px 0;">'
            "מטריצת ביצועי קרנות</div></div>",
            unsafe_allow_html=True,
        )
    with m_hdr2:
        u_pct, u_nis = st.columns(2)
        with u_pct:
            if st.button(
                "תצוגת אחוזים (%)",
                key="ilp_btn_mat_pct",
                type="primary" if not is_nis else "secondary",
                use_container_width=True,
            ):
                st.session_state["ilp_matrix_unit"] = "pct"
                st.rerun()
        with u_nis:
            if st.button(
                "תצוגת שקלים (₪)",
                key="ilp_btn_mat_nis",
                type="primary" if is_nis else "secondary",
                use_container_width=True,
            ):
                st.session_state["ilp_matrix_unit"] = "nis"
                st.rerun()

    years_cols = sorted(data["annual_stats"].keys(), reverse=True)

    # חלוקת רוחב עמודות מדויקת ומאוזנת כך שכל עמודה תשב בדיוק מתחת לכותרת שלה
    col_defs: List[str] = ['<col style="width:16%;">']  # שם קרן
    if is_nis:
        col_defs.append('<col style="width:6.8%;">')  # הון מושקע (רק במצב שקלים)
    col_defs.append('<col style="width:6.8%;">')  # סה"כ

    remaining_cols_count = len(tf_list) + len(years_cols)
    used_pct = 16.0 + (6.8 if is_nis else 0.0) + 6.8
    each_col_pct = round((100.0 - used_pct) / max(1, remaining_cols_count), 2)
    for _ in range(remaining_cols_count):
        col_defs.append(f'<col style="width:{each_col_pct}%;">')

    mat_html: List[str] = [
        '<div class="ilp-root"><div class="ilp-table-wrap"><table class="ilp-table" style="min-width:1180px;">',
        "<colgroup>",
        "".join(col_defs),
        "</colgroup>",
        "<thead><tr>",
        '<th class="ilp-col-right">שם קרן</th>',
    ]
    if is_nis:
        mat_html.append("<th>הון מושקע</th>")
    mat_html.append("<th>סה״כ</th>")

    for _, t_lbl in tf_list:
        mat_html.append(f"<th>{html.escape(t_lbl)}</th>")
    for y in years_cols:
        mat_html.append(f"<th>{y}</th>")
    mat_html.append("</tr></thead><tbody>")

    def _format_cell(val: Optional[float]) -> str:
        if val is None:
            return '<td style="color:#475569;">-</td>'
        cls = "ilp-heat-pos" if val > 0.0001 else ("ilp-heat-neg" if val < -0.0001 else "")
        txt = _fmt_nis(val, signed=True) if is_nis else _fmt_pct(val)
        return f'<td class="{cls}">{txt}</td>'

    for f in funds:
        mat_html.append("<tr>")
        mat_html.append(
            f'<td class="ilp-col-right" title="{html.escape(f["name"])}">'
            f'<div class="ilp-fund-name">{html.escape(f["name"])}</div>'
            "</td>"
        )
        if is_nis:
            mat_html.append(f'<td style="font-weight:600;color:#cbd5e1;">{_fmt_nis(f["cost_nis"])}</td>')

        tot_metric = f["total_profit"] if is_nis else f["total_yield"]
        mat_html.append(_format_cell(tot_metric))

        for k, _ in tf_list:
            v = f["periods"].get(f"{k}Profit" if is_nis else f"{k}Yield")
            mat_html.append(_format_cell(v))

        for y in years_cols:
            y_obj = f["years"].get(y) or {}
            v = y_obj.get("profit" if is_nis else "yield")
            mat_html.append(_format_cell(v))

        mat_html.append("</tr>")

    mat_html.append("</tbody></table></div></div>")
    st.markdown("".join(mat_html), unsafe_allow_html=True)


def _render_visuals_placeholder() -> None:
    """טאב 4: ניתוח ויזואלי (יושלם בשלב הבא לבקשתך)."""
    st.markdown(
        _clean_html("""
        <div class="ilp-root">
            <div class="ilp-card" style="text-align:center;padding:48px 24px;">
                <div style="font-size:19px;font-weight:700;color:#e2e8f0;margin-bottom:8px;">
                    ניתוח ויזואלי וגרפי התפלגות
                </div>
                <div style="font-size:14px;color:#94a3b8;">
                    אזור זה מוכן להוספת הגרפים (פיזור החזקות, גיאוגרפיה, נטרול מט״ח ועמודות תשואה) בשלב הבא.
                </div>
            </div>
        </div>
        """),
        unsafe_allow_html=True,
    )


def render_il_portfolio(subpage: Optional[str] = None) -> None:
    """נקודת הכניסה הראשית לעמוד תיק ההשקעות הישראלי."""
    _inject_ilp_styles()

    active_sub = subpage or st.session_state.get("ilp_subpage", "overview")
    sub_label = dict(SUBPAGES).get(active_sub, "מבט כללי")

    with st.spinner("טוען נתוני תיק השקעות ישראלי..."):
        data = compute_il_portfolio_analytics()

    _render_top_bar_and_tx_modal(data, sub_label)

    if active_sub == "overview":
        _render_overview_page(data)
    elif active_sub == "returns":
        _render_returns_page(data)
    elif active_sub == "holdings":
        _render_holdings_analysis_page(data)
    else:
        _render_visuals_placeholder()


render_il_portfolio()
