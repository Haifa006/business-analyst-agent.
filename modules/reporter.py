"""Executive report generation via Google Gemini API with offline rule-based fallback."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .analyzer import format_summary_for_llm


DEFAULT_MODEL = "gemini-2.5-flash"
PLACEHOLDER_TOKENS = ("your_api_key", "replace_me", "changeme", "xxx")


def _resolve_api_key() -> Optional[str]:
    """Read API key strictly from environment variables (loaded from .env)."""
    for env_var in ("API_KEY", "GEMINI_API_KEY"):
        raw = os.getenv(env_var, "").strip()
        if not raw:
            continue
        lowered = raw.lower()
        if any(token in lowered for token in PLACEHOLDER_TOKENS):
            continue
        return raw
    return None


def _build_llm_prompt(summary: Dict[str, Any], charts: List[Dict[str, str]]) -> str:
    """Create a concise, structured prompt containing metrics and chart filenames."""
    chart_lines = "\n".join(
        f"- `![{c['title']}]({c['filename']})` — {c['description']}" for c in charts
    ) or "- (No charts were generated.)"

    summary_json = format_summary_for_llm(summary)
    return (
        "You are a senior Business Analyst preparing a crisp, board-ready executive report "
        "in Markdown for leadership.\n\n"
        "Use ONLY the verified figures provided in the JSON summary below. Do not invent numbers.\n\n"
        "Structure the report with these sections:\n"
        "1. **Executive Summary** (3-4 punchy sentences summarizing overall health and key takeaway)\n"
        "2. **Key Performance Indicators** (clean Markdown table with formatted USD and percentages)\n"
        "3. **Data Quality & Cleaning Summary** (brief audit of rows/duplicates/missing values handled)\n"
        "4. **Revenue Trends & Growth Drivers** (discuss direction, slope, peak/trough, seasonality)\n"
        "5. **Category, Product & Regional Performance** (highlight top performers, underperformers, margins)\n"
        "6. **Anomalies & Risk Flags** (call out statistical outliers, negative-profit orders, high discounts, returns)\n"
        "7. **Visual Insights** (embed every chart below using the EXACT relative Markdown links provided)\n"
        "8. **Recommended Actions** (3-5 prioritized, concrete business recommendations tied directly to the data)\n\n"
        f"### Available Charts (use exact relative filenames)\n{chart_lines}\n\n"
        f"### Structured Analysis Summary (JSON)\n```json\n{summary_json}\n```\n"
    )


def _generate_with_gemini(
    summary: Dict[str, Any],
    charts: List[Dict[str, str]],
    api_key: str,
    model_name: str,
) -> str:
    """Call the google-genai SDK to draft the executive Markdown report."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = _build_llm_prompt(summary, charts)
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=(
                "You write clear, accurate, executive-level business analytics reports in clean "
                "GitHub-flavored Markdown. Never fabricate metrics."
            ),
            temperature=0.3,
        ),
    )

    text = (getattr(response, "text", None) or "").strip()
    if not text:
        raise RuntimeError("LLM returned an empty response.")
    return text


def _fmt_usd(val: Any) -> str:
    return f"${float(val):,.2f}"


