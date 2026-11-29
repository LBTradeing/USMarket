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

    /* צמצום רווחים אנכיים כלליים בסרגל הצד */
    section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        gap: 0.28rem !important;
    }

    /* יישור טקסט לימין בכל כפתורי התפריט */
    section[data-testid="stSidebar"] button {
        justify-content: flex-start !important;
        text-align: right !important;
        direction: rtl !important;
    }
    section[data-testid="stSidebar"] button > div,
    section[data-testid="stSidebar"] button p {
        width: 100% !important;
        text-align: right !important;
        direction: rtl !important;
        margin: 0 !important;
    }

    /* רמה 1: לשוניות ראשיות / תיקיות (מצב השוק, USA, ישראל) */
    section[data-testid="stSidebar"] .st-key-sb_main_market button,
    section[data-testid="stSidebar"] .st-key-sb_main_usa button,
    section[data-testid="stSidebar"] .st-key-sb_main_il button {
        min-height: 38px !important;
        height: 38px !important;
        padding: 6px 12px !important;
        border-radius: 10px !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_main_market button p,
    section[data-testid="stSidebar"] .st-key-sb_main_usa button p,
    section[data-testid="stSidebar"] .st-key-sb_main_il button p {
        font-size: 0.94rem !important;
        font-weight: 700 !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_main_market button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .st-key-sb_main_usa button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .st-key-sb_main_il button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .st-key-sb_main_market button[kind="secondary"],
    section[data-testid="stSidebar"] .st-key-sb_main_usa button[kind="secondary"],
    section[data-testid="stSidebar"] .st-key-sb_main_il button[kind="secondary"] {
        background-color: #131926 !important;
        border: 1px solid #1E2638 !important;
        color: #F8FAFC !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_main_market button[data-testid="stBaseButton-secondary"]:hover,
    section[data-testid="stSidebar"] .st-key-sb_main_usa button[data-testid="stBaseButton-secondary"]:hover,
    section[data-testid="stSidebar"] .st-key-sb_main_il button[data-testid="stBaseButton-secondary"]:hover {
        background-color: #1A2234 !important;
        border-color: #334155 !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_main_market button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] .st-key-sb_main_usa button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] .st-key-sb_main_il button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] .st-key-sb_main_market button[kind="primary"],
    section[data-testid="stSidebar"] .st-key-sb_main_usa button[kind="primary"],
    section[data-testid="stSidebar"] .st-key-sb_main_il button[kind="primary"] {
        background-color: #2563EB !important;
        border: 1px solid #3B82F6 !important;
        color: #FFFFFF !important;
    }

    /* רמה 2: תתי-תפריטים תחת USA ו-ישראל */
    section[data-testid="stSidebar"] .st-key-sb_branch_usa,
    section[data-testid="stSidebar"] .st-key-sb_branch_il {
        padding-right: 10px !important;
        margin-right: 8px !important;
        border-right: 2px solid #1E293B !important;
        margin-top: 2px !important;
        margin-bottom: 6px !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_branch_usa [data-testid="stVerticalBlock"],
    section[data-testid="stSidebar"] .st-key-sb_branch_il [data-testid="stVerticalBlock"] {
        gap: 0.18rem !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button,
    section[data-testid="stSidebar"] .st-key-sb_branch_il button {
        min-height: 31px !important;
        height: 31px !important;
        padding: 3px 10px !important;
        border-radius: 8px !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button p,
    section[data-testid="stSidebar"] .st-key-sb_branch_il button p {
        font-size: 0.85rem !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .st-key-sb_branch_il button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button[kind="secondary"],
    section[data-testid="stSidebar"] .st-key-sb_branch_il button[kind="secondary"] {
        background: transparent !important;
        border: 1px solid transparent !important;
        color: #94A3B8 !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button[data-testid="stBaseButton-secondary"]:hover,
    section[data-testid="stSidebar"] .st-key-sb_branch_il button[data-testid="stBaseButton-secondary"]:hover {
        background: rgba(255, 255, 255, 0.05) !important;
        color: #F8FAFC !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] .st-key-sb_branch_il button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] .st-key-sb_branch_usa button[kind="primary"],
    section[data-testid="stSidebar"] .st-key-sb_branch_il button[kind="primary"] {
        background: rgba(56, 189, 248, 0.14) !important;
        border: 1px solid rgba(56, 189, 248, 0.35) !important;
        color: #38BDF8 !important;
        font-weight: 700 !important;
    }

    /* רמה 3: תתי-תצוגות פנימיות בתוך יומן המסחר */
    section[data-testid="stSidebar"] .st-key-sb_sub_journal {
        padding-right: 10px !important;
        margin-right: 10px !important;
        border-right: 2px solid #263147 !important;
        margin-top: 1px !important;
        margin-bottom: 4px !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_sub_journal [data-testid="stVerticalBlock"] {
        gap: 0.12rem !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button {
        min-height: 26px !important;
        height: 26px !important;
        padding: 2px 8px !important;
        border-radius: 7px !important;
        border: none !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button p {
        font-size: 0.79rem !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button[data-testid="stBaseButton-secondary"],
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button[kind="secondary"] {
        background: transparent !important;
        color: #64748B !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button[data-testid="stBaseButton-secondary"]:hover {
        background: rgba(255, 255, 255, 0.04) !important;
        color: #CBD5E1 !important;
    }
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] .st-key-sb_sub_journal button[kind="primary"] {
        background: rgba(16, 185, 129, 0.14) !important;
        color: #10B981 !important;
        font-weight: 700 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# === [SEC-02: PAGE DEFINITIONS & COLLAPSIBLE HIERARCHICAL SIDEBAR] ===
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

# אתחול מצב פתיחה/סגירה של התיקיות (נפתח אוטומטית אם נכנסת ישירות לעמוד פנימי)
if "usa_nav_open" not in st.session_state:
    st.session_state["usa_nav_open"] = is_usa_active
if "il_nav_open" not in st.session_state:
    st.session_state["il_nav_open"] = is_il_active

with st.sidebar:
    # 1. מצב השוק (לשונית ראשית עליונה)
    with st.container(key="sb_main_market"):
        if st.button(
            "מצב השוק",
            key="nav_top_market",
            type="primary" if is_market_active else "secondary",
            use_container_width=True,
        ):
            if not is_market_active:
                st.switch_page(p_market)

    # 2. תיקייה / לשונית ראשית: USA (נפתחת ונסגרת בלחיצה)
    usa_arrow = "\u200F▾\u200F" if st.session_state["usa_nav_open"] else "\u200F◂\u200F"
    with st.container(key="sb_main_usa"):
        if st.button(
            f"{usa_arrow}  USA",
            key="nav_top_usa",
            type="primary" if is_usa_active else "secondary",
            use_container_width=True,
        ):
            new_usa_state = not st.session_state["usa_nav_open"]
            st.session_state["usa_nav_open"] = new_usa_state
            if new_usa_state and not is_usa_active:
                st.session_state["active_page"] = "יומן מסחר - עמוד הבית"
                st.switch_page(p_journal)
            else:
                st.rerun()

    if st.session_state["usa_nav_open"]:
        with st.container(key="sb_branch_usa"):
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

            # תתי-תצוגות פנימיות של יומן המסחר
            if pg == p_journal:
                with st.container(key="sb_sub_journal"):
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

    # 3. תיקייה / לשונית ראשית: ישראל (נפתחת ונסגרת בלחיצה)
    il_arrow = "\u200F▾\u200F" if st.session_state["il_nav_open"] else "\u200F◂\u200F"
    with st.container(key="sb_main_il"):
        if st.button(
            f"{il_arrow}  ישראל",
            key="nav_top_il",
            type="primary" if is_il_active else "secondary",
            use_container_width=True,
        ):
            new_il_state = not st.session_state["il_nav_open"]
            st.session_state["il_nav_open"] = new_il_state
            if new_il_state and not is_il_active:
                st.session_state["ilp_subpage"] = "overview"
                st.switch_page(p_il)
            else:
                st.rerun()

    if st.session_state["il_nav_open"]:
        with st.container(key="sb_branch_il"):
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
