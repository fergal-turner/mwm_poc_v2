"""Reusable Streamlit presentation elements for dashboard pages."""

from pathlib import Path

import streamlit as st
from matplotlib.colors import LinearSegmentedColormap

from theme import Colors, UI_THEMES, apply_ui_theme, select_ui_theme


def style_comparison_table(values, name):
    """Colour numeric text by its difference from the first (average) row."""
    colors = UI_THEMES[name]
    cmap = LinearSegmentedColormap.from_list(
        "mwm_comparison",
        [colors["table_negative"], colors["chart_text"], colors["table_positive"]],
        N=257,
    )
    numeric = values.select_dtypes("number")
    diffs = numeric.subtract(numeric.iloc[0])
    styler = values.style
    for column in numeric.columns:
        magnitudes = diffs[column].abs().dropna()
        if not magnitudes.empty and magnitudes.max() > 0:
            limit = magnitudes.max()
            styler = styler.text_gradient(
                cmap=cmap, subset=[column], gmap=diffs[column].fillna(0),
                vmin=-limit, vmax=limit,
            )
    return styler.format("{:.2f}", na_rep="nan")


def title_font(text, size=24):
    st.markdown(f'<p class="oswald" style="font-size:{size}px;">{text}</p>', unsafe_allow_html=True)

def flex_font(text, size=24, weight=400):
    st.markdown(f'<p style="font-size:{size}px;font-weight:{weight};">{text}</p>', unsafe_allow_html=True)


def sidebar_title(text, size=24):
    st.sidebar.markdown(f'<p class="oswald" style="font-size:{size}px;">{text}</p>', unsafe_allow_html=True)


def narrative_card(title, text, color=Colors.red, size=24):
    st.markdown(
        f"""
        <div class="mwm-narrative" style="border-left:6px solid {color};">
            <div style="font-family:Oswald;font-size:{size}px;">
                {title}
            </div>
            <div style="margin-top:5px;">
                {text}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def simple_divider(height):
    st.markdown(f"<div style='height:{height}px'></div>", unsafe_allow_html=True)


def section_divider(height):
    simple_divider(height)
    st.markdown(f"""
    <hr style="
        border: none;
        height: 1px;
        background-color: {Colors.grey_700};
        margin-top: 20px;
        margin-bottom: 20px;
    ">
    """, unsafe_allow_html=True)
    simple_divider(height)


def driver_card_header(name, description):
    st.markdown(
        f"""
        <div style="min-height:100px;">
            <p class="oswald" style="font-size:24px;margin-bottom:8px;">
                {name}
            </p>
            <p class="arial" style="font-size:16px;">
                {description}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_logo(ui_theme):
    name = "datahub_logo_white.png" if ui_theme == "Dark" else "datahub_logo.png"
    st.image(Path(__file__).parent / "pages" / name, width=500)


def render_user_sidebar():
    if "user" in st.session_state:
        with st.sidebar:
            st.caption(f"Signed in as {st.session_state['user'].email}")
            if st.button("🚪 Logout", use_container_width=True):
                st.session_state.clear()
                st.rerun()