def _generate_offline_report(summary: Dict[str, Any], charts: List[Dict[str, str]]) -> str:
    """Build a deterministic, rule-based executive Markdown report with zero API dependency."""
    kpis = summary["kpis"]
    clean = summary["cleaning_report"]
    trends = summary.get("trends")
    breakdowns = summary.get("breakdowns", {})
    anomalies = summary["anomalies"]

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    sources = ", ".join(clean["source_files"])
    date_window = (
        f"{kpis['date_start']} to {kpis['date_end']} ({kpis['date_span_days']} days)"
        if "date_start" in kpis
        else "All records (no date column detected)"
    )

    lines: List[str] = [
        "# Executive Business Analysis Report",
        "",
        f"> **Generated:** {generated_at}  ",
        f"> **Source Data:** `{sources}`  ",
        f"> **Period Covered:** {date_window}  ",
        "> **Mode:** Offline Rule-Based Engine (no valid `API_KEY` configured; set it in `.env` for LLM commentary)",
        "",
        "## 1. Executive Summary",
        "",
    ]

    # Dynamic narrative summary
    summary_parts = [
        f"Across **{kpis['total_orders']:,} orders**, the business generated **{_fmt_usd(kpis['total_revenue'])}** "
        f"in total revenue (average order value: **{_fmt_usd(kpis['average_order_value'])}**)."
    ]
    if "profit_margin_pct" in kpis:
        summary_parts.append(
            f"Total profit reached **{_fmt_usd(kpis['total_profit'])}**, representing a **{kpis['profit_margin_pct']:.1f}%** net margin."
        )
    if trends:
        summary_parts.append(
            f"Monthly revenue shows an **{trends['trend_direction'].lower()}** trajectory "
            f"(slope: {_fmt_usd(trends['monthly_slope_usd'])}/month), peaking in **{trends['peak_period']['period']}** "
            f"at **{_fmt_usd(trends['peak_period']['revenue'])}**."
        )
    if anomalies["outlier_count"] > 0 or anomalies["negative_profit_count"] > 0:
        summary_parts.append(
            f"Risk monitoring flagged **{anomalies['outlier_count']} statistical revenue outlier(s)** "
            f"and **{anomalies['negative_profit_count']} negative-profit order(s)** for review."
        )
    lines.append(" ".join(summary_parts))
    lines.append("")

    # KPI table
    lines.extend(
        [
            "## 2. Key Performance Indicators",
            "",
            "| Metric | Value |",
            "| :--- | ---: |",
            f"| Total Revenue | {_fmt_usd(kpis['total_revenue'])} |",
            f"| Total Orders | {kpis['total_orders']:,} |",
            f"| Average Order Value (AOV) | {_fmt_usd(kpis['average_order_value'])} |",
            f"| Median Order Value | {_fmt_usd(kpis['median_order_value'])} |",
        ]
    )
    if "total_units_sold" in kpis:
        lines.append(f"| Total Units Sold | {kpis['total_units_sold']:,} |")
    if "unique_customers" in kpis:
        lines.append(f"| Unique Customers | {kpis['unique_customers']:,} |")
        lines.append(f"| Revenue per Customer | {_fmt_usd(kpis['revenue_per_customer'])} |")
    if "total_profit" in kpis:
        lines.append(f"| Total Profit | {_fmt_usd(kpis['total_profit'])} |")
        lines.append(f"| Profit Margin | {kpis['profit_margin_pct']:.1f}% |")
    if "avg_discount_pct" in kpis:
        lines.append(f"| Average Discount | {kpis['avg_discount_pct']:.1f}% |")
    if "return_or_cancel_rate_pct" in kpis:
        lines.append(
            f"| Returned / Cancelled Rate | {kpis['return_or_cancel_rate_pct']:.1f}% "
            f"({kpis['returned_or_cancelled_orders']} orders) |"
        )
    lines.append("")

    # Data Quality
    lines.extend(
        [
            "## 3. Data Quality & Cleaning Summary",
            "",
            f"- **Rows processed:** {clean['rows_before']:,} raw → **{clean['rows_after']:,} clean** "
            f"({clean['rows_removed']:,} removed)",
            f"- **Missing cells resolved:** {clean['missing_values_before']:,} → {clean['missing_values_after']:,}",
        ]
    )
    for action in clean["actions"]:
        lines.append(f"- {action}")
    lines.append("")

    # Trends
    if trends:
        lines.extend(
            [
                "## 4. Revenue Trends & Growth Drivers",
                "",
                f"- **Overall Trend:** {trends['trend_direction']} ({_fmt_usd(trends['monthly_slope_usd'])} / month)",
                f"- **Peak Period:** {trends['peak_period']['period']} ({_fmt_usd(trends['peak_period']['revenue'])})",
                f"- **Lowest Period:** {trends['lowest_period']['period']} ({_fmt_usd(trends['lowest_period']['revenue'])})",
                f"- **First-to-Last Month Change:** {trends['first_to_last_month_change_pct']:+.1f}%",
            ]
        )
        if trends.get("second_half_vs_first_half_pct") is not None:
            lines.append(f"- **Second Half vs. First Half Avg:** {trends['second_half_vs_first_half_pct']:+.1f}%")
        if trends.get("best_day_of_week"):
            lines.append(f"- **Strongest Day of Week:** {trends['best_day_of_week']}")
        lines.extend(
            [
                "",
                "| Period | Revenue | Orders | MoM Growth |",
                "| :--- | ---: | ---: | ---: |",
            ]
        )
        for row in trends["monthly_series"]:
            mom = "—" if row["mom_growth_pct"] is None else f"{row['mom_growth_pct']:+.1f}%"
            lines.append(f"| {row['period']} | {_fmt_usd(row['revenue'])} | {row['orders']:,} | {mom} |")
        lines.append("")

    # Breakdowns
    lines.extend(["## 5. Category, Product & Regional Performance", ""])
    for section_key, section_title in (
        ("category", "By Category"),
        ("region", "By Region"),
        ("channel", "By Sales Channel"),
        ("product", "Top Products"),
    ):
        items = breakdowns.get(section_key)
        if not items:
            continue
        has_profit = all("profit" in item for item in items)
        lines.append(f"### {section_title}")
        lines.append("")
        if has_profit:
            lines.append("| Segment | Revenue | Share | Profit | Margin | Orders |")
            lines.append("| :--- | ---: | ---: | ---: | ---: | ---: |")
            for item in items:
                lines.append(
                    f"| {item['name']} | {_fmt_usd(item['revenue'])} | {item['revenue_share_pct']:.1f}% | "
                    f"{_fmt_usd(item['profit'])} | {item['margin_pct']:.1f}% | {item['orders']:,} |"
                )
        else:
            lines.append("| Segment | Revenue | Share | Orders | AOV |")
            lines.append("| :--- | ---: | ---: | ---: | ---: |")
            for item in items:
                lines.append(
                    f"| {item['name']} | {_fmt_usd(item['revenue'])} | {item['revenue_share_pct']:.1f}% | "
                    f"{item['orders']:,} | {_fmt_usd(item['avg_order_value'])} |"
                )
        lines.append("")

    # Anomalies
    bounds = anomalies["iqr_bounds"]
    lines.extend(
        [
            "## 6. Anomalies & Risk Flags",
            "",
            f"- **IQR Normal Order Range:** {_fmt_usd(bounds['lower_bound'])} to {_fmt_usd(bounds['upper_bound'])} "
            f"(Mean: {_fmt_usd(anomalies['order_revenue_mean'])})",
            f"- **Revenue Outliers Flagged:** {anomalies['outlier_count']} "
            f"({anomalies['high_spike_count']} high spike(s), {anomalies['low_drop_count']} low drop(s))",
            f"- **Negative-Profit Orders:** {anomalies['negative_profit_count']}",
            f"- **High-Discount Orders (≥{anomalies['high_discount_threshold_pct']:.0f}%):** "
            f"{anomalies['high_discount_order_count']}",
            "",
        ]
    )

    if anomalies["revenue_outliers"]:
        lines.extend(
            [
                "| Order ID | Date | Revenue | Z-Score | Type | Context |",
                "| :--- | :--- | ---: | ---: | :--- | :--- |",
            ]
        )
        for out in anomalies["revenue_outliers"]:
            ctx_parts = [out.get("product"), out.get("region")]
            context = " / ".join(p for p in ctx_parts if p) or "—"
            lines.append(
                f"| {out['order_id']} | {out.get('date') or '—'} | {_fmt_usd(out['revenue'])} | "
                f"{out['z_score']:+.2f} | {out['type']} | {context} |"
            )
        lines.append("")

    if anomalies["negative_profit_examples"]:
        lines.append("### Margin-Erosion Orders (Negative Profit)")
        lines.append("")
        lines.append("| Order ID | Date | Product | Revenue | Profit | Discount |")
        lines.append("| :--- | :--- | :--- | ---: | ---: | ---: |")
        for rec in anomalies["negative_profit_examples"]:
            disc = f"{rec['discount_pct']:.1f}%" if "discount_pct" in rec else "—"
            lines.append(
                f"| {rec['order_id']} | {rec.get('date') or '—'} | {rec.get('product', '—')} | "
                f"{_fmt_usd(rec['revenue'])} | {_fmt_usd(rec['profit'])} | {disc} |"
            )
        lines.append("")

    # Charts
    if charts:
        lines.extend(["## 7. Visual Insights", ""])
        for chart in charts:
            lines.append(f"### {chart['title']}")
            lines.append(f"![{chart['title']}]({chart['filename']})")
            lines.append("")

    # Rule-based strategic recommendations
    recommendations: List[str] = []
    if "category" in breakdowns and breakdowns["category"]:
        top_cat = breakdowns["category"][0]
        if top_cat["revenue_share_pct"] >= 40.0:
            recommendations.append(
                f"**High — Diversify Revenue Concentration:** `{top_cat['name']}` accounts for "
                f"**{top_cat['revenue_share_pct']:.1f}%** of total revenue. Expand cross-sell bundles and "
                "targeted promotions in secondary categories to reduce single-category exposure."
            )
        else:
            recommendations.append(
                f"**Medium — Double Down on Top Performer:** `{top_cat['name']}` leads revenue at "
                f"**{_fmt_usd(top_cat['revenue'])}** ({top_cat['revenue_share_pct']:.1f}% share). "
                "Prioritize inventory availability and ad spend here during peak periods."
            )

    if anomalies["negative_profit_count"] > 0 or anomalies["high_discount_order_count"] > 0:
        recommendations.append(
            f"**High — Tighten Discount Guardrails:** Detected **{anomalies['negative_profit_count']}** "
            f"loss-making order(s) and **{anomalies['high_discount_order_count']}** order(s) discounted "
            f"≥{anomalies['high_discount_threshold_pct']:.0f}%. Require manager approval above 20% discount "
            "and enforce minimum margin floors."
        )

    if anomalies["high_spike_count"] > 0:
        recommendations.append(
            f"**Medium — Convert One-Off Bulk Spikes into Recurring Accounts:** Review the "
            f"**{anomalies['high_spike_count']}** unusually large order(s) flagged above the IQR threshold "
            "to determine whether they represent repeatable B2B/enterprise demand."
        )

    if kpis.get("return_or_cancel_rate_pct", 0.0) >= 5.0:
        recommendations.append(
            f"**High — Reduce Returns & Cancellations:** Return/cancellation rate is "
            f"**{kpis['return_or_cancel_rate_pct']:.1f}%**. Audit fulfillment times, product descriptions, "
            "and top-returned SKUs to recover lost margin."
        )

    if trends and trends["trend_direction"] == "Upward":
        recommendations.append(
            f"**Medium — Prepare Operations for Continued Growth:** Revenue is trending upward "
            f"({_fmt_usd(trends['monthly_slope_usd'])}/month). Align procurement and staffing ahead of "
            f"seasonal peaks like **{trends['peak_period']['period']}**."
        )
    elif trends and trends["trend_direction"] == "Downward":
        recommendations.append(
            "**High — Investigate Revenue Contraction:** Monthly trend is declining. Run a cohort "
            "retention check and compare channel-level conversion rates to isolate the root cause."
        )

    if not recommendations:
        recommendations.append(
            "**Low — Continue Monthly Monitoring:** Current metrics show balanced performance. "
            "Keep refreshing `./data` with new exports to track MoM shifts."
        )

    lines.extend(["## 8. Recommended Actions", ""])
    for idx, rec in enumerate(recommendations, start=1):
        lines.append(f"{idx}. {rec}")
    lines.append("")

    return "\n".join(lines)


