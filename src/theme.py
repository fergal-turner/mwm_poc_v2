"""Brand colours, ordinal palettes, and matplotlib theme for MwM reporting."""

from pathlib import Path

import matplotlib as mpl


# ========================================================================
# COLOURS
# ========================================================================

class Colors:
    dark_red = '#a61b14'
    red = '#da291c'
    medium_red = '#ed7b73'
    light_red = '#f9d3d0'

    dark_purple = '#7e5aa6'
    purple = '#ae90c3'
    medium_purple = '#cebcdb'
    light_purple = '#efe9f3'

    dark_yellow = '#c9a300'
    yellow = '#F2A900'
    medium_yellow = '#ffeca9'
    light_yellow = '#fff5d4'

    dark_blue = '#007f79'
    blue = '#009CA6'
    medium_blue = '#66CCC6'
    light_blue = '#CCEEEC'

    dark_green = '#2f8a63'
    green = '#45B383'
    medium_green = '#8dd3b5'
    light_green = '#d9f0e6'

    # Single official brand colours, no light/medium/dark variants
    orange = '#FC4C02'
    biscuit = '#E3E0D7'
    pink = '#F6B0BD'

    grey_1000 = '#222221'
    grey_900 = '#2B2B2B'
    grey_700 = '#666666'
    grey_500 = '#999999'
    grey_300 = '#D9D9D9'
    grey_200 = '#EEEEEE'
    grey_100 = '#F5F5F5'


# ========================================================================
# STREAMLIT THEMES
# ========================================================================

UI_THEMES = {
    "Light": {
        "chart_background": "rgba(250, 249, 245, 0.878)", "chart_text": '#222221',
        "chart_grid": "#D9D9D9", "table_negative": "#A50026", "table_positive": "#006837",
    },
    "Dark": {
        "chart_background": "#1A2744", "chart_text": "#F0F4F8",
        "chart_grid": "#3D4F66", "table_negative": Colors.medium_red,
        "table_positive": Colors.medium_green,
    },
}


def select_ui_theme():
    """Render the session-wide appearance selector and return its selection."""
    import streamlit as st

    if "mwm_appearance" not in st.session_state:
        st.session_state["mwm_appearance"] = st.session_state.get("mwm_ui_theme", "Light")

    def save_appearance():
        st.session_state["mwm_ui_theme"] = st.session_state["mwm_appearance"]

    return st.sidebar.radio(
        "Appearance", options=list(UI_THEMES), horizontal=True,
        key="mwm_appearance", on_change=save_appearance,
    )


def apply_ui_theme(name):
    """Apply the shared and selected Streamlit styles and return chart colours."""
    import streamlit as st

    chart_colors = UI_THEMES[name]
    styles_dir = Path(__file__).resolve().parent / "styles"
    styles = "\n".join(
        (styles_dir / filename).read_text(encoding="utf-8")
        for filename in ("shared.css", f"{name.lower()}.css")
    )
    st.markdown(
        f"<style>{styles}</style>"
        f"<style>:root {{ --mwm-biscuit: {Colors.biscuit}; "
        f"--mwm-grey100: {Colors.grey_100}; "
        f"--mwm-charcoal: {Colors.grey_1000}; }}</style>",
        unsafe_allow_html=True,
    )
    return chart_colors


# ========================================================================
# ORDINAL PALETTES
# ========================================================================

ordinal_3 = [Colors.red, Colors.grey_300, Colors.green]
ordinal_4 = [Colors.red, Colors.medium_red, Colors.medium_green, Colors.green]
ordinal_5 = [Colors.red, Colors.medium_red, Colors.grey_300, Colors.medium_green, Colors.green]
ordinal_6 = [Colors.red, Colors.medium_red, Colors.light_red, Colors.light_green, Colors.medium_green, Colors.green]
ordinal_7 = [Colors.red, Colors.medium_red, Colors.light_red, Colors.grey_300, Colors.light_green, Colors.medium_green, Colors.green]


def get_ordinal_colors(n):
    """Return the ordinal colour palette for *n* categories (3–7)."""
    palettes = {3: ordinal_3, 4: ordinal_4, 5: ordinal_5, 6: ordinal_6, 7: ordinal_7}
    return palettes.get(n)


# ========================================================================
# MATPLOTLIB THEME
# ========================================================================

def sc_theme():
    """Apply the Save the Children matplotlib rcParams theme."""
    mpl.rcParams['font.family'] = 'sans-serif'
    
    mpl.rcParams['font.sans-serif'] = ['Segoe UI', 'Arial']
    mpl.rcParams.update({
        "figure.facecolor":   Colors.grey_100,
        "axes.facecolor":     Colors.grey_200,
        "axes.edgecolor":     Colors.grey_500,
        "axes.labelcolor":    Colors.grey_1000,
        "xtick.color":        Colors.grey_1000,
        "ytick.color":        Colors.grey_1000,
        "text.color":         Colors.grey_1000,
        "axes.spines.top":    False,
        "axes.spines.right":  False,
        'ytick.major.size':   0,
        'xtick.major.size':   0,
        'xtick.minor.size':   0,
        'ytick.minor.size':   0,
        'axes.grid':          True,
        'grid.color':         Colors.grey_100,
        'grid.alpha':         1.0,
        'grid.linestyle':     '-',
        'grid.linewidth':     1.5,
        'savefig.bbox':       'tight',
        'savefig.dpi':        300,
        'savefig.pad_inches': 0.3,
        'axes.titlepad':      12,
    })
