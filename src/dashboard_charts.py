"""Editable Plotly figures shared by dashboard pages."""

import streamlit as st

import plotly.graph_objects as go

from theme import Colors


def _layout(fig, colors, height):
    fig.update_layout(
        height=height, margin=dict(l=12, r=12, t=15, b=35),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=colors["chart_text"]), showlegend=False,
    )
    fig.update_xaxes(showgrid=False, color=colors["chart_text"])
    fig.update_yaxes(gridcolor=colors["chart_grid"], color=colors["chart_text"], zeroline=False)
    return fig


def outcome_trend(series, colors):
    fig = go.Figure(go.Scatter(
        x=series["month"], y=series["value"], customdata=series["count"],
        mode="lines+markers", connectgaps=False,
        line=dict(color=Colors.green, width=3), marker=dict(size=8),
        hovertemplate="%{x|%b %Y}<br>Mean: %{y:.2f}<br>Records: %{customdata:.0f}<extra></extra>",
    ))
    return _layout(fig, colors, 280)

def score_card(title, score):
    colors = {
        "high": Colors.dark_green,
        "medium": Colors.orange,
        "low": Colors.dark_red
    }

    level = (
        "high" if score == "On Track"
        else "medium" if score == "Partially On Track"
        else "low"
    )

    st.markdown(
        f"""
        <div style="
            padding:1rem;
            border-radius:0.5rem;
            border-left: 6px solid {colors[level]};
        ">
            <h4>{title}</h4>
            <h2>{score}</h2>
        </div>
        """,
        unsafe_allow_html=True
    )

def disaggregation_bars(groups, colors):
    fig = go.Figure(go.Bar(
        y=groups["group"].str.replace("_", " ").str.title() + " (n=" + groups["count"].astype(str) + ")",
        x=groups["value"], orientation="h", marker_color=Colors.blue,
        texttemplate="%{x:.2f}", textposition="inside", insidetextanchor="end",
        textfont=dict(color=Colors.grey_1000),
        hovertemplate="%{y}<br>Mean: %{x:.2f}<extra></extra>",
    ))
    _layout(fig, colors, max(180, 80 + 35 * len(groups)))
    fig.update_xaxes(showgrid=True, gridcolor=colors["chart_grid"], zeroline=False)
    fig.update_yaxes(showgrid=False, autorange="reversed", automargin=True)
    return fig

def disaggregation_lollipops(groups, colors):
    fig = go.Figure()

    labels = (
        groups["group"].str.replace("_", " ").str.title()
        + " (n=" + groups["count"].astype(str) + ")"
    )

    for y, x in zip(labels, groups["value"]):
        fig.add_shape(
            type="line",
            x0=0,
            x1=x,
            y0=y,
            y1=y,
            line=dict(color=Colors.grey_300, width=7),
            layer="below"
        )

    fig.add_trace(
        go.Scatter(
            y=labels,
            x=groups["value"],
            mode="markers+text",
            marker=dict(color=Colors.blue, size=18),
            text=[f"{v:.2f}" for v in groups["value"]],
            textposition="middle right",
            hovertemplate="%{y}<br>Mean: %{x:.2f}<extra></extra>",
        )
    )

    if groups["value"].max() <1:
        fig.update_xaxes(range=[0, 1])
    else:
            fig.update_xaxes(range=[0, groups["value"].max() * 1.3])

    _layout(fig, colors, max(180, 80 + 35 * len(groups)))
    fig.update_xaxes(showgrid=True, gridcolor=colors["chart_grid"], zeroline=True)
    fig.update_yaxes(showgrid=False, autorange="reversed", automargin=True)

    return fig