def _ensure_chart_links(markdown: str, charts: List[Dict[str, str]]) -> str:
    """Guarantee every generated chart filename appears in the final Markdown report."""
    missing = [c for c in charts if c["filename"] not in markdown]
    if not missing:
        return markdown

    appendix = ["", "---", "", "## Generated Charts", ""]
    for chart in missing:
        appendix.append(f"### {chart['title']}")
        appendix.append(f"![{chart['title']}]({chart['filename']})")
        appendix.append("")
    return markdown.rstrip() + "\n" + "\n".join(appendix)


def generate_executive_report(
    summary: Dict[str, Any],
    charts: List[Dict[str, str]],
    output_dir: Path,
    force_offline: bool = False,
    log: Optional[Callable[[str], None]] = None,
) -> tuple[Path, str]:
    """Generate ./output/report.md using Gemini API when configured, else rule-based fallback."""
    emit = log or (lambda msg: None)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.md"

    api_key = None if force_offline else _resolve_api_key()
    model_name = os.getenv("LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    mode = "offline"
    report_md = ""

    if api_key:
        emit(f"  Sending structured summary to Gemini API (model: {model_name})...")
        try:
            report_md = _generate_with_gemini(summary, charts, api_key, model_name)
            report_md = _ensure_chart_links(report_md, charts)
            mode = f"llm ({model_name})"
            emit("  LLM executive report generated successfully.")
        except ImportError:
            emit("  [WARN] 'google-genai' package is not installed. Falling back to offline report.")
        except Exception as exc:
            emit(f"  [WARN] LLM API call failed ({type(exc).__name__}: {exc}). Falling back to offline report.")
    else:
        reason = "--offline flag enabled" if force_offline else "no valid API_KEY found in .env"
        emit(f"  Skipping LLM API ({reason}). Generating rule-based offline report...")

    if not report_md:
        report_md = _generate_offline_report(summary, charts)
        mode = "offline-rule-based"

    report_path.write_text(report_md, encoding="utf-8")
    emit(f"  Saved report: output/{report_path.name} (mode: {mode})")
    return report_path, mode
