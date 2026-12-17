"""DejaVu Log — Fast crash triage, Hindsight memory, saved incidents & settings."""

from __future__ import annotations

import html
import inspect
import re
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import streamlit as st

from sample_incidents import SAMPLE_CRASH_PRESETS

if TYPE_CHECKING:
    from auth_service import SupabaseAuthService
    from memory_brain import DejaVuMemoryBrain

st.set_page_config(
    page_title="DejaVu Log — Crash Memory",
    layout="wide",
    initial_sidebar_state="expanded",
)

SVG: dict[str, str] = {
    "mark": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 17.5h7"/><path d="M17.5 14v7"/></svg>',
    "search": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    "terminal": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>',
    "check": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    "ban": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m5.7 5.7 12.6 12.6"/></svg>',
    "plus": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>',
    "gear": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    "google": '<svg width="18" height="18" viewBox="0 0 24 24"><path fill="#EA4335" d="M12 5.04c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 1.79 14.97 1 12 1 7.36 1 3.37 3.66 1.43 7.53l3.66 2.84C5.96 7.42 8.73 5.04 12 5.04z"/><path fill="#4285F4" d="M23.49 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58l3.7 2.87c2.16-1.99 3.72-4.93 3.72-8.69z"/><path fill="#FBBC05" d="M5.09 14.63A6.99 6.99 0 0 1 4.72 12c0-.91.16-1.8.37-2.63L1.43 6.53A11.97 11.97 0 0 0 0 12c0 1.93.46 3.75 1.43 5.47l3.66-2.84z"/><path fill="#34A853" d="M12 23c3.24 0 5.95-1.08 7.93-2.91l-3.7-2.87c-1.08.72-2.45 1.16-4.23 1.16-3.27 0-6.04-2.38-6.91-5.55l-3.66 2.84C3.37 20.34 7.36 23 12 23z"/></svg>',
    "github": '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.57.1.78-.25.78-.55 0-.27-.01-1.16-.02-2.1-3.2.69-3.88-1.36-3.88-1.36-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.77 2.71 1.26 3.37.96.1-.75.4-1.26.73-1.55-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.07 11.07 0 0 1 5.79 0c2.21-1.49 3.18-1.18 3.18-1.18.63 1.59.23 2.76.11 3.05.74.8 1.19 1.83 1.19 3.09 0 4.42-2.69 5.39-5.25 5.68.41.36.78 1.06.78 2.14 0 1.54-.01 2.79-.01 3.17 0 .31.21.66.79.55A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5z"/></svg>',
}

NAV_PAGES: list[str] = [
    "Check Error",
    "Codebox",
    "Saved Incidents",
]