def disaggregation_boxplot(observations, colors):
    fig = go.Figure()

    for group, subset in observations.groupby("group", sort=True):
        mean = subset["value"].mean()
        median = subset["value"].median()
        n = len(subset)
        label = (
            f"{group.replace('_', ' ').title()} "
            f"(n={n})"
        )
        fig.add_trace(
            go.Box(
                x=subset["value"],
                y=[label] * len(subset),
                orientation="h",
                line_color=Colors.blue,
                fillcolor=Colors.blue,
                opacity=0.6,
                boxpoints=False,
                customdata=[[mean, n]] * len(subset),
                # hoverinfo="skip"
            )
        )

        # fig.add_trace(
        #     go.Scatter(
        #         x=[mean],
        #         y=[label],
        #         mode="markers",
        #         marker=dict(size=10, opacity=0.5, color=Colors.grey_100),
        #         hovertemplate=(
        #             f"<b>{group}</b><br>"
        #             f"Mean: {mean:.2f}<br>"
        #             f"Median: {median:.2f}<br>"
        #             f"N: {n}"
        #             "<extra></extra>"
        #         ),
        #     )
        # )

    _layout(fig, colors, max(180, 80 + 35 * observations["group"].nunique()))
    fig.update_xaxes(showgrid=True, gridcolor=colors["chart_grid"], zeroline=False)
    fig.update_yaxes(showgrid=False, autorange="reversed", automargin=True)

    return fig

def disaggregation_violins(observations, colors):
    fig = go.Figure()

    for group, subset in observations.groupby("group", sort=True):
        mean = subset["value"].mean()
        median = subset["value"].median()
        n = len(subset)
        label = (
            f"{group.replace('_', ' ').title()} "
            f"(n={n})"
        )
        fig.add_trace(
            go.Violin(
                x=subset["value"],
                y=[label] * len(subset),
                orientation="h",
                side="both",
                line_color=Colors.blue,
                fillcolor=Colors.blue,
                opacity=0.6,
                meanline_visible=True,
                box_visible=True,
                points=False,
                jitter=0.3,
                customdata=[[mean, n]] * len(subset),
                hoverinfo="skip"
            )
        )

        fig.add_trace(
            go.Scatter(
                x=[mean],
                y=[label],
                mode="markers",
                marker=dict(size=10, opacity=0.5, color=Colors.grey_100),
                hovertemplate=(
                    f"<b>{group}</b><br>"
                    f"Mean: {mean:.2f}<br>"
                    f"Median: {median:.2f}<br>"
                    f"N: {n}"
                    "<extra></extra>"
                ),
            )
        )

    _layout(fig, colors, max(180, 80 + 35 * observations["group"].nunique()))
    fig.update_xaxes(showgrid=True, gridcolor=colors["chart_grid"], zeroline=False)
    fig.update_yaxes(showgrid=False, autorange="reversed", automargin=True)

    return fig

def plotly_dotplot(
    driver_df,
    school,
    chart_colors,
    qual_benchmark=None,
    quant_benchmark=None,
    qual_label=None,
    quant_label=None,
):

    fig = go.Figure()

    if school == "All Schools":
        colours = [
            Colors.red if sid == "average" else Colors.green
            for sid in driver_df["school_id"]
        ]

    else:
        colours = [
            Colors.dark_green if sid == school else Colors.medium_green
            for sid in driver_df["school_id"]
        ]

    if qual_benchmark is not None:
        fig.add_hline(
            y=qual_benchmark,
            line_color=Colors.grey_700,
            line_width=1,
            layer="below"
        )

    if quant_benchmark is not None:
        fig.add_vline(
            x=quant_benchmark,
            line_color=Colors.grey_700,
            line_width=1,
            layer="below"
        )

    fig.add_trace(
        go.Scatter(
            x=driver_df["implementation_quantity"],
            y=driver_df["implementation_quality"],
            mode="markers",
            marker=dict(
                color=colours,
                size=16,
                opacity=[1 if sid == school or sid == "average" else 0.4 for sid in driver_df["school_id"]]
            ),
            text=driver_df["school_id"],
            hovertemplate=(
                "School: %{text}<br>"
                "Quantity: %{x:.2f}<br>"
                "Quality: %{y:.2f}"
                "<extra></extra>"
            ),
        )
    )

    fig.update_xaxes(
        title=quant_label or "Implementation Quantity",
        range=[0, quant_benchmark * 2.2 if quant_benchmark else None],
        showline=True,
        zeroline=False,
        tickfont_color=chart_colors["chart_text"],
        title_font_color=chart_colors["chart_text"],
        gridcolor=chart_colors["chart_grid"],
        griddash="dot",
    )

    fig.update_yaxes(
        title=qual_label or "Implementation Quality",
        range=[0, qual_benchmark * 2.2 if qual_benchmark else None],
        showline=True,
        zeroline=False,
        tickfont_color=chart_colors["chart_text"],
        title_font_color=chart_colors["chart_text"],
        gridcolor=chart_colors["chart_grid"],
        griddash="dot",
    )

    fig.update_layout(
        height=350,
        width=700,
        margin=dict(l=20, r=20, t=20, b=20),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=chart_colors["chart_text"]),
        showlegend=False,
    )

    return fig


