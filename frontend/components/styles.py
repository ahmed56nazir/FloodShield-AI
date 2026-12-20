import streamlit as st

COLORS = {
    "navy": "#0B1F3A",
    "navy_mid": "#16325C",
    "navy_soft": "#1E3A5F",
    "teal": "#0D7377",
    "teal_hover": "#09585B",
    "teal_light": "#E6F4F4",
    "bg": "#F4F7FA",
    "surface": "#FFFFFF",
    "border": "#DCE4EE",
    "border_strong": "#CBD5E1",
    "text": "#0F172A",
    "text_body": "#334155",
    "muted": "#64748B",
    "red": "#B91C1C",
    "red_bg": "#FEF2F2",
    "red_border": "#FECACA",
    "amber": "#B45309",
    "amber_bg": "#FFFBEB",
    "amber_border": "#FDE68A",
    "green": "#15803D",
    "green_bg": "#F0FDF4",
    "green_border": "#BBF7D0",
    "slate_bg": "#F1F5F9",
}

SHIELD_SVG = (
    '<svg width="34" height="34" viewBox="0 0 36 36" fill="none" '
    'xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<path d="M18 3L5 8.5V17.5C5 25.1 10.6 31.8 18 33.5C25.4 31.8 31 25.1 31 17.5V8.5L18 3Z" '
    'fill="#0D7377" stroke="#E6F4F4" stroke-width="1.6"/>'
    '<path d="M11 19.5C12.8 18 14.5 18 16 19.5C17.5 21 19.2 21 21 19.5C22.5 18 23.8 18 25 19.5" '
    'stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"/>'
    '<path d="M12.5 14.5C14 13.3 15.3 13.3 16.5 14.5C17.7 15.7 19 15.7 20.5 14.5C21.7 13.3 22.7 13.3 23.5 14.5" '
    'stroke="#CCFBF1" stroke-width="1.8" stroke-linecap="round"/>'
    '</svg>'
)


