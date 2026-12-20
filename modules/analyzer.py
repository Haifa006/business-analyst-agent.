"""KPI calculation, trend detection, anomaly detection, and summary builder."""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from .loader import SchemaMapping


RETURN_STATUS_KEYWORDS = ("return", "refund", "cancel")


def _safe_float(value: Any, decimals: int = 2) -> float:
    """Convert numpy/pandas scalars into rounded Python floats."""
    if value is None or pd.isna(value):
        return 0.0
    return round(float(value), decimals)


def _compute_breakdown(
    df: pd.DataFrame,
    group_col: str,
    rev_col: str,
    profit_col: Optional[str] = None,
    qty_col: Optional[str] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Aggregate revenue, share %, orders, units, and profit by a dimension."""
    total_rev = float(df[rev_col].sum()) or 1.0
    agg_spec: Dict[str, Any] = {
        "revenue": (rev_col, "sum"),
        "orders": (rev_col, "count"),
        "avg_order_value": (rev_col, "mean"),
    }
    if profit_col:
        agg_spec["profit"] = (profit_col, "sum")
    if qty_col:
        agg_spec["units"] = (qty_col, "sum")

    grouped = (
        df.groupby(group_col, dropna=False)
        .agg(**agg_spec)
        .sort_values("revenue", ascending=False)
        .reset_index()
    )
    if limit is not None:
        grouped = grouped.head(limit)

    records: List[Dict[str, Any]] = []
    for _, row in grouped.iterrows():
        rev = float(row["revenue"])
        item: Dict[str, Any] = {
            "name": str(row[group_col]),
            "revenue": _safe_float(rev),
            "revenue_share_pct": _safe_float((rev / total_rev) * 100.0, 1),
            "orders": int(row["orders"]),
            "avg_order_value": _safe_float(row["avg_order_value"]),
        }
        if profit_col:
            prof = float(row["profit"])
            item["profit"] = _safe_float(prof)
            item["margin_pct"] = _safe_float((prof / rev) * 100.0 if rev else 0.0, 1)
        if qty_col:
            item["units"] = int(round(float(row["units"])))
        records.append(item)
    return records


def _compute_trends(
    df: pd.DataFrame,
    date_col: str,
    rev_col: str,
    profit_col: Optional[str],
) -> Dict[str, Any]:
    """Compute monthly revenue series, MoM growth, linear trend, and seasonality."""
    working = df.copy()
    working["_period"] = working[date_col].dt.to_period("M").astype(str)

    agg_spec: Dict[str, Any] = {
        "revenue": (rev_col, "sum"),
        "orders": (rev_col, "count"),
        "avg_order_value": (rev_col, "mean"),
    }
    if profit_col:
        agg_spec["profit"] = (profit_col, "sum")

    monthly = working.groupby("_period").agg(**agg_spec).reset_index().sort_values("_period")
    monthly["mom_growth_pct"] = monthly["revenue"].pct_change() * 100.0

    monthly_series: List[Dict[str, Any]] = []
    for _, row in monthly.iterrows():
        entry: Dict[str, Any] = {
            "period": str(row["_period"]),
            "revenue": _safe_float(row["revenue"]),
            "orders": int(row["orders"]),
            "avg_order_value": _safe_float(row["avg_order_value"]),
            "mom_growth_pct": None if pd.isna(row["mom_growth_pct"]) else _safe_float(row["mom_growth_pct"], 1),
        }
        if profit_col:
            entry["profit"] = _safe_float(row["profit"])
        monthly_series.append(entry)

    # Linear trend slope across months
    revenues = monthly["revenue"].to_numpy(dtype=float)
    trend_direction = "Insufficient Data"
    slope_per_month = 0.0
    first_vs_last_pct = 0.0
    half_over_half_pct = None

    if len(revenues) >= 2:
        x = np.arange(len(revenues), dtype=float)
        slope_per_month = float(np.polyfit(x, revenues, 1)[0])
        mean_rev = float(np.mean(revenues)) or 1.0
        rel_slope = slope_per_month / mean_rev
        if rel_slope > 0.02:
            trend_direction = "Upward"
        elif rel_slope < -0.02:
            trend_direction = "Downward"
        else:
            trend_direction = "Stable"

        if revenues[0] > 0:
            first_vs_last_pct = ((revenues[-1] - revenues[0]) / revenues[0]) * 100.0

    if len(revenues) >= 4:
        mid = len(revenues) // 2
        first_half = float(revenues[:mid].mean())
        second_half = float(revenues[mid:].mean())
        if first_half > 0:
            half_over_half_pct = _safe_float(((second_half - first_half) / first_half) * 100.0, 1)

    peak_idx = int(monthly["revenue"].idxmax())
    trough_idx = int(monthly["revenue"].idxmin())

    # Day-of-week performance
    working["_dow"] = working[date_col].dt.day_name()
    dow_totals = working.groupby("_dow")[rev_col].sum().sort_values(ascending=False)
    best_day = str(dow_totals.index[0]) if not dow_totals.empty else None

    return {
        "monthly_series": monthly_series,
        "month_count": len(monthly_series),
        "trend_direction": trend_direction,
        "monthly_slope_usd": _safe_float(slope_per_month),
        "first_to_last_month_change_pct": _safe_float(first_vs_last_pct, 1),
        "second_half_vs_first_half_pct": half_over_half_pct,
        "peak_period": {
            "period": str(monthly.loc[peak_idx, "_period"]),
            "revenue": _safe_float(monthly.loc[peak_idx, "revenue"]),
        },
        "lowest_period": {
            "period": str(monthly.loc[trough_idx, "_period"]),
            "revenue": _safe_float(monthly.loc[trough_idx, "revenue"]),
        },
        "best_day_of_week": best_day,
    }


def _detect_anomalies(df: pd.DataFrame, schema: SchemaMapping) -> Dict[str, Any]:
    """Detect statistical revenue anomalies and business-risk outliers."""
    rev_col = schema.get("revenue")
    date_col = schema.get("date")
    order_id_col = schema.get("order_id")
    product_col = schema.get("product")
    category_col = schema.get("category")
    region_col = schema.get("region")
    profit_col = schema.get("profit")
    discount_col = schema.get("discount")

    rev = df[rev_col].astype(float)
    q1 = float(rev.quantile(0.25))
    q3 = float(rev.quantile(0.75))
    iqr = q3 - q1
    iqr_upper = q3 + 1.5 * iqr
    iqr_lower = max(0.0, q1 - 1.5 * iqr)

    mean_rev = float(rev.mean())
    std_rev = float(rev.std(ddof=0)) or 1.0
    z_scores = (rev - mean_rev) / std_rev

    is_iqr_outlier = (rev > iqr_upper) | (rev < iqr_lower)
    is_z_outlier = z_scores.abs() >= 2.5
    outlier_mask = is_iqr_outlier | is_z_outlier

    revenue_outliers: List[Dict[str, Any]] = []
    for idx in df[outlier_mask].sort_values(by=rev_col, ascending=False).head(10).index:
        row = df.loc[idx]
        val = float(row[rev_col])
        z = float(z_scores.loc[idx])
        record: Dict[str, Any] = {
            "order_id": str(row[order_id_col]) if order_id_col else f"Row {idx}",
            "date": row[date_col].strftime("%Y-%m-%d") if date_col else None,
            "revenue": _safe_float(val),
            "z_score": _safe_float(z, 2),
            "type": "High Spike" if val >= mean_rev else "Low Drop",
        }
        if product_col:
            record["product"] = str(row[product_col])
        if category_col:
            record["category"] = str(row[category_col])
        if region_col:
            record["region"] = str(row[region_col])
        revenue_outliers.append(record)

    negative_profit_records: List[Dict[str, Any]] = []
    negative_profit_count = 0
    if profit_col:
        neg_mask = df[profit_col] < 0
        negative_profit_count = int(neg_mask.sum())
        for idx in df[neg_mask].sort_values(by=profit_col, ascending=True).head(5).index:
            row = df.loc[idx]
            rec: Dict[str, Any] = {
                "order_id": str(row[order_id_col]) if order_id_col else f"Row {idx}",
                "date": row[date_col].strftime("%Y-%m-%d") if date_col else None,
                "revenue": _safe_float(row[rev_col]),
                "profit": _safe_float(row[profit_col]),
            }
            if product_col:
                rec["product"] = str(row[product_col])
            if discount_col:
                rec["discount_pct"] = _safe_float(row[discount_col], 1)
            negative_profit_records.append(rec)

    high_discount_count = 0
    high_discount_threshold = 25.0
    if discount_col:
        high_discount_count = int((df[discount_col] >= high_discount_threshold).sum())

    return {
        "iqr_bounds": {
            "q1": _safe_float(q1),
            "q3": _safe_float(q3),
            "lower_bound": _safe_float(iqr_lower),
            "upper_bound": _safe_float(iqr_upper),
        },
        "order_revenue_mean": _safe_float(mean_rev),
        "order_revenue_std": _safe_float(std_rev),
        "outlier_count": int(outlier_mask.sum()),
        "high_spike_count": int((outlier_mask & (rev >= mean_rev)).sum()),
        "low_drop_count": int((outlier_mask & (rev < mean_rev)).sum()),
        "revenue_outliers": revenue_outliers,
        "negative_profit_count": negative_profit_count,
        "negative_profit_examples": negative_profit_records,
        "high_discount_threshold_pct": high_discount_threshold,
        "high_discount_order_count": high_discount_count,
    }


def analyze_dataset(
    df: pd.DataFrame,
    schema: SchemaMapping,
    cleaning_report: Dict[str, Any],
    log: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Run KPI computation, dimensional breakdowns, trend and anomaly detection."""
    emit = log or (lambda msg: None)
    rev_col = schema.get("revenue")
    if not rev_col:
        raise ValueError(
            "No revenue/sales/amount column (or quantity + unit_price pair) could be detected."
        )

    date_col = schema.get("date")
    order_id_col = schema.get("order_id")
    customer_col = schema.get("customer_id")
    qty_col = schema.get("quantity")
    cost_col = schema.get("cost")
    profit_col = schema.get("profit")
    discount_col = schema.get("discount")
    status_col = schema.get("status")

    total_revenue = float(df[rev_col].sum())
    total_orders = int(df[order_id_col].nunique()) if order_id_col else len(df)
    total_rows = len(df)
    aov = total_revenue / total_orders if total_orders else 0.0

    kpis: Dict[str, Any] = {
        "total_revenue": _safe_float(total_revenue),
        "total_orders": total_orders,
        "total_line_items": total_rows,
        "average_order_value": _safe_float(aov),
        "median_order_value": _safe_float(df[rev_col].median()),
    }

    if qty_col:
        kpis["total_units_sold"] = int(round(float(df[qty_col].sum())))
    if customer_col:
        unique_customers = int(df[customer_col].nunique())
        kpis["unique_customers"] = unique_customers
        kpis["revenue_per_customer"] = _safe_float(total_revenue / unique_customers if unique_customers else 0.0)
        kpis["orders_per_customer"] = _safe_float(total_orders / unique_customers if unique_customers else 0.0, 2)
    if cost_col:
        kpis["total_cost"] = _safe_float(df[cost_col].sum())
    if profit_col:
        total_profit = float(df[profit_col].sum())
        kpis["total_profit"] = _safe_float(total_profit)
        kpis["profit_margin_pct"] = _safe_float((total_profit / total_revenue) * 100.0 if total_revenue else 0.0, 1)
    if discount_col:
        kpis["avg_discount_pct"] = _safe_float(df[discount_col].mean(), 1)
    if date_col:
        start_dt = df[date_col].min()
        end_dt = df[date_col].max()
        kpis["date_start"] = start_dt.strftime("%Y-%m-%d")
        kpis["date_end"] = end_dt.strftime("%Y-%m-%d")
        kpis["date_span_days"] = int((end_dt - start_dt).days) + 1
    if status_col:
        status_lower = df[status_col].astype(str).str.lower()
        return_mask = status_lower.apply(lambda s: any(kw in s for kw in RETURN_STATUS_KEYWORDS))
        return_count = int(return_mask.sum())
        kpis["returned_or_cancelled_orders"] = return_count
        kpis["return_or_cancel_rate_pct"] = _safe_float((return_count / total_rows) * 100.0 if total_rows else 0.0, 1)

    emit(
        f"  KPIs computed: Revenue=${kpis['total_revenue']:,.2f} | "
        f"Orders={kpis['total_orders']:,} | AOV=${kpis['average_order_value']:,.2f}"
    )

    breakdowns: Dict[str, List[Dict[str, Any]]] = {}
    for field_name, limit in (
        ("category", None),
        ("product", 10),
        ("region", None),
        ("channel", None),
        ("payment_method", None),
        ("status", None),
    ):
        col = schema.get(field_name)
        if col:
            breakdowns[field_name] = _compute_breakdown(df, col, rev_col, profit_col, qty_col, limit=limit)

    trends = _compute_trends(df, date_col, rev_col, profit_col) if date_col else None
    if trends:
        emit(
            f"  Trend detected: {trends['trend_direction']} "
            f"(peak={trends['peak_period']['period']}, slope=${trends['monthly_slope_usd']:,.2f}/mo)"
        )

    anomalies = _detect_anomalies(df, schema)
    emit(
        f"  Anomalies detected: {anomalies['outlier_count']} revenue outlier(s), "
        f"{anomalies['negative_profit_count']} negative-profit order(s), "
        f"{anomalies['high_discount_order_count']} high-discount order(s)."
    )

    return {
        "kpis": kpis,
        "cleaning_report": cleaning_report,
        "trends": trends,
        "breakdowns": breakdowns,
        "anomalies": anomalies,
    }


def format_summary_for_llm(summary: Dict[str, Any]) -> str:
    """Serialize the structured analysis summary into compact, readable JSON for the LLM."""
    return json.dumps(summary, indent=2, default=str)