def plot_cio_quadrants(cio_table, context, chart_colors):

    import numpy as np
    import pandas as pd
    import plotly.express as px

    cio_table_lowlow = cio_table[(cio_table["implementation_quality"] =="Low") & (cio_table["implementation_quantity"] == "Low")]
    cio_table_lowhigh = cio_table[(cio_table["implementation_quality"] =="Low") & (cio_table["implementation_quantity"] == "High")]
    cio_table_highlow = cio_table[(cio_table["implementation_quality"] =="High") & (cio_table["implementation_quantity"] == "Low")]
    cio_table_highhigh = cio_table[(cio_table["implementation_quality"] =="High") & (cio_table["implementation_quantity"] == "High")]

    cio_table_highlow["cio_diff"] = cio_table_highlow.apply(lambda row: row["outcome"] - cio_table_highlow[cio_table_highlow["context"] == "None"]["outcome"].mean(), axis=1)
    cio_table_highhigh["cio_diff"] = cio_table_highhigh.apply(lambda row: row["outcome"] - cio_table_highhigh[cio_table_highhigh["context"] == "None"]["outcome"].mean(), axis=1)
    cio_table_lowlow["cio_diff"] = cio_table_lowlow.apply(lambda row: row["outcome"] - cio_table_lowlow[cio_table_lowlow["context"] == "None"]["outcome"].mean(), axis=1)
    cio_table_lowhigh["cio_diff"] = cio_table_lowhigh.apply(lambda row: row["outcome"] - cio_table_lowhigh[cio_table_lowhigh["context"] == "None"]["outcome"].mean(), axis=1)

    df = pd.concat([cio_table_lowlow, cio_table_lowhigh, cio_table_highlow, cio_table_highhigh])

    df = df[df["context"] == context].copy()

    quadrants = {
        ("Low", "High"): (-1, 1),
        ("High", "High"): (1, 1),
        ("Low", "Low"): (-1, -1),
        ("High", "Low"): (1, -1),
    }

    max_schools = cio_table["schools"].max()

    fig = go.Figure()

    # Baseline boxes

    if context != "None":

        df_none = cio_table[cio_table["context"] == "None"]

        none_min = df_none["outcome"].min()
        none_max = df_none["outcome"].max()
        
        custom_scale = [
            [0.0, Colors.medium_red],
            [0.5, Colors.light_red],
            [0.75, Colors.light_green],
            [1.0, Colors.green],
        ]

        for _, baseline_row in df_none.iterrows():

            quality = baseline_row["implementation_quality"]
            frequency = baseline_row["implementation_quantity"]

            none_outcome = baseline_row["outcome"]

            none_scaled = 0.5 if none_max == none_min else (
            (none_outcome - none_min) / (none_max - none_min)
            )

            color = px.colors.sample_colorscale(custom_scale, [none_scaled])[0]

            x_dir, y_dir = quadrants[(quality, frequency)]

            side = np.sqrt(baseline_row["schools"] / max_schools) * 0.9

            x0 = -side if x_dir < 0 else 0
            x1 = 0 if x_dir < 0 else side

            y0 = -side if y_dir < 0 else 0
            y1 = 0 if y_dir < 0 else side

            fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1,
                          fillcolor="rgba(0,0,0,0)",
                          line=dict(color=color, width=3),
                          layer="below",
                          )

    custom_scale = [
        [0.0, Colors.medium_red],
        [0.5, Colors.light_red],
        [0.75, Colors.light_green],
        [1.0, Colors.green],
    ]

    for _, row in df.iterrows():

        quality = row["implementation_quality"]
        frequency = row["implementation_quantity"]

        x_dir, y_dir = quadrants[(quality, frequency)]

        side = np.sqrt(row["schools"] / max_schools) * 0.9

        if context == "None":
            outcome = row["outcome"]
            outcome_min = df["outcome"].min()
            outcome_max = df["outcome"].max()
        else:
            outcome = row["cio_diff"]
            outcome_min = df["cio_diff"].min()
            outcome_max = df["cio_diff"].max()

        outcome_scaled = 0.5 if outcome_max == outcome_min else (
            (outcome - outcome_min) / (outcome_max - outcome_min)
        )

        color = px.colors.sample_colorscale(custom_scale, [outcome_scaled])[0]

        x0 = -side if x_dir < 0 else 0
        x1 = 0 if x_dir < 0 else side

        y0 = -side if y_dir < 0 else 0
        y1 = 0 if y_dir < 0 else side

        fig.add_shape(type="rect", x0=x0, x1=x1, y0=y0, y1=y1,
                      fillcolor=color, line_width=0, layer="below")

        width = abs(x1 - x0)
        height = abs(y1 - y0)

        if min(width, height) < 0.35:

            text_x = x1 + 0.05 if x_dir > 0 else x0 - 0.05
            text_y = (y0 + y1) / 2
            xanchor = "left" if x_dir > 0 else "right"

            fig.add_annotation(
                x=text_x, y=text_y,
                text=f"<b>{row['schools']}</b><br>schools<br>{outcome:.02f}",
                showarrow=True, arrowhead=0, ax=0, ay=0,
                xanchor=xanchor, yanchor="middle",
                align="left",
                font=dict(size=12, color=chart_colors["chart_text"])
            )

        else:

            fig.add_annotation(
                x=(x0 + x1) / 2, y=(y0 + y1) / 2,
                text=f"<b>{row['schools']}</b><br>schools<br>{outcome:.02f}",
                showarrow=False,
                xanchor="center", yanchor="middle",
                align="center",
                font=dict(size=12, color="black")
            )

    fig.add_shape(type="line", x0=-1.1, x1=1.1, y0=0, y1=0,
                  line=dict(color=Colors.grey_700, width=1), layer="above")

    fig.add_shape(type="line", x0=0, x1=0, y0=-1.1, y1=1.1,
                  line=dict(color=Colors.grey_700, width=1), layer="above")

    fig.add_annotation(x=-1.05, y=1.05, text="Low quality<br>High frequency", showarrow=False, align="left")

    fig.add_annotation(x=1.05, y=1.05, text="High quality<br>High frequency", showarrow=False, align="right")

    fig.add_annotation(x=-1.05, y=-1.05, text="Low quality<br>Low frequency", showarrow=False, align="left")

    fig.add_annotation(x=1.05, y=-1.05, text="High quality<br>Low frequency", showarrow=False, align="right")

    fig.update_layout(showlegend=False,
                      paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(color=chart_colors["chart_text"]),
                      margin=dict(l=20, r=20, t=20, b=20), height=450, width=450)

    fig.update_xaxes(visible=False, range=[-1.15, 1.15], fixedrange=True)

    fig.update_yaxes(visible=False, range=[-1.15, 1.15], scaleanchor="x", fixedrange=True)

    return fig