def inject_global_styles() -> None:
    st.markdown(
        f"""
        <style>
        /* Typography & canvas */
        html, body, [class*="css"] {{
            font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
        }}
        .stApp {{
            background-color: {COLORS['bg']};
            color: {COLORS['text']};
        }}
        .block-container {{
            padding-top: 1.25rem;
            padding-bottom: 2.5rem;
            max-width: 1260px;
        }}

        /* Subtle chrome cleanup */
        #MainMenu {{ visibility: hidden; }}
        footer {{ visibility: hidden; }}
        header[data-testid="stHeader"] {{
            background: transparent;
        }}

        /* Top brand bar */
        .fs-brand-bar {{
            background-color: {COLORS['navy']};
            color: #FFFFFF;
            padding: 1rem 1.4rem;
            border-radius: 10px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 1rem;
            margin-bottom: 1.15rem;
            border-bottom: 3px solid {COLORS['teal']};
            box-shadow: 0 2px 6px rgba(11, 31, 58, 0.12);
        }}
        .fs-brand-left {{
            display: flex;
            align-items: center;
            gap: 0.85rem;
        }}
        .fs-brand-title {{
            font-size: 1.32rem;
            font-weight: 700;
            letter-spacing: -0.015em;
            margin: 0;
            color: #FFFFFF;
            line-height: 1.2;
        }}
        .fs-brand-subtitle {{
            font-size: 0.84rem;
            color: #CBD5E1;
            margin: 0.12rem 0 0 0;
        }}
        .fs-brand-badge {{
            background-color: rgba(13, 115, 119, 0.42);
            border: 1px solid #2CA6A4;
            color: #E6F4F4;
            font-size: 0.72rem;
            font-weight: 600;
            padding: 0.28rem 0.72rem;
            border-radius: 999px;
            letter-spacing: 0.05em;
            text-transform: uppercase;
            white-space: nowrap;
        }}

        /* Hero card (Public Home) */
        .fs-hero {{
            background-color: {COLORS['surface']};
            border: 1px solid {COLORS['border']};
            border-left: 5px solid {COLORS['teal']};
            border-radius: 10px;
            padding: 1.85rem 2.1rem;
            margin-bottom: 1.2rem;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }}
        .fs-hero-eyebrow {{
            font-size: 0.74rem;
            font-weight: 700;
            letter-spacing: 0.07em;
            text-transform: uppercase;
            color: {COLORS['teal']};
            margin: 0 0 0.45rem 0;
        }}
        .fs-hero h1 {{
            font-size: 1.82rem;
            font-weight: 700;
            color: {COLORS['navy']};
            margin: 0 0 0.55rem 0;
            line-height: 1.22;
            letter-spacing: -0.02em;
        }}
        .fs-hero p {{
            font-size: 0.97rem;
            color: {COLORS['text_body']};
            margin: 0;
            line-height: 1.62;
            max-width: 780px;
        }}

        /* Process step cards (Public Home) */
        .fs-step {{
            background-color: {COLORS['surface']};
            border: 1px solid {COLORS['border']};
            border-radius: 10px;
            padding: 1.05rem 1.2rem;
            height: 100%;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
        }}
        .fs-step-num {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 24px;
            height: 24px;
            border-radius: 999px;
            background-color: {COLORS['teal_light']};
            color: {COLORS['teal']};
            font-size: 0.78rem;
            font-weight: 700;
            margin-bottom: 0.45rem;
        }}
        .fs-step h4 {{
            font-size: 0.95rem;
            font-weight: 650;
            color: {COLORS['navy']};
            margin: 0 0 0.25rem 0;
        }}
        .fs-step p {{
            font-size: 0.85rem;
            color: {COLORS['muted']};
            margin: 0;
            line-height: 1.48;
        }}

        /* Standard elevated card */
        .fs-card {{
            background-color: {COLORS['surface']};
            border: 1px solid {COLORS['border']};
            border-radius: 10px;
            padding: 1.25rem 1.4rem;
            margin-bottom: 0.95rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
        }}
        .fs-card h3 {{
            font-size: 1.04rem;
            font-weight: 650;
            color: {COLORS['navy']};
            margin: 0 0 0.4rem 0;
        }}
        .fs-card p {{
            font-size: 0.9rem;
            color: {COLORS['text_body']};
            margin: 0;
            line-height: 1.52;
        }}

        /* Section heading helper */
        .fs-section-title {{
            font-size: 1.02rem;
            font-weight: 700;
            color: {COLORS['navy']};
            margin: 1.1rem 0 0.5rem 0;
            padding-bottom: 0.35rem;
            border-bottom: 1px solid {COLORS['border']};
            letter-spacing: -0.01em;
        }}

        /* KPI cards (Admin Operations Center) */
        .fs-kpi {{
            background-color: {COLORS['surface']};
            border: 1px solid {COLORS['border']};
            border-radius: 10px;
            padding: 0.95rem 1.1rem;
            border-top: 3px solid {COLORS['navy']};
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            height: 100%;
        }}
        .fs-kpi.critical {{ border-top-color: {COLORS['red']}; }}
        .fs-kpi.high {{ border-top-color: {COLORS['amber']}; }}
        .fs-kpi.teal {{ border-top-color: {COLORS['teal']}; }}
        .fs-kpi.green {{ border-top-color: {COLORS['green']}; }}
        .fs-kpi-label {{
            font-size: 0.72rem;
            font-weight: 700;
            color: {COLORS['muted']};
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }}
        .fs-kpi-value {{
            font-size: 1.72rem;
            font-weight: 700;
            color: {COLORS['navy']};
            line-height: 1.22;
            margin-top: 0.25rem;
            letter-spacing: -0.02em;
        }}
        .fs-kpi-sub {{
            font-size: 0.76rem;
            color: {COLORS['muted']};
            margin-top: 0.2rem;
        }}
        .fs-kpi.critical .fs-kpi-value {{ color: {COLORS['red']}; }}
        .fs-kpi.high .fs-kpi-value {{ color: {COLORS['amber']}; }}
        .fs-kpi.teal .fs-kpi-value {{ color: {COLORS['teal']}; }}
        .fs-kpi.green .fs-kpi-value {{ color: {COLORS['green']}; }}

        /* Alert & disclaimer panels */
        .fs-disclaimer {{
            background-color: {COLORS['amber_bg']};
            border: 1px solid {COLORS['amber_border']};
            border-left: 4px solid {COLORS['amber']};
            border-radius: 8px;
            padding: 0.85rem 1.1rem;
            font-size: 0.86rem;
            color: #78350F;
            margin-top: 0.9rem;
            line-height: 1.5;
        }}

        /* Receipt box */
        .fs-receipt {{
            background-color: {COLORS['surface']};
            border: 1px solid {COLORS['green_border']};
            border-top: 4px solid {COLORS['green']};
            border-radius: 10px;
            padding: 1.45rem 1.65rem;
            margin-bottom: 1rem;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05);
        }}

        /* Pill badges */
        .fs-pill {{
            display: inline-block;
            padding: 0.2rem 0.62rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            letter-spacing: 0.01em;
        }}
        .fs-pill-navy {{ background: #E2E8F0; color: {COLORS['navy']}; }}
        .fs-pill-teal {{ background: {COLORS['teal_light']}; color: {COLORS['teal']}; }}
        .fs-pill-green {{ background: {COLORS['green_bg']}; color: {COLORS['green']}; border: 1px solid {COLORS['green_border']}; }}
        .fs-pill-amber {{ background: {COLORS['amber_bg']}; color: {COLORS['amber']}; border: 1px solid {COLORS['amber_border']}; }}
        .fs-pill-red {{ background: {COLORS['red_bg']}; color: {COLORS['red']}; border: 1px solid {COLORS['red_border']}; }}

        /* Tabs polish */
        button[data-baseweb="tab"] {{
            font-weight: 600 !important;
            font-size: 0.88rem !important;
            padding-top: 0.5rem !important;
            padding-bottom: 0.55rem !important;
        }}
        button[data-baseweb="tab"][aria-selected="true"] {{
            color: {COLORS['teal']} !important;
            border-bottom-color: {COLORS['teal']} !important;
        }}

        /* Sidebar styling (Admin Operations Center) */
        section[data-testid="stSidebar"] {{
            background-color: {COLORS['navy']};
            border-right: 1px solid {COLORS['navy_soft']};
        }}
        section[data-testid="stSidebar"] * {{
            color: #F1F5F9;
        }}
        section[data-testid="stSidebar"] hr {{
            border-color: rgba(255, 255, 255, 0.14);
        }}
        section[data-testid="stSidebar"] .stButton > button {{
            background-color: rgba(255, 255, 255, 0.06);
            color: #E2E8F0;
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 8px;
            font-weight: 500;
            text-align: left;
            transition: background-color 0.15s ease, border-color 0.15s ease;
        }}
        section[data-testid="stSidebar"] .stButton > button:hover {{
            background-color: rgba(13, 115, 119, 0.5);
            border-color: #2CA6A4;
            color: #FFFFFF;
        }}
        section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
            background-color: {COLORS['teal']} !important;
            border-color: #2CA6A4 !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
        }}

        /* Global primary buttons */
        button[kind="primary"] {{
            background-color: {COLORS['teal']} !important;
            border-color: {COLORS['teal']} !important;
            font-weight: 600 !important;
            border-radius: 8px !important;
        }}
        button[kind="primary"]:hover {{
            background-color: {COLORS['teal_hover']} !important;
            border-color: {COLORS['teal_hover']} !important;
        }}
        button[kind="secondary"] {{
            border-radius: 8px !important;
            border-color: {COLORS['border_strong']} !important;
            font-weight: 500 !important;
        }}

        /* Inputs & containers */
        div[data-testid="stForm"] {{
            background-color: {COLORS['surface']};
            border: 1px solid {COLORS['border']};
            border-radius: 10px;
            padding: 1.25rem 1.35rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
        }}

        /* Footer */
        .fs-footer {{
            border-top: 1px solid {COLORS['border']};
            margin-top: 2rem;
            padding-top: 0.9rem;
            font-size: 0.8rem;
            color: {COLORS['muted']};
        }}

        /* Helpline banner (Public) */
        .fs-helpline {{
            background-color: {COLORS['navy']};
            color: #FFFFFF;
            border-radius: 10px;
            padding: 0.95rem 1.3rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 0.6rem;
            margin-top: 1rem;
        }}
        .fs-helpline strong {{
            color: #5EEAD4;
            font-size: 1.05rem;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_brand_bar(subtitle: str, badge_text: str) -> None:
    st.markdown(
        f"""
        <div class="fs-brand-bar">
            <div class="fs-brand-left">
                {SHIELD_SVG}
                <div>
                    <p class="fs-brand-title">FloodShield AI</p>
                    <p class="fs-brand-subtitle">{subtitle}</p>
                </div>
            </div>
            <span class="fs-brand-badge">{badge_text}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: int | str,
    tone: str = "default",
    subtext: str | None = None,
) -> None:
    css_class = f"fs-kpi {tone}" if tone != "default" else "fs-kpi"
    sub_html = f'<div class="fs-kpi-sub">{subtext}</div>' if subtext else ""
    st.markdown(
        f"""
        <div class="{css_class}">
            <div class="fs-kpi-label">{label}</div>
            <div class="fs-kpi-value">{value}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section_title(title: str) -> None:
    st.markdown(f'<div class="fs-section-title">{title}</div>', unsafe_allow_html=True)


def apply_chart_theme(fig, *, height: int = 310, title: str | None = None):
    layout_kwargs = dict(
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(family="Inter, Segoe UI, sans-serif", color=COLORS["text_body"], size=12),
        title_font=dict(color=COLORS["navy"], size=14),
        margin=dict(l=12, r=12, t=44 if title else 24, b=14),
        height=height,
        xaxis=dict(gridcolor="#EEF2F6", zerolinecolor="#E2E8F0"),
        yaxis=dict(gridcolor="#EEF2F6", zerolinecolor="#E2E8F0"),
    )
    if title is not None:
        layout_kwargs["title"] = title
    fig.update_layout(**layout_kwargs)
    return fig
