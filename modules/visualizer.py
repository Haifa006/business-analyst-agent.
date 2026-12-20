"""Publication-ready matplotlib chart generation for business reports."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import matplotlib

matplotlib.use("Agg")  # Headless rendering for Windows/CLI execution

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

from .loader import SchemaMapping


# Cohesive corporate palette
PALETTE = {
    "navy": "#1E3A5F",
    "teal": "#2A9D8F",
    "amber": "#E9C46A",
    "coral": "#E76F51",
    "slate": "#64748B",
    "light_blue": "#5B8FB9",
    "bg_grid": "#E2E8F0",
    "dark_text": "#0F172A",
}

MULTI_COLORS = ["#1E3A5F", "#2A9D8F", "#5B8FB9", "#E9C46A", "#E76F51", "#6D597A", "#64748B"]


def _apply_base_style() -> None:
    """Apply clean, modern defaults to matplotlib charts."""
    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.8,
            "axes.titlesize": 13,
            "axes.titleweight": "bold",
            "axes.titlecolor": PALETTE["dark_text"],
            "axes.labelsize": 10,
            "axes.labelcolor": "#334155",
            "xtick.color": "#475569",
            "ytick.color": "#475569",
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "grid.color": PALETTE["bg_grid"],
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
            "font.family": "DejaVu Sans",
        }
    )


def _currency_formatter(x: float, _pos: int) -> str:
    if abs(x) >= 1_000_000:
        return f"${x / 1_000_000:.1f}M"
    if abs(x) >= 1_000:
        return f"${x / 1_000:.0f}K"
    return f"${x:,.0f}"


def _clean_spines(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _plot_revenue_trend(summary: Dict[str, Any], output_dir: Path) -> Optional[Dict[str, str]]:
    trends = summary.get("trends")
    if not trends or not trends.get("monthly_series"):
        return None

    series = trends["monthly_series"]
    periods = [row["period"] for row in series]
    revenues = np.array([row["revenue"] for row in series], dtype=float)
    x = np.arange(len(periods))

    fig, ax = plt.subplots(figsize=(10.5, 5.2))
    bars = ax.bar(x, revenues, color=PALETTE["light_blue"], alpha=0.82, width=0.62, label="Monthly Revenue", zorder=2)

    if len(revenues) >= 3:
        rolling = pd.Series(revenues).rolling(window=3, min_periods=1).mean().to_numpy()
        ax.plot(x, rolling, color=PALETTE["navy"], linewidth=2.4, marker="o", markersize=5, label="3-Mo Moving Avg", zorder=3)
    elif len(revenues) == 2:
        ax.plot(x, revenues, color=PALETTE["navy"], linewidth=2.2, marker="o", markersize=5, label="Trend", zorder=3)

    # Highlight peak month
    peak_idx = int(np.argmax(revenues))
    bars[peak_idx].set_color(PALETTE["teal"])
    ax.annotate(
        f"Peak: ${revenues[peak_idx]:,.0f}",
        xy=(peak_idx, revenues[peak_idx]),
        xytext=(0, 10),
        textcoords="offset points",
        ha="center",
        fontsize=8.5,
        fontweight="bold",
        color=PALETTE["navy"],
    )

    ax.set_title("Monthly Revenue Trend", pad=16, loc="left")
    ax.text(
        0,
        1.01,
        f"Direction: {trends['trend_direction']} | Slope: ${trends['monthly_slope_usd']:,.0f}/month",
        transform=ax.transAxes,
        fontsize=9.5,
        color=PALETTE["slate"],
    )
    ax.set_xticks(x)
    ax.set_xticklabels(periods, rotation=30, ha="right")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(_currency_formatter))
    ax.grid(axis="y", zorder=1)
    ax.set_ylim(0, max(revenues) * 1.2)
    ax.legend(frameon=False, loc="upper left")
    _clean_spines(ax)

    filename = "revenue_trend.png"
    path = output_dir / filename
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return {
        "title": "Monthly Revenue Trend",
        "filename": filename,
        "path": str(path),
        "description": "Monthly revenue bars with moving average and peak period callout.",
    }


def _plot_category_performance(summary: Dict[str, Any], output_dir: Path) -> Optional[Dict[str, str]]:
    cats = summary.get("breakdowns", {}).get("category")
    if not cats:
        return None

    cats_sorted = list(reversed(cats))
    names = [item["name"] for item in cats_sorted]
    revenues = [item["revenue"] for item in cats_sorted]
    has_profit = all("profit" in item for item in cats_sorted)
    profits = [item.get("profit", 0.0) for item in cats_sorted]

    y = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(10, max(4.2, len(names) * 0.72 + 1.4)))

    if has_profit:
        bar_h = 0.36
        ax.barh(y + bar_h / 2, revenues, height=bar_h, color=PALETTE["navy"], label="Revenue", zorder=2)
        ax.barh(y - bar_h / 2, profits, height=bar_h, color=PALETTE["teal"], label="Profit", zorder=2)
        max_val = max(revenues + profits + [1.0])
        for idx, (rev, prof) in enumerate(zip(revenues, profits)):
            ax.text(rev + max_val * 0.015, idx + bar_h / 2, f"${rev:,.0f}", va="center", fontsize=8.5, color=PALETTE["dark_text"])
            ax.text(prof + max_val * 0.015, idx - bar_h / 2, f"${prof:,.0f}", va="center", fontsize=8.5, color=PALETTE["teal"])
        ax.legend(frameon=False, loc="lower right")
        ax.set_title("Revenue & Profit by Category", pad=14, loc="left")
    else:
        ax.barh(y, revenues, height=0.58, color=PALETTE["navy"], zorder=2)
        max_val = max(revenues + [1.0])
        for idx, rev in enumerate(revenues):
            ax.text(rev + max_val * 0.015, idx, f"${rev:,.0f}", va="center", fontsize=8.5, color=PALETTE["dark_text"])
        ax.set_title("Revenue by Category", pad=14, loc="left")

    ax.set_yticks(y)
    ax.set_yticklabels(names)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(_currency_formatter))
    ax.set_xlim(0, max_val * 1.22)
    ax.grid(axis="x", zorder=1)
    _clean_spines(ax)

    filename = "category_performance.png"
    path = output_dir / filename
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return {
        "title": "Category Performance",
        "filename": filename,
        "path": str(path),
        "description": "Revenue and profit comparison across product categories.",
    }


def _plot_top_products(summary: Dict[str, Any], output_dir: Path) -> Optional[Dict[str, str]]:
    products = summary.get("breakdowns", {}).get("product")
    if not products:
        return None

    prods_sorted = list(reversed(products[:10]))
    names = [item["name"][:32] for item in prods_sorted]
    revenues = [item["revenue"] for item in prods_sorted]
    y = np.arange(len(names))

    fig, ax = plt.subplots(figsize=(10, max(4.5, len(names) * 0.48 + 1.4)))
    colors = [PALETTE["light_blue"]] * (len(names) - 1) + [PALETTE["navy"]]
    ax.barh(y, revenues, height=0.62, color=colors, zorder=2)

    max_val = max(revenues + [1.0])
    for idx, rev in enumerate(revenues):
        ax.text(rev + max_val * 0.015, idx, f"${rev:,.0f}", va="center", fontsize=8.5, color=PALETTE["dark_text"])

    ax.set_yticks(y)
    ax.set_yticklabels(names)
    ax.set_title("Top Products by Revenue", pad=14, loc="left")
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(_currency_formatter))
    ax.set_xlim(0, max_val * 1.2)
    ax.grid(axis="x", zorder=1)
    _clean_spines(ax)

    filename = "top_products.png"
    path = output_dir / filename
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return {
        "title": "Top Products by Revenue",
        "filename": filename,
        "path": str(path),
        "description": "Top-performing products ranked by total revenue.",
    }


def _plot_regional_and_channel(summary: Dict[str, Any], output_dir: Path) -> Optional[Dict[str, str]]:
    breakdowns = summary.get("breakdowns", {})
    regions = breakdowns.get("region")
    channels = breakdowns.get("channel")
    if not regions and not channels:
        return None

    panels = []
    if regions:
        panels.append(("Revenue by Region", regions))
    if channels:
        panels.append(("Revenue by Sales Channel", channels))

    fig, axes = plt.subplots(1, len(panels), figsize=(6 * len(panels), 4.6))
    if len(panels) == 1:
        axes = [axes]

    for ax, (title, data) in zip(axes, panels):
        labels = [item["name"] for item in data]
        values = [item["revenue"] for item in data]
        shares = [item["revenue_share_pct"] for item in data]
        colors = [MULTI_COLORS[i % len(MULTI_COLORS)] for i in range(len(labels))]

        x = np.arange(len(labels))
        ax.bar(x, values, color=colors, width=0.58, zorder=2)
        max_val = max(values + [1.0])
        for idx, (val, share) in enumerate(zip(values, shares)):
            ax.text(
                idx,
                val + max_val * 0.025,
                f"${val:,.0f}\n({share:.1f}%)",
                ha="center",
                va="bottom",
                fontsize=8.2,
                color=PALETTE["dark_text"],
            )

        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=20, ha="right")
        ax.set_title(title, pad=14, loc="left")
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(_currency_formatter))
        ax.set_ylim(0, max_val * 1.24)
        ax.grid(axis="y", zorder=1)
        _clean_spines(ax)

    filename = "regional_breakdown.png"
    path = output_dir / filename
    fig.tight_layout(pad=2.0)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return {
        "title": "Regional & Channel Breakdown",
        "filename": filename,
        "path": str(path),
        "description": "Revenue distribution and share percentages across regions and sales channels.",
    }


def _plot_anomalies(
    df: pd.DataFrame,
    schema: SchemaMapping,
    summary: Dict[str, Any],
    output_dir: Path,
) -> Optional[Dict[str, str]]:
    rev_col = schema.get("revenue")
    if not rev_col or len(df) < 5:
        return None

    date_col = schema.get("date")
    order_id_col = schema.get("order_id")
    bounds = summary["anomalies"]["iqr_bounds"]
    upper = bounds["upper_bound"]
    lower = bounds["lower_bound"]

    revenues = df[rev_col].astype(float)
    mean_rev = float(revenues.mean())
    std_rev = float(revenues.std(ddof=0)) or 1.0
    z_scores = (revenues - mean_rev) / std_rev
    is_outlier = (revenues > upper) | (revenues < lower) | (z_scores.abs() >= 2.5)

    x_axis = df[date_col] if date_col else np.arange(len(df))

    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    ax.scatter(
        x_axis[~is_outlier],
        revenues[~is_outlier],
        color=PALETTE["light_blue"],
        alpha=0.72,
        s=42,
        label="Normal Order",
        zorder=2,
    )
    if is_outlier.any():
        ax.scatter(
            x_axis[is_outlier],
            revenues[is_outlier],
            color=PALETTE["coral"],
            edgecolor=PALETTE["navy"],
            linewidth=0.8,
            s=85,
            label=f"Anomaly ({int(is_outlier.sum())})",
            zorder=4,
        )
        # Annotate top 3 anomalies
        top_out = df[is_outlier].sort_values(by=rev_col, ascending=False).head(3)
        for idx, row in top_out.iterrows():
            px = row[date_col] if date_col else idx
            py = float(row[rev_col])
            label = str(row[order_id_col]) if order_id_col else f"#{idx}"
            ax.annotate(
                f"{label}\n${py:,.0f}",
                xy=(px, py),
                xytext=(8, -4),
                textcoords="offset points",
                fontsize=7.8,
                color=PALETTE["coral"],
                fontweight="bold",
            )

    ax.axhline(upper, color=PALETTE["coral"], linestyle="--", linewidth=1.2, alpha=0.8, label=f"IQR Upper (${upper:,.0f})")
    ax.axhline(mean_rev, color=PALETTE["navy"], linestyle=":", linewidth=1.2, alpha=0.8, label=f"Mean (${mean_rev:,.0f})")

    ax.set_title("Order Revenue Distribution & Anomaly Detection", pad=16, loc="left")
    ax.set_ylabel("Order Revenue ($)")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(_currency_formatter))
    if date_col:
        fig.autofmt_xdate(rotation=25)
    else:
        ax.set_xlabel("Record Index")
    ax.grid(True, zorder=1)
    ax.legend(frameon=False, loc="upper left")
    _clean_spines(ax)

    filename = "anomaly_detection.png"
    path = output_dir / filename
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return {
        "title": "Order Revenue Anomaly Detection",
        "filename": filename,
        "path": str(path),
        "description": "Order-level revenue scatter plot highlighting IQR / Z-score anomalies.",
    }


def generate_charts(
    df: pd.DataFrame,
    schema: SchemaMapping,
    summary: Dict[str, Any],
    output_dir: Path,
    log: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, str]]:
    """Generate all applicable matplotlib charts and save them into output_dir."""
    emit = log or (lambda msg: None)
    output_dir.mkdir(parents=True, exist_ok=True)
    _apply_base_style()

    builders = [
        lambda: _plot_revenue_trend(summary, output_dir),
        lambda: _plot_category_performance(summary, output_dir),
        lambda: _plot_top_products(summary, output_dir),
        lambda: _plot_regional_and_channel(summary, output_dir),
        lambda: _plot_anomalies(df, schema, summary, output_dir),
    ]

    charts: List[Dict[str, str]] = []
    for builder in builders:
        result = builder()
        if result is not None:
            charts.append(result)
            emit(f"  Saved chart: output/{result['filename']}")

    return charts