def plot_cio_dotplot(cio_table, context):
    import matplotlib.pyplot as plt
    import seaborn as sns

    fig, ax = plt.subplots(figsize=(6, 3), dpi=120)
    df = cio_table[cio_table['context'] == context].copy()
    
    df["x"] = df["implementation_quantity"].map({"Low": 0, "High": 1})
    df["y"] = df["implementation_quality"].map({"Low": 0, "High": 1})


    sns.scatterplot(
        data=df,
        x="x",
        y="y",
        hue="outcome",
        size="schools",
        palette="RdYlGn",
        sizes=(1000, 2000),
        linewidth=0,
        legend="brief",
        zorder=3
    )
    
    ax.set_xticks([])
    ax.set_yticks([])


    ax.text(-0.48, -0.47, 'Low quality, \nLow frequency', fontsize=8, va='bottom', color=Colors.grey_900)
    ax.text(-0.48, 1.47, 'Low quality, \nHigh frequency', fontsize=8, va='top', color=Colors.grey_900)
    ax.text(1.48, 1.47, 'High quality, \nHigh frequency', fontsize=8, ha='right', va='top', color=Colors.grey_900)
    ax.text(1.48, -0.48, 'High quality, \nLow frequency', fontsize=8, ha='right', va='bottom', color=Colors.grey_900)

    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(-0.5, 1.5)

    ax.axvline(0.5, color=Colors.grey_700, linewidth=1)
    ax.axhline(0.5, color=Colors.grey_700, linewidth=1)

    ax.grid(True, alpha=0.3)
    # ax.set_facecolor('whitesmoke')
    
    ax.set_xlabel("")
    ax.legend().set_visible(False)
    ax.set_xticklabels("", fontname='Arial', fontsize=10, fontweight='bold')
    ax.set_yticklabels("", rotation=0, fontname='Arial', fontsize=10, fontweight='bold')
    ax.set_ylabel("")
    ax.grid(False)
    ax.spines[["top", "right", "left", "bottom"]].set_visible(False)

    return fig, ax