def _inject_styles(theme_mode: str = "light", show_sidebar: bool = True) -> None:
    is_dark = theme_mode == "dark"

    # Main surface tokens
    paper = "#111413" if is_dark else "#F5F3EE"
    card = "#1A1F1D" if is_dark else "#FFFFFF"
    inset = "#232926" if is_dark else "#ECE8DF"
    rule = "#2E3632" if is_dark else "#D6D0C4"
    ink = "#F2F5F3" if is_dark else "#161B18"
    ink_soft = "#B8C2BC" if is_dark else "#454E49"
    ink_faint = "#85918A" if is_dark else "#6D7570"

    # Interactive control tokens
    field_bg = "#141816" if is_dark else "#FFFFFF"
    btn_pri_bg = "#256D4E" if is_dark else "#1B4332"
    btn_pri_hover = "#2E855F" if is_dark else "#15573B"
    btn_sec_bg = "#202623" if is_dark else "#FFFFFF"
    btn_sec_hover = "#2A322E" if is_dark else "#ECE8DF"

    # Adaptive sidebar tokens (Light sidebar in Light mode, Charcoal sidebar in Dark mode)
    sb_bg = "#171A18" if is_dark else "#EAE6DC"
    sb_elevated = "#222724" if is_dark else "#FFFFFF"
    sb_border = "#2B322E" if is_dark else "#D4CEC2"
    sb_ink = "#F2F4F3" if is_dark else "#161B18"
    sb_muted = "#9BA59F" if is_dark else "#5C645F"
    sb_active_bg = "#2D6A4F" if is_dark else "#1B4332"
    sb_active_ink = "#FFFFFF"
    sb_hover = "#242A27" if is_dark else "#DFDAD0"

    # Popover flyout tokens (matches ChatGPT floating menu in Dark, crisp card in Light)
    pop_bg = "#1E2320" if is_dark else "#FFFFFF"
    pop_hover = "#2A312D" if is_dark else "#F1EFEA"
    pop_border = "#323A36" if is_dark else "#D8D2C6"

    # Semantic status tokens
    ok_bg = "#162920" if is_dark else "#EAF6EE"
    ok_border = "#2E5E45" if is_dark else "#9FD0B2"
    ok_ink = "#9EE0B9" if is_dark else "#14532D"
    warn_bg = "#2B1917" if is_dark else "#FDF1EE"
    warn_border = "#70362C" if is_dark else "#E8B4A9"
    warn_ink = "#FDBA9A" if is_dark else "#9A3412"
    amber_bg = "#2D2514" if is_dark else "#FEF3C7"
    amber_border = "#6B5524" if is_dark else "#F5C451"
    amber_ink = "#FCD34D" if is_dark else "#92400E"
    code_bg = "#141816" if is_dark else "#F2EFE8"

    sidebar_css = (
        """
        /* Desktop: docked sidebar with zero top whitespace */
        @media (min-width: 769px) {
            [data-testid="stHeader"] {
                display: none !important;
                height: 0 !important;
                min-height: 0 !important;
                padding: 0 !important;
            }

            [data-testid="stSidebarHeader"] {
                display: none !important;
                height: 0 !important;
                min-height: 0 !important;
                padding: 0 !important;
                margin: 0 !important;
            }

            [data-testid="stSidebar"] {
                display: flex !important;
                visibility: visible !important;
                opacity: 1 !important;
                transform: none !important;
                position: sticky !important;
                top: 0 !important;
                height: 100vh !important;
                overflow-y: auto !important;
                width: 248px !important;
                min-width: 248px !important;
                max-width: 248px !important;
                flex-shrink: 0 !important;
                margin-top: 0 !important;
                padding-top: 0 !important;
                border-right: 1px solid var(--sb-border) !important;
            }

            [data-testid="stSidebar"][aria-expanded="false"] {
                display: flex !important;
                visibility: visible !important;
                opacity: 1 !important;
                transform: none !important;
                width: 248px !important;
                min-width: 248px !important;
                max-width: 248px !important;
                margin-left: 0 !important;
            }

            [data-testid="stSidebarCollapseButton"],
            [data-testid="stExpandSidebarButton"],
            [data-testid="collapsedControl"] {
                display: none !important;
            }
        }

        /* Tablet breakpoint: slightly narrower sidebar & comfortable padding */
        @media (min-width: 769px) and (max-width: 1024px) {
            [data-testid="stSidebar"],
            [data-testid="stSidebar"][aria-expanded="false"] {
                width: 214px !important;
                min-width: 214px !important;
                max-width: 214px !important;
            }

            .block-container {
                padding: 12px 14px 36px 14px !important;
            }
        }
        """
        if show_sidebar
        else """
        [data-testid="stHeader"],
        [data-testid="stSidebarHeader"],
        [data-testid="stSidebar"],
        [data-testid="stSidebar"][aria-expanded="false"],
        [data-testid="stSidebarCollapseButton"],
        [data-testid="stExpandSidebarButton"],
        [data-testid="collapsedControl"],
        [data-testid="stPopoverBody"],
        [data-baseweb="popover"]:has([data-testid="stPopoverBody"]),
        [data-stale="true"],
        [data-testid="stElementContainer"][data-stale="true"],
        [data-testid="stLayoutWrapper"][data-stale="true"] {
            display: none !important;
            visibility: hidden !important;
            width: 0 !important;
            min-width: 0 !important;
            max-width: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            border: none !important;
        }
        """
    )

    st.markdown(
        f"""
        <style>
        :root {{
            --paper: {paper};
            --card: {card};
            --inset: {inset};
            --rule: {rule};
            --ink: {ink};
            --ink-soft: {ink_soft};
            --ink-faint: {ink_faint};
            --field-bg: {field_bg};
            --btn-pri-bg: {btn_pri_bg};
            --btn-pri-hover: {btn_pri_hover};
            --btn-sec-bg: {btn_sec_bg};
            --btn-sec-hover: {btn_sec_hover};
            --sb-bg: {sb_bg};
            --sb-elevated: {sb_elevated};
            --sb-border: {sb_border};
            --sb-ink: {sb_ink};
            --sb-muted: {sb_muted};
            --sb-active-bg: {sb_active_bg};
            --sb-active-ink: {sb_active_ink};
            --sb-hover: {sb_hover};
            --pop-bg: {pop_bg};
            --pop-hover: {pop_hover};
            --pop-border: {pop_border};
            --ok-bg: {ok_bg};
            --ok-border: {ok_border};
            --ok-ink: {ok_ink};
            --warn-bg: {warn_bg};
            --warn-border: {warn_border};
            --warn-ink: {warn_ink};
            --amber-bg: {amber_bg};
            --amber-border: {amber_border};
            --amber-ink: {amber_ink};
            --code-bg: {code_bg};
        }}

        html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
            background-color: var(--paper) !important;
            color: var(--ink) !important;
            font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Inter', sans-serif !important;
            font-size: clamp(13px, 1.05vw, 14.5px) !important;
            overflow-x: hidden !important;
        }}

        #MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{
            display: none !important;
        }}

        [data-testid="stIFrame"]:has(iframe[height="1"]) {{
            display: none !important;
            height: 0 !important;
            margin: 0 !important;
        }}

        /* Keep Streamlit transitions rock-solid without height collapse or dim flicker */
        [data-stale="true"],
        [data-testid="stElementContainer"][data-stale="true"],
        [data-testid="stLayoutWrapper"][data-stale="true"] {{
            opacity: 1 !important;
            transition: none !important;
        }}

        [data-testid="stElementContainer"]:has(> div > style),
        .element-container:has(> div > style) {{
            display: none !important;
            margin: 0 !important;
            padding: 0 !important;
            height: 0 !important;
        }}

        [data-testid="stSpinner"] {{
            padding: 4px 0 !important;
        }}

        [data-testid="stSpinnerIcon"] {{
            border-color: rgba(128, 145, 136, 0.30) !important;
            border-top-color: #3A8E68 !important;
            color: #3A8E68 !important;
        }}

        /* Full-pane centered loading view (never shown inside sidebar) */
        .dv-page-loader {{
            min-height: 62vh;
            width: 100%;
            display: flex;
            align-items: center;
            justify-content: center;
        }}

        @keyframes dvSpin {{
            0% {{ transform: rotate(0deg); }}
            100% {{ transform: rotate(360deg); }}
        }}

        .dv-ring {{
            width: 40px;
            height: 40px;
            border-radius: 999px;
            border: 3px solid rgba(128, 145, 136, 0.25);
            border-top-color: #3A8E68;
            animation: dvSpin 0.75s linear infinite;
        }}

        /* Adaptive text color for markdown & static elements (buttons set their own colors explicitly) */
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] span,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] li,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] h1,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] h2,
        [data-testid="stMain"] [data-testid="stMarkdownContainer"] h3,
        h1, h2, h3, h4 {{
            color: var(--ink) !important;
        }}

        {sidebar_css}

        [data-testid="stSidebar"] > div:first-child {{
            background-color: var(--sb-bg) !important;
            padding: 0 !important;
            margin-top: 0 !important;
            display: flex !important;
            flex-direction: column !important;
            height: 100% !important;
        }}

        [data-testid="stSidebarUserContent"] {{
            padding: 14px 12px 12px 12px !important;
            margin-top: 0 !important;
            flex: 1 1 auto !important;
            display: flex !important;
            flex-direction: column !important;
        }}

        [data-testid="stSidebarUserContent"] > div:first-child,
        [data-testid="stSidebarUserContent"] > div:first-child > [data-testid="stVerticalBlock"] {{
            flex: 1 1 auto !important;
            display: flex !important;
            flex-direction: column !important;
            min-height: 100% !important;
        }}

        /* Pin bottom profile/settings bar cleanly at the bottom */
        [data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"] > div:has(.dv-sb-bottom-anchor) {{
            margin-top: auto !important;
            padding-top: 10px !important;
        }}

        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] span,
        [data-testid="stSidebar"] div,
        [data-testid="stSidebar"] label {{
            color: var(--sb-ink) !important;
        }}

        [data-testid="stSidebar"] .stButton {{
            margin-bottom: 4px !important;
        }}

        [data-testid="stSidebar"] .stButton > button,
        [data-testid="stSidebar"] [data-testid="stPopover"] > button {{
            min-height: 36px !important;
            border-radius: 8px !important;
            font-size: clamp(12.5px, 1vw, 13.5px) !important;
            font-weight: 500 !important;
            justify-content: flex-start !important;
            text-align: left !important;
            box-shadow: none !important;
            transition: background-color 80ms ease !important;
            width: 100% !important;
            padding: 6px 10px !important;
        }}

        [data-testid="stSidebar"] .stButton > button > div,
        [data-testid="stSidebar"] [data-testid="stPopover"] > button > div {{
            justify-content: flex-start !important;
            text-align: left !important;
            width: 100% !important;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="primary"],
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {{
            background-color: var(--sb-active-bg) !important;
            border: 1px solid var(--sb-active-bg) !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="primary"] *,
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] *,
        [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover *,
        [data-testid="stSidebar"] [data-testid="stBaseButton-primary"]:hover * {{
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            font-weight: 600 !important;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="secondary"],
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {{
            background-color: transparent !important;
            border: 1px solid transparent !important;
            color: var(--sb-ink) !important;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="secondary"] *,
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] * {{
            color: var(--sb-ink) !important;
        }}

        [data-testid="stSidebar"] .stButton > button[kind="secondary"]:hover,
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover {{
            background-color: var(--sb-hover) !important;
            border-color: var(--sb-border) !important;
        }}

        /* Bottom-left profile & settings trigger */
        [data-testid="stSidebar"] [data-testid="stPopover"] button,
        [data-testid="stSidebar"] [data-testid="stPopoverButton"] {{
            background-color: var(--sb-elevated) !important;
            border: 1px solid var(--sb-border) !important;
            color: var(--sb-ink) !important;
            padding: 8px 10px !important;
            min-height: 42px !important;
            border-radius: 8px !important;
        }}

        [data-testid="stSidebar"] [data-testid="stPopover"] button *,
        [data-testid="stSidebar"] [data-testid="stPopoverButton"] * {{
            color: var(--sb-ink) !important;
            -webkit-text-fill-color: var(--sb-ink) !important;
            font-weight: 600 !important;
        }}

        [data-testid="stSidebar"] [data-testid="stPopover"] button:hover,
        [data-testid="stSidebar"] [data-testid="stPopoverButton"]:hover {{
            background-color: var(--sb-hover) !important;
        }}

        /* Compact ChatGPT-style Floating Popover Menu (Light + Dark portal safe) */
        [data-baseweb="popover"],
        [data-baseweb="popover"] > div,
        [data-baseweb="popover"] > div > div,
        [data-testid="stPopoverBody"] {{
            background-color: var(--pop-bg) !important;
            color: var(--ink) !important;
            border-radius: 12px !important;
        }}

        [data-testid="stPopoverBody"] {{
            border: 1px solid var(--pop-border) !important;
            padding: 8px !important;
            min-width: 244px !important;
            max-width: min(272px, calc(100vw - 24px)) !important;
            box-shadow: 0 12px 30px rgba(0, 0, 0, 0.28) !important;
        }}

        [data-testid="stPopoverBody"] [data-testid="stVerticalBlock"] {{
            gap: 2px !important;
        }}

        [data-testid="stPopoverBody"] p,
        [data-testid="stPopoverBody"] span,
        [data-testid="stPopoverBody"] div {{
            color: var(--ink) !important;
        }}

        .dv-pop-profile {{
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 6px 8px 8px 8px;
            border-bottom: 1px solid var(--pop-border);
            margin-bottom: 4px;
        }}

        .dv-avatar {{
            width: 28px;
            height: 28px;
            border-radius: 999px;
            background: #2D6A4F;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            font-size: 11px;
            font-weight: 700;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
        }}

        .dv-pop-divider {{
            border: none;
            border-top: 1px solid var(--pop-border);
            margin: 4px 4px;
        }}

        [data-testid="stPopoverBody"] .stButton {{
            margin-bottom: 0 !important;
        }}

        [data-testid="stPopoverBody"] .stButton > button {{
            min-height: 34px !important;
            padding: 5px 8px !important;
            border-radius: 7px !important;
            background: transparent !important;
            border: 1px solid transparent !important;
            color: var(--ink) !important;
            font-size: 13px !important;
            font-weight: 500 !important;
            justify-content: flex-start !important;
            text-align: left !important;
            box-shadow: none !important;
            width: 100% !important;
        }}

        [data-testid="stPopoverBody"] .stButton > button > div {{
            justify-content: flex-start !important;
            text-align: left !important;
            width: 100% !important;
        }}

        [data-testid="stPopoverBody"] .stButton > button * {{
            color: var(--ink) !important;
            font-size: 13px !important;
            font-weight: 500 !important;
        }}

        [data-testid="stPopoverBody"] .stButton > button:hover {{
            background-color: var(--pop-hover) !important;
        }}

        /* Main Workspace Container */
        .block-container {{
            max-width: 1180px !important;
            width: 100% !important;
            padding: 16px 22px 44px 22px !important;
            margin: 0 auto !important;
        }}

        [data-testid="column"] {{
            min-width: 0 !important;
        }}

        .dv-display {{
            font-family: 'Space Grotesk', sans-serif !important;
            font-size: clamp(19px, 2.1vw, 24px);
            font-weight: 700;
            letter-spacing: -0.02em;
            color: var(--ink) !important;
            margin: 0;
            overflow-wrap: anywhere;
        }}

        .dv-heading {{
            font-family: 'Space Grotesk', sans-serif !important;
            font-size: clamp(14.5px, 1.4vw, 16.5px);
            font-weight: 600;
            letter-spacing: -0.01em;
            color: var(--ink) !important;
            margin: 0;
            overflow-wrap: anywhere;
        }}

        .dv-mono {{
            font-family: 'IBM Plex Mono', monospace !important;
            overflow-wrap: anywhere;
        }}

        .dv-topbar {{
            background: var(--card);
            border: 1px solid var(--rule);
            border-radius: 10px;
            padding: 12px 16px;
            margin-bottom: 12px;
            box-shadow: 0 1px 2px rgba(0, 0, 0, {"0.25" if is_dark else "0.04"});
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            flex-wrap: wrap;
        }}

        .dv-card {{
            background: var(--card);
            border: 1px solid var(--rule);
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 12px;
            color: var(--ink);
            box-shadow: 0 1px 2px rgba(0, 0, 0, {"0.25" if is_dark else "0.04"});
            overflow-wrap: anywhere;
            word-break: break-word;
        }}

        .dv-card-ok {{
            background: var(--ok-bg);
            border: 1px solid var(--ok-border);
            border-left: 3px solid var(--ok-ink);
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 12px;
            color: var(--ok-ink) !important;
            overflow-wrap: anywhere;
        }}

        .dv-card-ok * {{
            color: var(--ok-ink) !important;
        }}

        .dv-card-warn {{
            background: var(--warn-bg);
            border: 1px solid var(--warn-border);
            border-left: 3px solid var(--warn-ink);
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 12px;
            color: var(--warn-ink) !important;
            overflow-wrap: anywhere;
        }}

        .dv-card-warn * {{
            color: var(--warn-ink) !important;
        }}

        .dv-tag {{
            display: inline-flex;
            align-items: center;
            gap: 5px;
            font-family: 'IBM Plex Mono', monospace !important;
            font-size: clamp(10.5px, 0.9vw, 11.5px);
            font-weight: 500;
            padding: 3px 8px;
            border-radius: 5px;
            border: 1px solid var(--rule);
            background: var(--inset);
            color: var(--ink) !important;
            max-width: 100%;
            overflow-wrap: anywhere;
        }}

        .dv-tag-ok {{
            background: var(--ok-bg);
            border-color: var(--ok-border);
            color: var(--ok-ink) !important;
        }}

        .dv-tag-warn {{
            background: var(--warn-bg);
            border-color: var(--warn-border);
            color: var(--warn-ink) !important;
        }}

        .dv-tag-amber {{
            background: var(--amber-bg);
            border-color: var(--amber-border);
            color: var(--amber-ink) !important;
        }}

        .dv-bar-bg {{
            width: 100%;
            height: 7px;
            background: var(--inset);
            border-radius: 999px;
            overflow: hidden;
            margin-top: 10px;
        }}

        .dv-bar-fill {{
            height: 100%;
            background: linear-gradient(90deg, #1B4332 0%, #3A8E68 100%);
            border-radius: 999px;
        }}

        .dv-console {{
            background: #101513;
            color: #E7ECE9 !important;
            border: 1px solid #2A3531;
            border-radius: 8px;
            padding: 11px 12px;
            font-family: 'IBM Plex Mono', monospace !important;
            font-size: clamp(11px, 0.95vw, 12px);
            line-height: 1.5;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            word-break: break-word;
            margin-top: 10px;
        }}

        /* Code Blocks, Alerts, Forms, Expanders & Select Dropdowns (Light + Dark safe!) */
        [data-testid="stCode"] {{
            background-color: var(--code-bg) !important;
            border: 1px solid var(--rule) !important;
            border-radius: 8px !important;
            overflow-x: auto !important;
        }}

        [data-testid="stCode"] pre,
        [data-testid="stCode"] code {{
            background-color: var(--code-bg) !important;
            color: var(--ink) !important;
            white-space: pre-wrap !important;
            overflow-wrap: anywhere !important;
            word-break: break-word !important;
            font-size: clamp(11px, 0.95vw, 12px) !important;
        }}

        [data-testid="stAlert"] {{
            background-color: var(--card) !important;
            border: 1px solid var(--rule) !important;
            border-radius: 8px !important;
        }}

        [data-testid="stAlert"] p,
        [data-testid="stAlert"] div {{
            color: var(--ink) !important;
        }}

        [data-testid="stForm"] {{
            background-color: var(--card) !important;
            border: 1px solid var(--rule) !important;
            border-radius: 10px !important;
            padding: 16px !important;
        }}

        label, [data-testid="stWidgetLabel"] p {{
            color: var(--ink) !important;
            font-size: clamp(11.5px, 0.95vw, 12.5px) !important;
            font-weight: 600 !important;
        }}

        input[type="text"],
        input[type="password"],
        input[type="email"],
        input[type="text"]:hover,
        input[type="password"]:hover,
        input[type="email"]:hover,
        input[type="text"]:focus,
        input[type="password"]:focus,
        input[type="email"]:focus,
        input[type="text"]:active,
        input[type="password"]:active,
        textarea,
        [data-baseweb="select"] > div {{
            background-color: var(--field-bg) !important;
            background: var(--field-bg) !important;
            color: var(--ink) !important;
            -webkit-text-fill-color: var(--ink) !important;
            caret-color: var(--ink) !important;
            border: 1px solid var(--rule) !important;
            border-radius: 7px !important;
            max-width: 100% !important;
            font-size: clamp(12.5px, 1vw, 13.5px) !important;
        }}

        [data-testid="stTextInputRootElement"] input,
        [data-testid="stTextInputRootElement"] input:hover,
        [data-testid="stTextInputRootElement"] input:focus,
        [data-testid="stTextInputRootElement"] input:active {{
            border: none !important;
            box-shadow: none !important;
            border-radius: 0 !important;
        }}

        [data-testid="stTextInputRootElement"] {{
            background-color: var(--field-bg) !important;
            background: var(--field-bg) !important;
            border: 1px solid var(--rule) !important;
            border-radius: 8px !important;
            overflow: hidden !important;
        }}

        [data-testid="stTextInputRootElement"]:focus-within {{
            border-color: #3A8E68 !important;
            box-shadow: 0 0 0 2px rgba(74, 222, 128, 0.25) !important;
        }}

        [data-testid="stTextInput"] [data-testid="InputInstructions"],
        [data-testid="stTextArea"] [data-testid="InputInstructions"] {{
            display: none !important;
        }}

        input:-webkit-autofill,
        input:-webkit-autofill:hover,
        input:-webkit-autofill:focus,
        input:-webkit-autofill:active {{
            -webkit-box-shadow: 0 0 0 1000px var(--field-bg) inset !important;
            box-shadow: 0 0 0 1000px var(--field-bg) inset !important;
            background-color: var(--field-bg) !important;
            -webkit-text-fill-color: var(--ink) !important;
            color: var(--ink) !important;
            caret-color: var(--ink) !important;
            transition: background-color 99999s ease-in-out 0s !important;
        }}

        input[type="text"]::placeholder,
        input[type="password"]::placeholder,
        input[type="email"]::placeholder,
        textarea::placeholder {{
            color: var(--ink-faint) !important;
            -webkit-text-fill-color: var(--ink-faint) !important;
            opacity: 1 !important;
        }}

        [data-baseweb="select"] svg,
        [data-testid="stCode"] button {{
            color: var(--ink) !important;
            fill: var(--ink) !important;
        }}

        [data-baseweb="select"] span,
        [data-baseweb="select"] div,
        [data-baseweb="popover"] ul,
        [data-baseweb="popover"] li {{
            background-color: var(--card) !important;
            color: var(--ink) !important;
        }}

        [data-baseweb="popover"] li:hover {{
            background-color: var(--inset) !important;
        }}

        textarea {{
            font-family: 'IBM Plex Mono', monospace !important;
            font-size: clamp(11.5px, 0.95vw, 12.5px) !important;
            line-height: 1.5 !important;
        }}

        input[type="text"]:focus, input[type="password"]:focus, input[type="email"]:focus, textarea:focus {{
            border-color: #3A8E68 !important;
            box-shadow: 0 0 0 2px rgba(74, 222, 128, 0.25) !important;
            outline: none !important;
        }}

        [data-baseweb="input"],
        [data-baseweb="input"] > div,
        [data-baseweb="base-input"],
        [data-baseweb="base-input"] > div {{
            background-color: var(--field-bg) !important;
            background: var(--field-bg) !important;
            border-color: var(--rule) !important;
            color: var(--ink) !important;
        }}

        [data-baseweb="input"] button,
        [data-baseweb="input"] button:hover,
        [data-baseweb="base-input"] button,
        [data-baseweb="base-input"] button:hover,
        [data-testid="stTextInput"] button,
        [data-testid="stTextInput"] button:hover {{
            background-color: var(--field-bg) !important;
            background: var(--field-bg) !important;
            color: var(--ink-soft) !important;
            border: none !important;
            box-shadow: none !important;
        }}

        [data-baseweb="input"] button svg,
        [data-baseweb="base-input"] button svg,
        [data-testid="stTextInput"] button svg {{
            color: var(--ink-soft) !important;
            fill: var(--ink-soft) !important;
        }}

        [data-testid="stCheckbox"] label p {{
            color: var(--ink-soft) !important;
            font-size: 12.5px !important;
            font-weight: 500 !important;
        }}

        /* Clean Tech Split-Screen Auth Panel */
        .dv-auth-tech-panel {{
            background: var(--card);
            border: 1px solid var(--rule);
            border-radius: 12px;
            padding: 28px 26px;
            background-image: radial-gradient(var(--rule) 1px, transparent 1px);
            background-size: 20px 20px;
        }}

        .dv-auth-metric-grid {{
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 10px;
            margin: 18px 0;
        }}

        .dv-auth-metric {{
            background: var(--inset);
            border: 1px solid var(--rule);
            border-radius: 8px;
            padding: 10px 12px;
        }}

        .dv-auth-step-row {{
            display: flex;
            align-items: flex-start;
            gap: 10px;
            padding: 10px 12px;
            border-radius: 8px;
            background: var(--card);
            border: 1px solid var(--rule);
            margin-bottom: 8px;
        }}

        .dv-auth-badge {{
            font-family: 'IBM Plex Mono', monospace !important;
            font-size: 10.5px;
            font-weight: 700;
            padding: 2px 7px;
            border-radius: 5px;
            background: var(--ok-bg);
            color: var(--ok-ink) !important;
            border: 1px solid var(--ok-border);
            flex-shrink: 0;
        }}

        [data-testid="stMain"] .stButton > button,
        [data-testid="stFormSubmitButton"] > button {{
            min-height: 42px !important;
            border-radius: 10px !important;
            font-size: clamp(12.5px, 1vw, 13.5px) !important;
            font-weight: 600 !important;
            box-shadow: none !important;
            white-space: normal !important;
            line-height: 1.25 !important;
            transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease !important;
        }}

        [data-testid="stMain"] .stButton > button:focus-visible,
        [data-testid="stFormSubmitButton"] > button:focus-visible {{
            outline: 2px solid #4ADE80 !important;
            outline-offset: 2px !important;
        }}

        [data-testid="stMain"] .stButton > button:disabled,
        [data-testid="stFormSubmitButton"] > button:disabled {{
            opacity: 0.5 !important;
            cursor: not-allowed !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="primary"],
        [data-testid="stMain"] [data-testid="stBaseButton-primary"],
        [data-testid="stFormSubmitButton"] > button[kind="primary"],
        [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"],
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primary"],
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primaryFormSubmit"],
        [data-testid="stFormSubmitButton"] > button:not([kind="secondary"]):not([kind="secondaryFormSubmit"]) {{
            background-color: var(--btn-pri-bg) !important;
            background: var(--btn-pri-bg) !important;
            border: 1px solid var(--btn-pri-bg) !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="primary"] *,
        [data-testid="stMain"] [data-testid="stBaseButton-primary"] *,
        [data-testid="stFormSubmitButton"] > button[kind="primary"] *,
        [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] *,
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primary"] *,
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primaryFormSubmit"] *,
        [data-testid="stFormSubmitButton"] > button:not([kind="secondary"]):not([kind="secondaryFormSubmit"]) * {{
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="primary"]:hover:not(:disabled),
        [data-testid="stMain"] .stButton > button[kind="primary"]:focus:not(:disabled),
        [data-testid="stMain"] .stButton > button[kind="primary"]:active:not(:disabled),
        [data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover:not(:disabled),
        [data-testid="stMain"] [data-testid="stBaseButton-primary"]:focus:not(:disabled),
        [data-testid="stFormSubmitButton"] > button[kind="primary"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primary"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primaryFormSubmit"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] > button:not([kind="secondary"]):not([kind="secondaryFormSubmit"]):hover:not(:disabled),
        [data-testid="stFormSubmitButton"] > button:not([kind="secondary"]):not([kind="secondaryFormSubmit"]):focus:not(:disabled) {{
            background-color: var(--btn-pri-hover) !important;
            background: var(--btn-pri-hover) !important;
            border-color: #4ADE80 !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="primary"]:hover:not(:disabled) *,
        [data-testid="stMain"] .stButton > button[kind="primary"]:focus:not(:disabled) *,
        [data-testid="stMain"] .stButton > button[kind="primary"]:active:not(:disabled) *,
        [data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover:not(:disabled) *,
        [data-testid="stMain"] [data-testid="stBaseButton-primary"]:focus:not(:disabled) *,
        [data-testid="stFormSubmitButton"] > button[kind="primary"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primary"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-primaryFormSubmit"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] > button:not([kind="secondary"]):not([kind="secondaryFormSubmit"]):hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] > button:not([kind="secondary"]):not([kind="secondaryFormSubmit"]):focus:not(:disabled) * {{
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="secondary"],
        [data-testid="stMain"] [data-testid="stBaseButton-secondary"],
        [data-testid="stFormSubmitButton"] > button[kind="secondary"],
        [data-testid="stFormSubmitButton"] > button[kind="secondaryFormSubmit"],
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-secondaryFormSubmit"] {{
            background-color: var(--btn-sec-bg) !important;
            background: var(--btn-sec-bg) !important;
            border: 1px solid var(--rule) !important;
            color: var(--ink) !important;
            -webkit-text-fill-color: var(--ink) !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="secondary"] *,
        [data-testid="stMain"] [data-testid="stBaseButton-secondary"] *,
        [data-testid="stFormSubmitButton"] > button[kind="secondary"] *,
        [data-testid="stFormSubmitButton"] > button[kind="secondaryFormSubmit"] *,
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-secondaryFormSubmit"] * {{
            color: var(--ink) !important;
            -webkit-text-fill-color: var(--ink) !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="secondary"]:hover:not(:disabled),
        [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] > button[kind="secondary"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] > button[kind="secondaryFormSubmit"]:hover:not(:disabled),
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-secondaryFormSubmit"]:hover:not(:disabled) {{
            background-color: #1B4332 !important;
            background: #1B4332 !important;
            border-color: #3A8E68 !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}

        [data-testid="stMain"] .stButton > button[kind="secondary"]:hover:not(:disabled) *,
        [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] > button[kind="secondary"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] > button[kind="secondaryFormSubmit"]:hover:not(:disabled) *,
        [data-testid="stFormSubmitButton"] [data-testid="stBaseButton-secondaryFormSubmit"]:hover:not(:disabled) * {{
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }}

        /* Mobile Hamburger Drawer & Responsive Stacking */
        @media (max-width: 768px) {{
            [data-testid="stHeader"] {{
                display: flex !important;
                background: transparent !important;
                height: 3rem !important;
                min-height: 3rem !important;
            }}

            [data-testid="stSidebar"] {{
                max-width: 84vw !important;
            }}

            .block-container {{
                padding: 8px 12px 36px 12px !important;
            }}

            [data-testid="collapsedControl"],
            [data-testid="stExpandSidebarButton"],
            [data-testid="stSidebarCollapseButton"] {{
                display: flex !important;
                align-items: center !important;
                justify-content: center !important;
                visibility: visible !important;
                opacity: 1 !important;
                z-index: 999999 !important;
            }}

            [data-testid="collapsedControl"] button,
            [data-testid="stExpandSidebarButton"] button,
            [data-testid="stSidebarCollapseButton"] button {{
                display: flex !important;
                align-items: center !important;
                justify-content: center !important;
                width: 40px !important;
                height: 40px !important;
                background: var(--sb-bg) !important;
                color: var(--sb-ink) !important;
                border: 1px solid var(--sb-border) !important;
                border-radius: 8px !important;
                box-shadow: 0 2px 6px rgba(0, 0, 0, 0.16) !important;
            }}

            [data-testid="collapsedControl"] svg,
            [data-testid="stExpandSidebarButton"] svg,
            [data-testid="stSidebarCollapseButton"] svg {{
                display: none !important;
            }}

            [data-testid="collapsedControl"] button::after,
            [data-testid="stExpandSidebarButton"] button::after,
            [data-testid="stSidebarCollapseButton"] button::after {{
                content: "☰";
                font-size: 18px;
                line-height: 1;
                color: var(--sb-ink);
            }}

            .dv-topbar {{
                padding: 11px 13px;
                flex-direction: column;
                align-items: flex-start;
                gap: 8px;
            }}

            .dv-card,
            .dv-card-ok,
            .dv-card-warn {{
                padding: 12px 13px;
                margin-bottom: 10px;
            }}

            [data-testid="stHorizontalBlock"] {{
                flex-direction: column !important;
                gap: 8px !important;
            }}

            [data-testid="stHorizontalBlock"] > [data-testid="column"] {{
                width: 100% !important;
                flex: 1 1 100% !important;
            }}

            [data-testid="stMain"] .stButton > button {{
                min-height: 42px !important;
            }}
        }}

        @media (max-width: 480px) {{
            .block-container {{
                padding: 6px 10px 28px 10px !important;
            }}

            .dv-tag {{
                font-size: 10px !important;
                padding: 2px 6px !important;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_resource(show_spinner=False)
def _get_brain() -> "DejaVuMemoryBrain":
    from memory_brain import DejaVuMemoryBrain

    return DejaVuMemoryBrain()


@st.cache_data(ttl=5, show_spinner=False)
def _cached_incidents(_brain_id: int) -> list[dict[str, Any]]:
    return _get_brain().load_local_incidents()


@st.cache_data(ttl=30, show_spinner=False)
def _cached_patterns(_brain_id: int, live_reflect: bool = False) -> list[dict[str, Any]]:
    brain = _get_brain()
    incidents = brain.load_local_incidents()
    if not incidents:
        return []
    if not live_reflect and hasattr(brain, "_fallback_patterns"):
        return brain._fallback_patterns(incidents)
    data = brain.reflect_patterns() or {}
    return data.get("patterns", [])


@st.cache_data(ttl=30, show_spinner=False)
def _cached_status(_brain_id: int) -> dict[str, Any]:
    return _get_brain().status_summary()


def _invalidate_memory_cache() -> None:
    _cached_incidents.clear()
    _cached_patterns.clear()
    _cached_status.clear()


def _add_error_to_hindsight(
    brain: DejaVuMemoryBrain,
    service: str,
    error_signature: str,
    root_cause: str,
    fix_summary: str,
    commands: str,
) -> tuple[bool, str]:
    """Save a new incident into Hindsight memory and local store, invalidating cache immediately."""
    clean_svc = (service or "AppService").strip()
    clean_err = error_signature.strip()
    clean_cause = (root_cause or "Observed crash signature verified by engineer.").strip()
    clean_fix = fix_summary.strip()
    cmd_list = [ln.strip() for ln in commands.splitlines() if ln.strip()]
    cmd_text = "\n".join(cmd_list) if cmd_list else "# Recorded without shell command"

    fn = getattr(brain, "retain_incident", None)
    if callable(fn):
        try:
            sig = inspect.signature(fn)
            kwargs: dict[str, Any] = {}
            if "service" in sig.parameters:
                kwargs["service"] = clean_svc
            if "error_signature" in sig.parameters:
                kwargs["error_signature"] = clean_err
            if "root_cause" in sig.parameters:
                kwargs["root_cause"] = clean_cause
            if "failed_fixes" in sig.parameters:
                kwargs["failed_fixes"] = []
            if "verified_fix_cmd" in sig.parameters:
                kwargs["verified_fix_cmd"] = cmd_text
            if "commands" in sig.parameters:
                kwargs["commands"] = cmd_list
            if "verified_fix_summary" in sig.parameters:
                kwargs["verified_fix_summary"] = clean_fix
            elif "fix_summary" in sig.parameters:
                kwargs["fix_summary"] = clean_fix
            if "source" in sig.parameters:
                kwargs["source"] = "manual"
            res = fn(**kwargs)
            _invalidate_memory_cache()
            inc_id = (res or {}).get("incident", {}).get("id", "")
            prefix = f"{inc_id} " if inc_id else ""
            return True, f"Saved {prefix}({clean_svc})."
        except Exception:
            pass

    synthetic_triage = {
        "detected_service": clean_svc,
        "error_signature": clean_err,
        "closest_match": {"incident_id": f"INC-{int(datetime.now(timezone.utc).timestamp()) % 10000}"},
        "recommended_fix": {
            "summary": clean_fix,
            "verification": clean_cause,
            "commands": cmd_list,
        },
    }
    brain.record_fix_feedback(clean_err, synthetic_triage, worked=True, notes=clean_cause)
    _invalidate_memory_cache()
    return True, f"Saved new error for {clean_svc}."


def _guess_service(log_text: str) -> str:
    if not log_text.strip():
        return "PaymentService"
    for name in ("PaymentService", "AuthWorker", "CheckoutAPI", "WebhookDispatcher", "SearchIndexer"):
        if re.sub(r"[^a-z0-9]", "", name.lower()) in re.sub(r"[^a-z0-9]", "", log_text.lower()):
            return name
    match = re.search(r"\[([a-zA-Z0-9_-]+?)(?:-[a-f0-9]{6,}|-\d+)?\]", log_text)
    return match.group(1) if match else "AppService"


def _log_activity(label: str, tag: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
    st.session_state.activity_log.insert(0, {"time": stamp, "label": label, "tag": tag})
    st.session_state.activity_log = st.session_state.activity_log[:6]


def _simulate_sandbox_run(command_text: str, service: str, crash_log: str, triage: dict[str, Any]) -> dict[str, Any]:
    lines = [ln.strip() for ln in command_text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    joined_lower = "\n".join(lines).lower()
    log_lower = crash_log.lower()

    fix = triage.get("recommended_fix", {})
    rec_cmds = fix.get("commands") or []
    if isinstance(rec_cmds, str):
        rec_cmds = [rec_cmds]
    rec_tokens = {
        tok
        for cmd in rec_cmds
        for tok in re.findall(r"[a-zA-Z0-9_=-]{4,}", cmd.lower())
        if tok not in {"kubectl", "deployment", "set", "env", "rollout", "restart", "config", "default"}
    }

    if "rollout restart" in joined_lower and "max_connections" not in joined_lower and "memory" not in joined_lower and "oom" not in joined_lower:
        return {
            "solved": False,
            "status_label": "UNRESOLVED — DEAD-END PATTERN",
            "metric_before": "active_connections=50/50 | 504 rate=38%",
            "metric_after": "active_connections=50/50 | 504 rate=41% (re-saturated in 14s)",
            "explanation": "Restarting pods alone did not clear capped connections. New pods hit the same limit immediately.",
            "stdout": "\n".join(
                [
                    *[f"$ {ln}\n  -> executed on [prod-ap-south-1]" for ln in lines],
                    f"[probe] checking {service} health endpoint...",
                    "[probe] ERROR: ConnectionError: Too many connections (active=50, max_connections=50)",
                    "[verdict] Incident NOT resolved — symptom recurred in 14s.",
                ]
            ),
        }

    if "proxy_read_timeout" in joined_lower or ("timeout" in joined_lower and "idle" not in joined_lower and "connect" not in joined_lower):
        return {
            "solved": False,
            "status_label": "UNRESOLVED — MASKED SYMPTOM",
            "metric_before": "p99_latency=15.1s | worker_queue=94%",
            "metric_after": "p99_latency=58.4s | worker_queue=100% (queued threads piled up)",
            "explanation": "Increasing upstream read timeout held worker threads open longer instead of fixing the root cause.",
            "stdout": "\n".join(
                [
                    *[f"$ {ln}\n  -> nginx reload complete" for ln in lines],
                    f"[probe] checking {service} upstream saturation...",
                    "[probe] WARN: Upstream queue depth exceeded threshold (98/100 blocked)",
                    "[verdict] Incident NOT resolved — latency degraded further.",
                ]
            ),
        }

    matched_tokens = [t for t in rec_tokens if t in joined_lower]
    domain_keywords = (
        "max_connections",
        "maxclients",
        "client kill",
        "idle_timeout",
        "memory",
        "limits",
        "oom",
        "pool",
        "index",
        "backoff",
        "jitter",
        "deadlock",
        "lock",
        "cache",
        "ttl",
        "gc",
        "heap",
    )
    has_domain_fix = any(k in joined_lower for k in domain_keywords)

    if matched_tokens or has_domain_fix:
        if "redis" in log_lower or "connection" in log_lower:
            m_before = "active_connections=50/50 | HTTP 504=38.2%"
            m_after = "active_connections=14/200 | HTTP 200=99.98%"
        elif "oom" in log_lower or "memory" in log_lower or "heap" in log_lower:
            m_before = "rss_memory=2048Mi/2048Mi (OOMKilled)"
            m_after = "rss_memory=1180Mi/4096Mi (Stable, 0 restarts)"
        else:
            m_before = "error_rate=29.4% | status=DEGRADED"
            m_after = "error_rate=0.02% | status=HEALTHY"

        return {
            "solved": True,
            "status_label": "SOLVED — HEALTH VERIFIED",
            "metric_before": m_before,
            "metric_after": m_after,
            "explanation": fix.get("verification") or "Target bottleneck cleared and health probes returned 200 OK.",
            "stdout": "\n".join(
                [
                    *[f"$ {ln}\n  -> exit code 0 (applied)" for ln in lines],
                    f"[probe] verifying {service} health...",
                    f"[telemetry] before: {m_before}",
                    f"[telemetry] after:  {m_after}",
                    "[verdict] Incident SOLVED — service stabilized.",
                ]
            ),
        }

    return {
        "solved": False,
        "status_label": "UNRESOLVED — NO EFFECT ON ROOT CAUSE",
        "metric_before": "status=DEGRADED | error_rate=31.0%",
        "metric_after": "status=DEGRADED | error_rate=30.8% (unchanged)",
        "explanation": "Command ran cleanly, but telemetry shows the underlying error signature is still firing.",
        "stdout": "\n".join(
            [
                *[f"$ {ln}\n  -> exit code 0" for ln in lines],
                f"[probe] re-checking {service} logs...",
                "[probe] ERROR: Original exception still occurring.",
                "[verdict] Incident NOT resolved — try the verified command above.",
            ]
        ),
    }


@st.cache_resource(show_spinner=False)
def _get_auth_service() -> "SupabaseAuthService":
    from auth_service import SupabaseAuthService

    return SupabaseAuthService()


@st.cache_data(ttl=60, show_spinner=False)
def _cached_auth_settings(_auth_id: int) -> dict[str, Any]:
    svc = _get_auth_service()
    if hasattr(svc, "get_auth_settings"):
        return svc.get_auth_settings()
    return {"reachable": True, "google_enabled": True, "github_enabled": True}


def _apply_authenticated_session(session_id: str, user: dict[str, Any], *, is_recovery: bool = False) -> None:
    st.session_state.dejavu_sid = session_id
    st.session_state.pending_set_cookie = session_id
    st.session_state.pending_clear_cookie = False
    st.session_state.just_logged_out = False
    st.session_state.authenticated = True
    st.session_state.recovery_mode = is_recovery
    st.session_state.user_id = str(user.get("user_id") or "")
    st.session_state.user_email = str(user.get("email") or "")
    st.session_state.user_name = str(user.get("display_name") or "Developer")
    st.session_state.user_initials = str(user.get("initials") or "DV")
    st.session_state.auth_provider = str(user.get("provider") or "email")
    st.session_state.user_avatar = str(user.get("avatar_url") or "")
    st.session_state.user_created_at = str(user.get("created_at") or "")
    st.session_state.auth_error = ""
    st.session_state.auth_info = ""
    st.session_state.auth_needs_verify_email = ""
    if not is_recovery and st.session_state.get("current_page") not in (*NAV_PAGES, "Add Error", "Profile"):
        st.session_state.current_page = "Check Error"


def _run_cookie_script(js_body: str) -> None:
    snippet = f"<script>{js_body}</script>"
    if hasattr(st, "iframe"):
        st.iframe(snippet, width=1, height=1)
    else:
        import streamlit.components.v1 as components

        components.html(snippet, width=1, height=1)


def _sync_browser_session_cookie(cookie_slot: Any = None) -> None:
    """Persist or clear ONLY the opaque random session ID cookie (never tokens or passwords)."""
    sid_to_set = st.session_state.get("pending_set_cookie")
    should_clear = st.session_state.get("pending_clear_cookie")
    if sid_to_set:
        safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "", str(sid_to_set))
        js = f"try{{window.parent.document.cookie='dejavu_sid={safe_sid}; path=/; max-age=604800; SameSite=Lax';}}catch(e){{}}"
        if cookie_slot is not None:
            with cookie_slot:
                _run_cookie_script(js)
        else:
            _run_cookie_script(js)
        st.session_state.pending_set_cookie = None
    elif should_clear:
        js = "try{window.parent.document.cookie='dejavu_sid=; path=/; max-age=0; SameSite=Lax';}catch(e){}"
        if cookie_slot is not None:
            with cookie_slot:
                _run_cookie_script(js)
        else:
            _run_cookie_script(js)
        st.session_state.pending_clear_cookie = False


def _handle_auth_callbacks(auth: "SupabaseAuthService") -> None:
    """Process OAuth PKCE (?code=...), email verify/recovery (?token_hash=...), and OAuth errors."""
    try:
        qp = st.query_params
    except Exception:
        return

    if not qp:
        return

    err = str(qp.get("error") or "")
    err_desc = str(qp.get("error_description") or "")
    token_hash = str(qp.get("token_hash") or "")
    cb_type = str(qp.get("type") or "")
    code = str(qp.get("code") or "")

    if err or err_desc:
        try:
            st.query_params.clear()
        except Exception:
            pass
        if err == "access_denied" or "cancel" in err_desc.lower():
            st.session_state.auth_error = "Sign-in was cancelled. You can choose an account and try again anytime."
        else:
            st.session_state.auth_error = err_desc or "Authentication failed. Please try again."
        return

    if token_hash and cb_type:
        try:
            st.query_params.clear()
        except Exception:
            pass
        res = auth.verify_token_hash(token_hash, cb_type)
        if res.ok and res.session_id and res.user:
            _apply_authenticated_session(res.session_id, res.user, is_recovery=res.is_recovery)
            if not res.is_recovery:
                st.session_state.flash_note = "Email verified. Welcome to DejaVu Log."
        else:
            st.session_state.auth_error = res.message or "Verification link is invalid or has expired."
        return

    if code:
        try:
            st.query_params.clear()
        except Exception:
            pass
        res = auth.exchange_pkce_code(code)
        if res.ok and res.session_id and res.user:
            _apply_authenticated_session(res.session_id, res.user, is_recovery=(cb_type == "recovery"))
            if cb_type != "recovery":
                st.session_state.current_page = "Check Error"
        else:
            st.session_state.auth_error = res.message or "Could not complete sign-in callback."


def _restore_authenticated_session(auth: "SupabaseAuthService") -> None:
    """Restore server-verified session across browser refreshes and tabs."""
    if st.session_state.get("authenticated") or st.session_state.get("just_logged_out"):
        return

    cookie_sid = ""
    try:
        raw_cookie = st.context.cookies.get("dejavu_sid", "")
        if isinstance(raw_cookie, str):
            cookie_sid = raw_cookie
    except Exception:
        cookie_sid = ""

    raw_state_sid = st.session_state.get("dejavu_sid")
    sid = (raw_state_sid if isinstance(raw_state_sid, str) else "") or cookie_sid
    if not sid:
        return

    res = auth.restore_session(str(sid))
    if res.ok and res.session_id and res.user:
        _apply_authenticated_session(res.session_id, res.user, is_recovery=bool(st.session_state.get("recovery_mode")))
    elif res.error_code in ("expired", "invalid_token", "not_found"):
        st.session_state.dejavu_sid = ""
        st.session_state.pending_clear_cookie = True
        if res.message:
            st.session_state.auth_error = res.message


def _init_state() -> None:
    st.session_state.setdefault("authenticated", False)
    st.session_state.setdefault("dejavu_sid", "")
    st.session_state.setdefault("pending_set_cookie", None)
    st.session_state.setdefault("pending_clear_cookie", False)
    st.session_state.setdefault("just_logged_out", False)
    st.session_state.setdefault("recovery_mode", False)
    st.session_state.setdefault("user_id", "")
    st.session_state.setdefault("user_email", "")
    st.session_state.setdefault("user_name", "")
    st.session_state.setdefault("user_initials", "DV")
    st.session_state.setdefault("user_avatar", "")
    st.session_state.setdefault("user_created_at", "")
    st.session_state.setdefault("auth_provider", "email")
    st.session_state.setdefault("auth_mode", "Sign In")
    st.session_state.setdefault("auth_prefill_email", "")
    st.session_state.setdefault("auth_error", "")
    st.session_state.setdefault("auth_info", "")
    st.session_state.setdefault("auth_needs_verify_email", "")
    st.session_state.setdefault("auth_busy", False)
    st.session_state.setdefault("auth_last_submit_ts", 0.0)
    st.session_state.setdefault("auth_last_submit_sig", "")
    st.session_state.setdefault("show_signin_pw", False)
    st.session_state.setdefault("show_signup_pw", False)
    st.session_state.setdefault("oauth_urls", {})
    st.session_state.setdefault("current_page", "Check Error")
    st.session_state.setdefault("prev_page", "Check Error")
    preset_keys = ["Custom Crash", *SAMPLE_CRASH_PRESETS.keys()]
    st.session_state.setdefault("selected_preset", preset_keys[1] if len(preset_keys) > 1 else preset_keys[0])
    st.session_state.setdefault(
        "active_crash_text",
        "" if st.session_state.selected_preset == "Custom Crash" else SAMPLE_CRASH_PRESETS.get(st.session_state.selected_preset, ""),
    )
    st.session_state.setdefault("active_service", _guess_service(st.session_state.active_crash_text))
    st.session_state.setdefault("triage_result", None)
    st.session_state.setdefault("active_sandbox_cmd", "")
    st.session_state.setdefault("sandbox_output", None)
    st.session_state.setdefault("feedback_state", "")
    st.session_state.setdefault("activity_log", [])
    st.session_state.setdefault("flash_note", "")
    st.session_state.setdefault("pending_clear_crash", False)
    st.session_state.setdefault("pending_sandbox_cmd", None)
    st.session_state.setdefault("theme_mode", "light")
    st.session_state.setdefault("check_warn", "")
    st.session_state.setdefault("sandbox_warn", "")
    st.session_state.setdefault("pending_op", "")
    st.session_state.setdefault("pending_op_data", {})


def _render_centered_loader() -> None:
    """Render a clean icon-only loading animation centered in the main page canvas."""
    st.markdown(
        '<div class="dv-page-loader"><div class="dv-ring" aria-label="Loading"></div></div>',
        unsafe_allow_html=True,
    )


def _queue_op(op_name: str, data: dict[str, Any] | None = None) -> None:
    st.session_state.pending_op = op_name
    st.session_state.pending_op_data = data or {}


def _on_select_preset(pname: str) -> None:
    st.session_state.selected_preset = pname
    st.session_state.crash_text = SAMPLE_CRASH_PRESETS[pname]
    st.session_state.active_crash_text = st.session_state.crash_text
    st.session_state.service_box = _guess_service(st.session_state.crash_text)
    st.session_state.active_service = st.session_state.service_box


def _on_clear_crash() -> None:
    st.session_state.pending_clear_crash = True
    st.session_state.triage_result = None
    st.session_state.sandbox_output = None
    st.session_state.check_warn = ""


def _on_queue_check() -> None:
    crash_txt = (st.session_state.get("crash_text") or st.session_state.get("active_crash_text", "")).strip()
    if not crash_txt:
        st.session_state.check_warn = "Paste an error log or choose one of the quick scenarios above."
        return
    st.session_state.check_warn = ""
    _queue_op("check")


def _on_queue_sandbox() -> None:
    cmd_txt = (st.session_state.get("sandbox_cmd_input") or st.session_state.get("active_sandbox_cmd", "")).strip()
    if not cmd_txt:
        st.session_state.sandbox_warn = "Paste a command first."
        return
    st.session_state.sandbox_warn = ""
    _queue_op("sandbox")


def _on_select_recent_account(acc_email: str) -> None:
    st.session_state.auth_prefill_email = acc_email
    st.session_state.auth_mode = "Sign In"
    st.session_state.auth_error = ""


def _on_switch_auth_mode(mode_name: str) -> None:
    st.session_state.auth_mode = mode_name
    st.session_state.auth_error = ""
    st.session_state.auth_info = ""


def _nav_to(page_name: str) -> None:
    cur = st.session_state.get("current_page", "Check Error")
    if page_name == "Add Error" and cur not in ("Add Error", "Profile"):
        st.session_state.prev_page = cur
    st.session_state.current_page = page_name


def _run_seed_samples(brain: DejaVuMemoryBrain) -> None:
    res = brain.seed_sample_incidents()
    _invalidate_memory_cache()
    st.session_state.flash_note = f"Loaded {res['total_samples']} sample past outages into memory."
    _log_activity(f"Seeded {res['total_samples']} cases", "SEED")


def _on_toggle_theme() -> None:
    st.session_state.theme_mode = "dark" if st.session_state.theme_mode == "light" else "light"


def _on_logout() -> None:
    """Terminate DejaVu Log server session without touching Google/GitHub browser sessions."""
    sid = st.session_state.get("dejavu_sid", "")
    if sid:
        _get_auth_service().logout(str(sid))
    saved_theme = st.session_state.get("theme_mode", "light")
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.session_state.theme_mode = saved_theme
    st.session_state.authenticated = False
    st.session_state.just_logged_out = True
    st.session_state.pending_clear_cookie = True
    st.session_state.auth_info = "You have been logged out of DejaVu Log."
    _init_state()


def _run_check_past_fixes(brain: DejaVuMemoryBrain) -> bool:
    crash_txt = (st.session_state.get("crash_text") or st.session_state.get("active_crash_text", "")).strip()
    svc_txt = (st.session_state.get("service_box") or st.session_state.get("active_service", "")).strip()
    if not crash_txt:
        st.session_state.check_warn = "Paste an error log or choose one of the quick scenarios above."
        return False
    st.session_state.check_warn = ""
    st.session_state.active_crash_text = crash_txt
    st.session_state.active_service = svc_txt
    query = f"[service={svc_txt}]\n{crash_txt}"
    res = brain.recall_and_triage(query)
    st.session_state.triage_result = res
    st.session_state.sandbox_output = None
    st.session_state.feedback_state = ""
    rec_cmds = res["triage"].get("recommended_fix", {}).get("commands") or []
    if isinstance(rec_cmds, str):
        rec_cmds = [rec_cmds]
    st.session_state.pending_sandbox_cmd = "\n".join(str(c) for c in rec_cmds)
    matched_id = res["triage"].get("closest_match", {}).get("incident_id") or "New"
    _log_activity(f"{svc_txt or 'Service'} -> {matched_id}", "RECALL")
    st.session_state.current_page = "Codebox"
    return True


def _on_test_dead_end() -> None:
    active_svc = st.session_state.get("active_service") or "payment-service"
    svc_slug = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", active_svc).lower()
    st.session_state.pending_sandbox_cmd = f"kubectl rollout restart deployment/{svc_slug}"


def _run_sandbox_verification(brain: DejaVuMemoryBrain) -> bool:
    cmd = (st.session_state.get("sandbox_cmd_input") or st.session_state.get("active_sandbox_cmd", "")).strip()
    if not cmd:
        st.session_state.sandbox_warn = "Paste a command first."
        return False
    st.session_state.sandbox_warn = ""
    st.session_state.active_sandbox_cmd = cmd
    out = st.session_state.get("triage_result") or {}
    triage = out.get("triage", {})
    fix = triage.get("recommended_fix", {})
    active_svc = st.session_state.get("active_service") or str(triage.get("detected_service") or "AppService")
    active_log = st.session_state.get("active_crash_text", "")
    result = _simulate_sandbox_run(
        command_text=cmd,
        service=active_svc,
        crash_log=active_log,
        triage=triage,
    )
    st.session_state.sandbox_output = result
    if result["solved"]:
        brain.record_fix_feedback(active_log, triage, worked=True)
        st.session_state.feedback_state = "SOLVED"
        _log_activity("Sandbox verified fix -> saved", "SOLVED")
    else:
        custom_triage = dict(triage)
        custom_triage["recommended_fix"] = {
            **fix,
            "summary": f"Sandbox failed: {cmd.splitlines()[0][:60]}",
        }
        brain.record_fix_feedback(active_log, custom_triage, worked=False)
        st.session_state.feedback_state = "UNRESOLVED"
        _log_activity("Sandbox caught failed fix -> logged", "FAILED")
    _invalidate_memory_cache()
    st.session_state.current_page = "Codebox"
    return True


def _render_sidebar(brain: DejaVuMemoryBrain) -> None:
    status = _cached_status(id(brain))
    bank_name = str(status.get("bank_id") or "dejavu")

    with st.sidebar:
        st.markdown(
            f"""
            <div style="display:flex;align-items:center;gap:10px;padding-bottom:10px;margin-bottom:10px;border-bottom:1px solid var(--sb-border);">
                <div style="width:30px;height:30px;border-radius:7px;background:var(--sb-active-bg);color:#FFFFFF;display:flex;align-items:center;justify-content:center;flex-shrink:0;">
                    {SVG["mark"]}
                </div>
                <div style="font-family:'Space Grotesk',sans-serif;font-size:15px;font-weight:700;line-height:1.15;color:var(--sb-ink);">DejaVu Log</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        for title in NAV_PAGES:
            active = st.session_state.current_page == title
            st.button(
                title,
                key=f"sb_{title}",
                type="primary" if active else "secondary",
                use_container_width=True,
                on_click=_nav_to,
                args=(title,),
            )

        st.markdown("<div style='height:6px;border-top:1px solid var(--sb-border);margin-top:6px;'></div>", unsafe_allow_html=True)

        st.button(
            "Load Sample Outages",
            key="sb_seed",
            type="secondary",
            use_container_width=True,
            on_click=_queue_op,
            args=("seed",),
        )

        st.button(
            "+  Add Error",
            key="sb_add_error",
            type="primary" if st.session_state.current_page == "Add Error" else "secondary",
            use_container_width=True,
            on_click=_nav_to,
            args=("Add Error",),
        )

        # Compact bottom-pinned ChatGPT-style profile & settings popover
        user_name = st.session_state.get("user_name") or "User"
        user_email = st.session_state.get("user_email") or ""
        short_name = user_name.split("@", 1)[0] if "@" in user_name else user_name
        user_initials = st.session_state.get("user_initials") or "DV"
        avatar_url = st.session_state.get("user_avatar") or ""
        avatar_html = (
            f'<img src="{html.escape(avatar_url)}" alt="avatar" style="width:28px;height:28px;border-radius:999px;object-fit:cover;flex-shrink:0;">'
            if avatar_url
            else f'<span class="dv-avatar">{html.escape(user_initials)}</span>'
        )
        st.markdown('<div class="dv-sb-bottom-anchor" style="border-top:1px solid var(--sb-border);padding-top:10px;"></div>', unsafe_allow_html=True)
        with st.popover(f"{user_initials} · {short_name}", use_container_width=True):
            st.markdown(
                f"""
                <div class="dv-pop-profile">
                    {avatar_html}
                    <div style="min-width:0;flex:1;">
                        <div style="font-size:13px;font-weight:600;line-height:1.2;">{html.escape(user_name)}</div>
                        <div style="font-size:11px;color:var(--ink-faint) !important;">{html.escape(user_email)} · Bank: {html.escape(bank_name)}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.button(
                "Profile",
                key="pop_profile_btn",
                use_container_width=True,
                on_click=_nav_to,
                args=("Profile",),
            )

            next_theme_label = (
                "Theme: Light  ›  Dark"
                if st.session_state.theme_mode == "light"
                else "Theme: Dark  ›  Light"
            )
            st.button(
                next_theme_label,
                key="pop_theme_btn",
                use_container_width=True,
                on_click=_on_toggle_theme,
            )

            st.markdown('<hr class="dv-pop-divider">', unsafe_allow_html=True)
            st.button(
                "Log out",
                key="pop_logout_btn",
                use_container_width=True,
                on_click=_queue_op,
                args=("auth_logout",),
            )


def _render_add_error_page(brain: DejaVuMemoryBrain) -> None:
    """Dedicated view for saving a new resolved outage."""
    _render_topbar("Add Error", "NEW CASE")
    return_page = st.session_state.get("prev_page") or "Check Error"
    if return_page not in NAV_PAGES:
        return_page = "Check Error"

    st.markdown(
        """
        <div class="dv-card" style="border-left:3px solid var(--btn-pri-bg);">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px;">
                <span class="dv-heading">Add New Error</span>
                <span class="dv-tag dv-tag-amber">NEW CASE</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.form("add_hindsight_error_form", clear_on_submit=True):
        f_svc = st.text_input("Service Name", value="PaymentService")
        f_err = st.text_area("Error Signature / Log", height=105, placeholder="Paste exception, stack trace, or failure signature...")
        f_cause = st.text_input("Root Cause", placeholder="e.g. Connection pool capped at 50")
        f_fix = st.text_input("Verified Fix Summary", placeholder="e.g. Increase pool cap to 200 and set idle timeout")
        f_cmds = st.text_area("Fix Commands (optional, one per line)", height=75, placeholder="kubectl set env deployment/payment-service ...")
        c1, c2 = st.columns([1.4, 1], gap="small")
        with c1:
            submitted = st.form_submit_button("Save Error", type="primary", use_container_width=True)
        with c2:
            cancelled = st.form_submit_button("Cancel", type="secondary", use_container_width=True)

        if submitted:
            if not f_err.strip() or not f_fix.strip():
                st.warning("Please enter both an error signature and a verified fix summary.")
            else:
                _queue_op(
                    "add_error",
                    {
                        "service": f_svc,
                        "error_signature": f_err,
                        "root_cause": f_cause,
                        "fix_summary": f_fix,
                        "commands": f_cmds,
                        "return_page": return_page,
                    },
                )
                st.rerun()
        if cancelled:
            st.session_state.current_page = return_page
            st.rerun()


def _render_topbar(title: str, badge: str) -> None:
    st.markdown(
        f"""
        <div class="dv-topbar">
            <h1 class="dv-display">{html.escape(title)}</h1>
            <span class="dv-tag dv-tag-amber">{html.escape(badge)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.session_state.get("flash_note"):
        st.success(st.session_state.flash_note)
        st.session_state.flash_note = ""


def _render_check_error(brain: DejaVuMemoryBrain) -> None:
    incidents = _cached_incidents(id(brain))

    if st.session_state.get("pending_clear_crash"):
        st.session_state.crash_text = ""
        st.session_state.active_crash_text = ""
        st.session_state.pending_clear_crash = False

    if "service_box" not in st.session_state:
        st.session_state.service_box = st.session_state.get("active_service", "PaymentService")
    if "crash_text" not in st.session_state:
        st.session_state.crash_text = st.session_state.get("active_crash_text", "")

    _render_topbar("Check Error", f"{len(incidents)} SAVED CASES")

    if not incidents:
        st.info("No past cases loaded yet. Click **Load Sample Outages** or **+ Add Error**.")

    preset_names = list(SAMPLE_CRASH_PRESETS.keys())
    if preset_names:
        st.markdown("<div class='dv-mono' style='font-size:11px;color:var(--ink-faint);margin:10px 0 6px 0;'>QUICK SCENARIOS</div>", unsafe_allow_html=True)
        p_cols = st.columns(min(len(preset_names), 5), gap="small")
        for idx, pname in enumerate(preset_names[:5]):
            short = pname.split("—", 1)[0].strip()
            is_selected = st.session_state.selected_preset == pname
            with p_cols[idx]:
                st.button(
                    short,
                    key=f"preset_btn_{idx}",
                    type="primary" if is_selected else "secondary",
                    use_container_width=True,
                    on_click=_on_select_preset,
                    args=(pname,),
                )

    st.markdown(
        f"""
        <div class="dv-card" style="padding:11px 13px;margin-top:8px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <div style="display:flex;align-items:center;gap:8px;">
                <span style="color:var(--ok-ink);display:inline-flex;">{SVG["search"]}</span>
                <span class="dv-heading">Crash Input</span>
            </div>
            <span class="dv-mono" style="font-size:11px;color:var(--ink-faint);">{len(st.session_state.crash_text)} chars</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.text_input("Service Name", key="service_box", placeholder="e.g. PaymentService")
    st.text_area(
        "Stack Trace or Error Log",
        key="crash_text",
        height=185,
        placeholder="Paste stack trace, exit code, or timeout error...",
    )
    st.session_state.active_service = st.session_state.service_box
    st.session_state.active_crash_text = st.session_state.crash_text

    b1, b2 = st.columns([1.6, 1], gap="small")
    with b1:
        st.button(
            "Check Past Fixes",
            key="check_past_fixes_btn",
            type="primary",
            use_container_width=True,
            on_click=_on_queue_check,
        )
    with b2:
        st.button(
            "Clear",
            key="clear_crash_btn",
            type="secondary",
            use_container_width=True,
            on_click=_on_clear_crash,
        )

    if st.session_state.get("check_warn"):
        st.warning(st.session_state.check_warn)
        st.session_state.check_warn = ""


def _render_codebox_page(brain: DejaVuMemoryBrain) -> None:
    if st.session_state.get("pending_sandbox_cmd") is not None:
        st.session_state.sandbox_cmd_input = st.session_state.pending_sandbox_cmd
        st.session_state.active_sandbox_cmd = st.session_state.pending_sandbox_cmd
        st.session_state.pending_sandbox_cmd = None
    elif "sandbox_cmd_input" not in st.session_state:
        st.session_state.sandbox_cmd_input = st.session_state.get("active_sandbox_cmd", "")

    _render_topbar("Codebox", "MATCH & SANDBOX")

    out = st.session_state.triage_result
    if not out:
        st.info("No incident checked yet. Go to **Check Error** and click **Check Past Fixes**.")
        st.button("Go to Check Error", type="primary", use_container_width=True, on_click=_nav_to, args=("Check Error",))
        return

    triage = out["triage"]
    closest = triage.get("closest_match", {})
    failed_list = triage.get("do_not_repeat", [])
    fix = triage.get("recommended_fix", {})
    inc_id = closest.get("incident_id")
    sim_pct = max(0, min(100, int(round(float(closest.get("similarity_score", 0.0) or 0.0) * 100))))
    active_svc = st.session_state.get("active_service") or str(triage.get("detected_service") or "PaymentService")

    match_label = f"MATCHED {inc_id} ({sim_pct}%)" if inc_id else "NEW SIGNATURE"
    st.markdown(
        f"""
        <div class="dv-card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                <span class="dv-tag dv-tag-amber">{html.escape(match_label)}</span>
                <span class="dv-tag">{html.escape(str(triage.get("detected_service") or active_svc))}</span>
            </div>
            <div style="font-size:13px;color:var(--ink);margin-top:8px;line-height:1.5;">
                {html.escape(str(closest.get("why_it_matches", "")))}
            </div>
            <div class="dv-bar-bg"><div class="dv-bar-fill" style="width:{sim_pct}%;"></div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if failed_list:
        bullets = "".join(
            f"<li style='margin:4px 0;'><b>{html.escape(str(x.get('action', '')))}</b> — {html.escape(str(x.get('why_it_failed', '')))}</li>"
            for x in failed_list
        )
        st.markdown(
            f"""
            <div class="dv-card-warn">
                <div style="display:flex;align-items:center;gap:6px;font-family:'IBM Plex Mono',monospace;font-size:11px;font-weight:600;margin-bottom:5px;">
                    {SVG["ban"]} <span>DO NOT REPEAT</span>
                </div>
                <ul style="margin:0;padding-left:16px;font-size:12.5px;line-height:1.45;">{bullets}</ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown(
        f"""
        <div class="dv-card-ok">
            <div style="display:flex;align-items:center;gap:6px;font-family:'IBM Plex Mono',monospace;font-size:11px;font-weight:600;margin-bottom:5px;">
                {SVG["check"]} <span>RECOMMENDED FIX</span>
            </div>
            <div style="font-size:13.5px;font-weight:600;margin-bottom:4px;">{html.escape(str(fix.get("summary", "")))}</div>
            <div style="font-size:12px;">Verify: {html.escape(str(fix.get("verification", "")))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    cmds = fix.get("commands") or []
    if isinstance(cmds, str):
        cmds = [cmds]
    if cmds:
        st.code("\n".join(str(c) for c in cmds), language="bash")

    st.markdown(
        f"""
        <div class="dv-card" style="padding:11px 13px;margin-top:8px;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
            <div style="display:flex;align-items:center;gap:7px;">
                <span style="color:var(--ok-ink);display:inline-flex;">{SVG["terminal"]}</span>
                <span class="dv-heading">Command Sandbox · {html.escape(active_svc)}</span>
            </div>
            <span class="dv-tag">{html.escape(str(fix.get("summary", ""))[:52])}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.text_area(
        "Paste or edit command to execute",
        key="sandbox_cmd_input",
        height=135,
        placeholder="Paste fix command here...",
    )
    st.session_state.active_sandbox_cmd = st.session_state.sandbox_cmd_input

    sb1, sb2, sb3 = st.columns([1.4, 1, 1], gap="small")
    with sb1:
        st.button(
            "Run & Verify in Sandbox",
            key="run_sandbox_btn",
            type="primary",
            use_container_width=True,
            on_click=_on_queue_sandbox,
        )
    with sb2:
        st.button(
            "Test Dead-End Restart",
            key="test_dead_end_btn",
            type="secondary",
            use_container_width=True,
            on_click=_on_test_dead_end,
        )
    with sb3:
        st.button(
            "Back to Check Error",
            key="codebox_back_btn",
            type="secondary",
            use_container_width=True,
            on_click=_nav_to,
            args=("Check Error",),
        )

    if st.session_state.get("sandbox_warn"):
        st.warning(st.session_state.sandbox_warn)
        st.session_state.sandbox_warn = ""

    sb_out = st.session_state.sandbox_output
    if sb_out:
        box_cls = "dv-card-ok" if sb_out["solved"] else "dv-card-warn"
        tag_cls = "dv-tag-ok" if sb_out["solved"] else "dv-tag-warn"
        st.markdown(
            f"""
            <div class="{box_cls}" style="margin-top:12px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:6px;">
                    <span class="dv-tag {tag_cls}">{html.escape(sb_out["status_label"])}</span>
                    <span class="dv-mono" style="font-size:11px;">MEMORY UPDATED</span>
                </div>
                <div style="font-size:12.5px;margin-bottom:4px;"><b>Telemetry:</b> {html.escape(sb_out["metric_before"])} &rarr; {html.escape(sb_out["metric_after"])}</div>
                <div style="font-size:12.5px;">{html.escape(sb_out["explanation"])}</div>
                <div class="dv-console">{html.escape(sb_out["stdout"])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _render_saved_incidents_page(brain: DejaVuMemoryBrain) -> None:
    b_id = id(brain)
    incidents = _cached_incidents(b_id)
    patterns = _cached_patterns(b_id)

    _render_topbar("Saved Incidents", f"{len(incidents)} INCIDENTS")

    q = st.text_input("Filter saved crashes", placeholder="Search service, error signature, or fix...")
    filtered = incidents
    if q.strip():
        needle = q.strip().lower()
        filtered = [
            i for i in incidents
            if needle in str(i.get("service", "")).lower()
            or needle in str(i.get("id", "")).lower()
            or needle in str(i.get("error_signature", "")).lower()
            or needle in str(i.get("verified_fix_summary", "")).lower()
        ]

    if filtered:
        for inc in filtered:
            st.markdown(
                f"""
                <div class="dv-card">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:4px;">
                        <span class="dv-heading">{html.escape(str(inc.get("service", "Service")))}</span>
                        <span class="dv-tag">{html.escape(str(inc.get("id", "INC")))}</span>
                    </div>
                    <div class="dv-mono" style="font-size:11.5px;margin-bottom:6px;color:var(--ink-soft);">{html.escape(str(inc.get("error_signature", "")))}</div>
                    <div style="font-size:12.5px;color:var(--ok-ink);"><b>Fix:</b> {html.escape(str(inc.get("verified_fix_summary", "")))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        st.info("No saved incidents match yet. Click **Load Sample Outages** or **+ Add Error**.")

    if patterns or incidents:
        p_hdr_l, p_hdr_r = st.columns([3.2, 1.3], vertical_alignment="center")
        with p_hdr_l:
            st.markdown("<div class='dv-mono' style='font-size:11px;color:var(--ink-faint);margin:14px 0 6px 0;'>SAVED PATTERNS</div>", unsafe_allow_html=True)
        with p_hdr_r:
            st.button(
                "↻  Reflect AI Patterns",
                key="reflect_live_btn",
                type="secondary",
                use_container_width=True,
                on_click=_queue_op,
                args=("reflect",),
            )
        for pat in patterns:
            st.markdown(
                f"""
                <div class="dv-card">
                    <div class="dv-heading" style="margin-bottom:4px;">{html.escape(str(pat.get("title", "")))}</div>
                    <div style="font-size:12px;"><b>Check:</b> {html.escape(str(pat.get("trigger_rule", "")))}</div>
                    <div style="font-size:12px;color:var(--warn-ink);"><b>Avoid:</b> {html.escape(str(pat.get("anti_pattern", "")))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_profile_page(brain: DejaVuMemoryBrain) -> None:
    status = _cached_status(id(brain))
    _render_topbar("Profile", st.session_state.theme_mode.upper())

    user_name = st.session_state.get("user_name") or "User"
    user_email = st.session_state.get("user_email") or "Not set"
    created_at = st.session_state.get("user_created_at") or "—"
    avatar_url = st.session_state.get("user_avatar") or ""
    avatar_block = (
        f'<img src="{html.escape(avatar_url)}" alt="avatar" style="width:46px;height:46px;border-radius:999px;object-fit:cover;border:1px solid var(--rule);">'
        if avatar_url
        else f'<span class="dv-avatar" style="width:46px;height:46px;font-size:16px;">{html.escape(st.session_state.get("user_initials") or "DV")}</span>'
    )

    st.markdown(
        f"""
        <div class="dv-card">
            <div style="display:flex;align-items:center;gap:14px;margin-bottom:12px;">
                {avatar_block}
                <div>
                    <div class="dv-heading">{html.escape(user_name)}</div>
                    <div class="dv-mono" style="font-size:12px;color:var(--ink-soft);">{html.escape(user_email)}</div>
                </div>
            </div>
            <div style="font-size:13px;line-height:1.8;">
                <div><b>Account Created:</b> <span class="dv-mono">{html.escape(created_at[:19].replace("T", " "))}</span></div>
                <div><b>Bank ID:</b> <span class="dv-mono">{html.escape(str(status.get("bank_id") or "dejavu"))}</span></div>
                <div><b>Theme Mode:</b> {html.escape(st.session_state.theme_mode.title())}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns(2, gap="small")
    with c1:
        st.button(
            "Toggle Light / Dark Mode",
            type="primary",
            use_container_width=True,
            on_click=_on_toggle_theme,
        )
    with c2:
        st.button(
            "Back to Check Error",
            type="secondary",
            use_container_width=True,
            on_click=_nav_to,
            args=("Check Error",),
        )


def _render_recovery_screen(auth: "SupabaseAuthService") -> None:
    """Set New Password screen shown after user clicks the Supabase password reset email link."""
    _inject_styles(st.session_state.get("theme_mode", "light"), show_sidebar=False)
    _, center, _ = st.columns([1, 1.3, 1])
    with center:
        st.markdown(
            f"""
            <div style="text-align:center;margin:28px 0 18px 0;">
                <div style="display:inline-flex;align-items:center;gap:8px;margin-bottom:8px;">
                    <span style="display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:7px;background:var(--btn-pri-bg);color:#FFFFFF;">{SVG["mark"]}</span>
                    <span style="font-family:'Space Grotesk',sans-serif;font-size:20px;font-weight:700;color:var(--ink);">DejaVu Log</span>
                </div>
                <div class="dv-display" style="margin-bottom:4px;">Set New Password</div>
                <div style="font-size:13px;color:var(--ink-soft);">Update password for {html.escape(st.session_state.get("user_email") or "your account")}.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        show_pw = st.checkbox("Show password", key="show_recovery_pw")
        pw_type = "default" if show_pw else "password"
        with st.form("recovery_update_form", clear_on_submit=False):
            new_pw = st.text_input("New Password", type=pw_type, placeholder="Min 8 chars, letter + number")
            confirm_pw = st.text_input("Confirm New Password", type=pw_type, placeholder="Re-enter new password")
            submitted = st.form_submit_button("Update Password", type="primary", use_container_width=True)

        if submitted:
            _queue_op("auth_update_pw", {"new_pw": new_pw, "confirm_pw": confirm_pw})
            st.rerun()

        if st.button("Cancel & Return to Login", type="secondary", use_container_width=True):
            _on_logout()
            st.rerun()


def _can_submit_auth(action_sig: str, cooldown_sec: float = 6.0) -> bool:
    """Prevent duplicate clicks or rapid rerun storms from hitting Supabase rate limits."""
    now = time.monotonic()
    last_ts = float(st.session_state.get("auth_last_submit_ts") or 0.0)
    last_sig = str(st.session_state.get("auth_last_submit_sig") or "")
    if last_sig == action_sig and (now - last_ts) < cooldown_sec:
        return False
    st.session_state.auth_last_submit_ts = now
    st.session_state.auth_last_submit_sig = action_sig
    return True


def _render_auth_screen(auth: "SupabaseAuthService") -> None:
    """Clean centered Supabase Email Authentication UI (Sign In, Create Account, Forgot Password)."""
    auth_meta: dict[str, Any] = {"reachable": auth.is_configured}
    if auth.is_configured:
        auth_meta = _cached_auth_settings(id(auth))

    _, center, _ = st.columns([1, 1.25, 1])

    with center:
        hdr_l, hdr_r = st.columns([3.2, 1.3], vertical_alignment="center")
        with hdr_l:
            st.markdown(
                f"<div style='display:flex;align-items:center;gap:10px;margin:12px 0 12px 0;'><span style='display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:8px;background:var(--btn-pri-bg);color:#FFFFFF;'>{SVG['mark']}</span><div><div class='dv-display' style='margin-bottom:2px;'>Sign in to DejaVu Log</div><div class='dv-mono' style='font-size:11px;color:var(--ink-faint);'>ENGINEER ACCESS</div></div></div>",
                unsafe_allow_html=True,
            )
        with hdr_r:
            st.button(
                "Light Mode" if st.session_state.get("theme_mode", "light") == "dark" else "Dark Mode",
                key="auth_theme_toggle",
                type="secondary",
                use_container_width=True,
                on_click=_on_toggle_theme,
            )

        if not auth.is_configured:
            st.warning(
                "Supabase Auth is not configured yet. Add `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` "
                "(or `SUPABASE_ANON_KEY`) inside `.env`, then restart Streamlit."
            )
        elif not auth_meta.get("reachable", True):
            st.warning(f"Supabase Auth connection check: {auth_meta.get('error', 'unreachable')}")

        if st.session_state.get("auth_error"):
            st.error(st.session_state.auth_error)
        if st.session_state.get("auth_info"):
            st.success(st.session_state.auth_info)

        # Remembered accounts (non-sensitive display hints only — never auto-logs in!)
        remembered = auth.list_remembered_accounts()
        if remembered:
            st.markdown(
                "<div class='dv-mono' style='font-size:11px;color:var(--ink-faint);margin-bottom:6px;'>RECENT ACCOUNTS</div>",
                unsafe_allow_html=True,
            )
            for idx, acc in enumerate(remembered[:3]):
                acc_email = str(acc.get("email") or "")
                acc_prov = str(acc.get("provider") or "email").title()
                st.button(
                    f"{acc_email}  ·  {acc_prov}",
                    key=f"recent_acc_{idx}",
                    type="secondary",
                    use_container_width=True,
                    on_click=_on_select_recent_account,
                    args=(acc_email,),
                )

        # Mode Switcher: Sign In | Create Account | Forgot Password
        m1, m2, m3 = st.columns(3, gap="small")
        for col, mode_name in [(m1, "Sign In"), (m2, "Create Account"), (m3, "Forgot Password")]:
            with col:
                is_active = st.session_state.auth_mode == mode_name
                st.button(
                    mode_name,
                    key=f"auth_tab_{mode_name}",
                    type="primary" if is_active else "secondary",
                    use_container_width=True,
                    disabled=st.session_state.auth_busy,
                    on_click=_on_switch_auth_mode,
                    args=(mode_name,),
                )

        mode = st.session_state.auth_mode

        if mode == "Sign In":
            show_pw = st.checkbox("Show password", key="show_signin_pw")
            with st.form("signin_form", clear_on_submit=False):
                email_in = st.text_input(
                    "Email Address",
                    value=st.session_state.get("auth_prefill_email", ""),
                    placeholder="Enter email",
                )
                pw_in = st.text_input(
                    "Password",
                    type="default" if show_pw else "password",
                    placeholder="Enter password",
                )
                submit_signin = st.form_submit_button(
                    "Signing in..." if st.session_state.auth_busy else "Sign In",
                    type="primary",
                    use_container_width=True,
                    disabled=st.session_state.auth_busy or not auth.is_configured,
                )

            if submit_signin and not st.session_state.auth_busy:
                sig = f"signin:{email_in.strip().lower()}:{hash(pw_in)}"
                if not _can_submit_auth(sig):
                    st.session_state.auth_error = "Please wait a moment before submitting again."
                    st.rerun()
                _queue_op("auth_signin", {"email": email_in, "password": pw_in})
                st.rerun()

            if st.session_state.get("auth_needs_verify_email"):
                target_email = str(st.session_state.auth_needs_verify_email)
                if st.button("Resend verification email", key="resend_verify_btn", type="secondary", use_container_width=True):
                    if not _can_submit_auth(f"resend:{target_email}", cooldown_sec=6.0):
                        st.session_state.auth_error = "Verification email was just requested. Please wait a few seconds."
                        st.rerun()
                    _queue_op("auth_resend", {"email": target_email})
                    st.rerun()

        elif mode == "Create Account":
            show_signup_pw = st.checkbox("Show passwords", key="show_signup_pw")
            pw_type = "default" if show_signup_pw else "password"
            with st.form("signup_form", clear_on_submit=False):
                name_in = st.text_input("Display Name", placeholder="Enter name")
                email_in = st.text_input("Email Address", placeholder="Enter email")
                pw_in = st.text_input("Password", type=pw_type, placeholder="Enter password")
                pw_confirm = st.text_input("Confirm Password", type=pw_type, placeholder="Re-enter password")
                submit_signup = st.form_submit_button(
                    "Create Account",
                    type="primary",
                    use_container_width=True,
                    disabled=st.session_state.auth_busy or not auth.is_configured,
                )

            if submit_signup and not st.session_state.auth_busy:
                sig = f"signup:{email_in.strip().lower()}"
                if not _can_submit_auth(sig):
                    st.session_state.auth_error = "Please wait a moment before creating another request."
                    st.rerun()
                _queue_op(
                    "auth_signup",
                    {"name": name_in, "email": email_in, "password": pw_in, "confirm": pw_confirm},
                )
                st.rerun()

        else:  # Forgot Password
            with st.form("forgot_pw_form", clear_on_submit=False):
                reset_email = st.text_input(
                    "Registered Email Address",
                    value=st.session_state.get("auth_prefill_email", ""),
                    placeholder="Enter email",
                )
                submit_reset = st.form_submit_button(
                    "Send Password Reset Link",
                    type="primary",
                    use_container_width=True,
                    disabled=st.session_state.auth_busy or not auth.is_configured,
                )

            if submit_reset and not st.session_state.auth_busy:
                sig = f"reset:{reset_email.strip().lower()}"
                if not _can_submit_auth(sig, cooldown_sec=5.0):
                    st.session_state.auth_error = "Reset link already requested. Please wait a few seconds."
                    st.rerun()
                _queue_op("auth_reset", {"email": reset_email})
                st.rerun()


def _render_active_page(brain: DejaVuMemoryBrain) -> None:
    page = st.session_state.current_page
    if page in ("Match", "Sandbox", "Result & Memory"):
        page = "Codebox"
        st.session_state.current_page = "Codebox"

    if page == "Check Error":
        _render_check_error(brain)
    elif page == "Codebox":
        _render_codebox_page(brain)
    elif page == "Saved Incidents":
        _render_saved_incidents_page(brain)
    elif page == "Add Error":
        _render_add_error_page(brain)
    elif page == "Profile":
        _render_profile_page(brain)
    else:
        _render_check_error(brain)


def _execute_pending_auth_op(auth: "SupabaseAuthService", pending_op: str, page_slot: Any, cookie_slot: Any = None) -> None:
    """Display centered loading animation in page_slot while running auth, then render smoothly."""
    with page_slot:
        _render_centered_loader()
    data = dict(st.session_state.get("pending_op_data") or {})
    st.session_state.pending_op = ""
    st.session_state.pending_op_data = {}
    st.session_state.auth_busy = True
    try:
        if pending_op == "auth_signin":
            email_in = str(data.get("email") or "")
            res = auth.sign_in_with_email(email_in, str(data.get("password") or ""))
            if res.ok and res.session_id and res.user:
                _apply_authenticated_session(res.session_id, res.user)
            else:
                st.session_state.auth_error = res.message
                st.session_state.auth_info = ""
                st.session_state.auth_needs_verify_email = email_in.strip() if res.needs_email_verification else ""
        elif pending_op == "auth_signup":
            email_in = str(data.get("email") or "")
            res = auth.sign_up_with_email(
                str(data.get("name") or ""),
                email_in,
                str(data.get("password") or ""),
                str(data.get("confirm") or ""),
            )
            if res.ok and res.session_id and res.user:
                _apply_authenticated_session(res.session_id, res.user)
            elif res.ok and res.needs_email_verification:
                st.session_state.auth_info = res.message
                st.session_state.auth_error = ""
                st.session_state.auth_prefill_email = email_in.strip().lower()
                st.session_state.auth_mode = "Sign In"
            else:
                st.session_state.auth_error = res.message
                st.session_state.auth_info = ""
        elif pending_op == "auth_resend":
            r_res = auth.resend_verification_email(str(data.get("email") or ""))
            if r_res.ok:
                st.session_state.auth_info = r_res.message
                st.session_state.auth_error = ""
            else:
                st.session_state.auth_error = r_res.message
        elif pending_op == "auth_reset":
            res = auth.request_password_reset(str(data.get("email") or ""))
            if res.ok:
                st.session_state.auth_info = res.message
                st.session_state.auth_error = ""
            else:
                st.session_state.auth_error = res.message
                st.session_state.auth_info = ""
        elif pending_op == "auth_update_pw":
            res = auth.update_password(
                st.session_state.get("dejavu_sid", ""),
                str(data.get("new_pw") or ""),
                str(data.get("confirm_pw") or ""),
            )
            if res.ok:
                st.session_state.recovery_mode = False
                st.session_state.flash_note = res.message
                st.session_state.current_page = "Check Error"
            else:
                st.session_state.auth_error = res.message
        elif pending_op == "auth_logout":
            _on_logout()
            _sync_browser_session_cookie(cookie_slot)
    finally:
        st.session_state.auth_busy = False

    if st.session_state.get("authenticated"):
        st.rerun()
    if pending_op == "auth_logout":
        st.rerun()
    with page_slot.container():
        _render_auth_screen(auth)


def _execute_pending_app_op(brain: DejaVuMemoryBrain, pending_op: str, page_slot: Any) -> None:
    """Show centered loading animation in main page_slot, run work, then swap smoothly to destination page."""
    with page_slot:
        _render_centered_loader()
    data = dict(st.session_state.get("pending_op_data") or {})
    st.session_state.pending_op = ""
    st.session_state.pending_op_data = {}
    if pending_op == "seed":
        _run_seed_samples(brain)
    elif pending_op == "check":
        _run_check_past_fixes(brain)
    elif pending_op == "sandbox":
        _run_sandbox_verification(brain)
    elif pending_op == "add_error":
        ok, msg = _add_error_to_hindsight(
            brain,
            str(data.get("service") or ""),
            str(data.get("error_signature") or ""),
            str(data.get("root_cause") or ""),
            str(data.get("fix_summary") or ""),
            str(data.get("commands") or ""),
        )
        if ok:
            st.session_state.flash_note = msg
            st.session_state.current_page = str(data.get("return_page") or "Check Error")
            _log_activity(f"Added {str(data.get('service') or 'Service').strip() or 'Service'} error", "MEMORY")
    elif pending_op == "reflect":
        _cached_patterns.clear()
        _cached_patterns(id(brain), live_reflect=True)

    with page_slot.container():
        _render_active_page(brain)


def main() -> None:
    _init_state()
    auth = _get_auth_service()

    _handle_auth_callbacks(auth)
    _restore_authenticated_session(auth)

    pending_op = str(st.session_state.get("pending_op") or "")
    show_sb = (
        bool(st.session_state.get("authenticated"))
        and not bool(st.session_state.get("recovery_mode"))
        and not pending_op.startswith("auth_")
    )
    _inject_styles(st.session_state.get("theme_mode", "light"), show_sidebar=show_sb)
    cookie_slot = st.empty()
    _sync_browser_session_cookie(cookie_slot)

    if pending_op.startswith("auth_"):
        page_slot = st.empty()
        _execute_pending_auth_op(auth, pending_op, page_slot, cookie_slot)
        return

    if st.session_state.get("recovery_mode") and st.session_state.get("authenticated"):
        _render_recovery_screen(auth)
        return

    if not st.session_state.get("authenticated"):
        _render_auth_screen(auth)
        return

    brain = _get_brain()
    _render_sidebar(brain)

    page_slot = st.empty()
    if pending_op:
        _execute_pending_app_op(brain, pending_op, page_slot)
        return

    with page_slot.container():
        _render_active_page(brain)


if __name__ == "__main__":
    main()
