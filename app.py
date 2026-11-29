# === [SEC-01: IMPORTS & PAGE CONFIG] ===
import streamlit as st
from ui_theme import apply_global_theme

st.set_page_config(
    page_title="מצב השוק | מעקב ואנליטיקה",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="auto",
)

apply_global_theme()

# === [SEC-01B: COMPACT TOP SPACING & HIERARCHICAL RTL SIDEBAR CSS] ===
st.markdown(
    """
    <style>
    /* הצמדת התוכן לחלק העליון של המסך במחשב */
    @media (min-width: 769px) {
        .block-container {
            padding-top: 1.1rem !important;
            padding-bottom: 1.5rem !important;
        }
        section[data-testid="stSidebar"][aria-expanded="true"] {
            width: 215px !important;
            min-width: 215px !important;
            max-width: 215px !important;
        }
    }
    header[data-testid="stHeader"] {
        background: transparent !important;
        height: 2.2rem !important;
    }

    section[data-testid="stSidebar"] > div:first-child {
        padding-top: 0.75rem !important;
        padding-left: 0.55rem !important;
        padding-right: 0.55rem !important;
    }

    /* רמה 1: לשוניות ראשיות / תיקיות (מצב השוק, USA, ישראל) */
    .nav-main-anchor + div[data-testid="stVerticalBlock"] {
        gap: 0.25rem !important;
        margin-bottom: 4px !important;
    }
    .nav-main-anchor + div[data-testid="stVerticalBlock"] button {
        min-height: 38px !important;
        height: 38px !important;
        padding: 6px 12px !important;
        border-radius: 10px !important;
        justify-content: flex-start !important;
        text-align: right !important;
        direction: rtl !important;
    }
    .nav-main-anchor + div[data-testid="stVerticalBlock"] button div,
    .nav-main-anchor + div[data-testid="stVerticalBlock"] button p {
        width: 100% !important;
        text-align: right !important;
        direction: rtl !important;
        font-size: 0.94rem !important;
        font-weight: 700 !important;
    }
    .nav-main-anchor + div[data-testid="stVerticalBlock"] button[kind="secondary"] {
        background-color: #131926 !important;
        border: 1px solid #1E2638 !important;
        color: #F8FAFC !important;
    }
    .nav-main-anchor + div[data-testid="stVerticalBlock"] button[kind="secondary"]:hover {
        background-color: #1A2234 !important;
        border-color: #334155 !important;
    }
    .nav-main-anchor + div[data-testid="stVerticalBlock"] button[kind="primary"] {
        background-color: #2563EB !important;
        border: 1px solid #3B82F6 !important;
        color: #FFFFFF !important;
    }

    /* רמה 2: פריטי משנה תחת תיקיות USA ו-ישראל */
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] {
        gap: 0.2rem !important;
        padding-right: 10px !important;
        margin-right: 8px !important;
        border-right: 2px solid #1E293B !important;
        margin-top: 2px !important;
        margin-bottom: 10px !important;
    }
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] button {
        min-height: 32px !important;
        height: 32px !important;
        padding: 3px 10px !important;
        border-radius: 8px !important;
        justify-content: flex-start !important;
        text-align: right !important;
        direction: rtl !important;
    }
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] button div,
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] button p {
        width: 100% !important;
        text-align: right !important;
        direction: rtl !important;
        font-size: 0.85rem !important;
    }
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] button[kind="secondary"] {
        background: transparent !important;
        border: 1px solid transparent !important;
        color: #94A3B8 !important;
    }
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] button[kind="secondary"]:hover {
        background: rgba(255, 255, 255, 0.05) !important;
        color: #F8FAFC !important;
    }
    .nav-branch-anchor + div[data-testid="stVerticalBlock"] button[kind="primary"] {
        background: rgba(56, 189, 248, 0.14) !important;
        border: 1px solid rgba(56, 189, 248, 0.35) !important;
        color: #38BDF8 !important;
        font-weight: 700 !important;
    }

    /* רמה 3: תתי-תצוגות פנימיות בתוך יומן המסחר */
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] {
        gap: 0.15rem !important;
        padding-right: 10px !important;
        margin-right: 10px !important;
        border-right: 2px solid #263147 !important;
        margin-top: 1px !important;
        margin-bottom: 4px !important;
    }
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] button {
        min-height: 27px !important;
        height: 27px !important;
        padding: 2px 8px !important;
        border-radius: 7px !important;
        border: none !important;
        justify-content: flex-start !important;
        text-align: right !important;
        direction: rtl !important;
    }
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] button div,
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] button p {
        width: 100% !important;
        text-align: right !important;
        direction: rtl !important;
        font-size: 0.79rem !important;
    }
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] button[kind="secondary"] {
        background: transparent !important;
        color: #64748B !important;
    }
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] button[kind="secondary"]:hover {
        background: rgba(255, 255, 255, 0.04) !important;
        color: #CBD5E1 !important;
    }
    .nav-sub-anchor + div[data-testid="stVerticalBlock"] button[kind="primary"] {
        background: rgba(16, 185, 129, 0.14) !important;
        color: #10B981 !important;
        font-weight: 700 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# === [SEC-02: PAGE DEFINITIONS & HIERARCHICAL SIDEBAR NAVIGATION] ===
p_market = st.Page("views/market_status.py", title="מצב השוק", default=True)
p_journal = st.Page("views/journal.py", title="יומן המסחר")
p_screener = st.Page("views/screener.py", title="מעקב ואנליטיקה")
p_deep_dive = st.Page("views/deep_dive.py", title="ניתוח עומק")
p_il = st.Page("views/il_portfolio.py", title="ישראל")

pg = st.navigation(
    [p_market, p_journal, p_screener, p_deep_dive, p_il],
    position="hidden",
)

is_market_active = pg == p_market
is_usa_active = pg in (p_journal, p_screener, p_deep_dive)
is_il_active = pg == p_il

with st.sidebar:
    # 1. מצב השוק (לשונית ראשית עליונה)
    st.markdown('<div class="nav-main-anchor"></div>', unsafe_allow_html=True)
    with st.container():
        if st.button(
            "מצב השוק",
            key="nav_top_market",
            type="primary" if is_market_active else "secondary",
            use_container_width=True,
        ):
            if not is_market_active:
                st.switch_page(p_market)

    # 2. תיקייה / לשונית ראשית: USA (לחיצה פותחת את יומן המסחר)
    st.markdown('<div class="nav-main-anchor"></div>', unsafe_allow_html=True)
    with st.container():
        if st.button(
            "▾  USA",
            key="nav_top_usa",
            type="primary" if is_usa_active else "secondary",
            use_container_width=True,
        ):
            st.session_state["active_page"] = "יומן מסחר - עמוד הבית"
            if pg != p_journal:
                st.switch_page(p_journal)
            else:
                st.rerun()

    st.markdown('<div class="nav-branch-anchor"></div>', unsafe_allow_html=True)
    with st.container():
        # תת-לשונית 1 תחת USA: יומן המסחר
        if st.button(
            "יומן המסחר",
            key="nav_usa_journal",
            type="primary" if pg == p_journal else "secondary",
            use_container_width=True,
        ):
            if pg != p_journal:
                st.session_state["active_page"] = "יומן מסחר - עמוד הבית"
                st.switch_page(p_journal)

        # תתי-תצוגות פנימיות של יומן המסחר (מוצגות כאשר יומן המסחר פעיל)
        if pg == p_journal:
            st.markdown('<div class="nav-sub-anchor"></div>', unsafe_allow_html=True)
            with st.container():
                journal_subs = [
                    ("עמוד הבית", "יומן מסחר - עמוד הבית"),
                    ("פוזיציות ויומן עסקאות", "יומן מסחר - פוזיציות ויומן עסקאות"),
                ]
                curr_j_sub = st.session_state.get("active_page", "יומן מסחר - עמוד הבית")
                for lbl, k_val in journal_subs:
                    if st.button(
                        lbl,
                        key=f"nav_j_sub_{k_val}",
                        type="primary" if curr_j_sub == k_val else "secondary",
                        use_container_width=True,
                    ):
                        st.session_state["active_page"] = k_val
                        st.rerun()

        # תת-לשונית 2 תחת USA: מעקב ואנליטיקה
        if st.button(
            "מעקב ואנליטיקה",
            key="nav_usa_screener",
            type="primary" if pg in (p_screener, p_deep_dive) else "secondary",
            use_container_width=True,
        ):
            if pg != p_screener:
                st.switch_page(p_screener)

    # 3. תיקייה / לשונית ראשית: ישראל (לחיצה פותחת את מבט כללי)
    st.markdown('<div class="nav-main-anchor"></div>', unsafe_allow_html=True)
    with st.container():
        if st.button(
            "▾  ישראל",
            key="nav_top_il",
            type="primary" if is_il_active else "secondary",
            use_container_width=True,
        ):
            st.session_state["ilp_subpage"] = "overview"
            if pg != p_il:
                st.switch_page(p_il)
            else:
                st.rerun()

    st.markdown('<div class="nav-branch-anchor"></div>', unsafe_allow_html=True)
    with st.container():
        il_sub_items = [
            ("מבט כללי", "overview"),
            ("תשואות תיק", "returns"),
            ("ניתוח אחזקות", "holdings"),
            ("ניתוח ויזואלי", "visuals"),
        ]
        current_il_sub = st.session_state.get("ilp_subpage", "overview")
        for label, key_val in il_sub_items:
            is_curr = is_il_active and (current_il_sub == key_val)
            if st.button(
                label,
                key=f"nav_il_{key_val}",
                type="primary" if is_curr else "secondary",
                use_container_width=True,
            ):
                st.session_state["ilp_subpage"] = key_val
                if pg != p_il:
                    st.switch_page(p_il)
                else:
                    st.rerun()

pg.run()