def plot_cio_heatmap(cio_table, context):
    import matplotlib.pyplot as plt
    import seaborn as sns
    from matplotlib.colors import LinearSegmentedColormap

    fig, ax = plt.subplots(figsize=(8, 2), dpi=120)

    cmap = LinearSegmentedColormap.from_list(
        "mwm",
        [Colors.grey_500, Colors.light_green, Colors.green]
    )

    overall_avg = cio_table["outcome"].mean()
    table = cio_table[cio_table['context'] == context]
    table = table[['implementation_quality', 'implementation_quantity', 'outcome']]

    heatmap_data = table.pivot(
        index="implementation_quantity",
        columns="implementation_quality",
        values="outcome"
    )

    heatmap_data = heatmap_data.reindex(
        index=["High", "Low"],
        columns=["Low", "High"]
    )

    sns.heatmap(
        heatmap_data,
        annot=True,
        annot_kws={"size": 10, "weight": "bold"},
        linewidths=1,
        linecolor=Colors.grey_200,
        fmt=".2f",
        cmap=cmap,
        center=overall_avg,
        cbar=False,
        ax=ax
    )

    ax.set_xlabel("")
    ax.set_xticklabels(["Low \nQuality", "High \nQuality"], fontname='Arial', fontsize=10, fontweight='bold')
    ax.set_yticklabels(["Low \nFrequency", "High \nFrequency"], rotation=0, fontname='Arial', fontsize=10, fontweight='bold')
    ax.set_ylabel("")
    ax.grid(False)

    return fig, ax


def benchmark_bar(value, benchmark=2.5, title="Quality"):

    import matplotlib.pyplot as plt

    fig = go.Figure()

    # scale line
    fig.add_shape(
        type="line",
        x0=0, x1=4,
        y0=0, y1=0,
        line=dict(color="lightgrey", width=8)
    )

    # benchmark marker
    fig.add_shape(
        type="line",
        x0=benchmark, x1=benchmark,
        y0=-0.3, y1=0.3,
        line=dict(color="red", width=3)
    )

    # value dot
    fig.add_trace(
        go.Scatter(
            x=[value],
            y=[0],
            mode="markers+text",
            text=[f"{value:.2f}"],
            textposition="top center",
            marker=dict(size=18, color="green")
        )
    )

    fig.update_layout(
        title=title,
        height=100,
        margin=dict(l=20, r=20, t=40, b=20),
        xaxis=dict(range=[0, 4]),
        yaxis=dict(visible=False),
        showlegend=False
    )

    plt.rcParams["figure.dpi"] = 200

    return fig
