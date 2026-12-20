"""Data discovery, loading, schema inference, and cleaning utilities."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional
import re

import pandas as pd


SUPPORTED_EXTENSIONS = {".csv", ".xlsx", ".xls"}

COLUMN_ALIASES: Dict[str, List[str]] = {
    "order_id": ["order_id", "orderid", "invoice_id", "transaction_id", "tx_id", "id"],
    "date": ["order_date", "date", "transaction_date", "sale_date", "invoice_date", "created_at"],
    "customer_id": ["customer_id", "customerid", "client_id", "user_id", "account_id", "customer"],
    "region": ["region", "territory", "country", "state", "area", "location", "market"],
    "channel": ["channel", "sales_channel", "source", "platform", "store_type"],
    "category": ["category", "product_category", "department", "segment", "group"],
    "product": ["product", "product_name", "item", "item_name", "sku"],
    "quantity": ["quantity", "qty", "units", "units_sold", "count"],
    "unit_price": ["unit_price", "price", "item_price", "unitprice"],
    "discount": ["discount_pct", "discount_percent", "discount_rate", "discount"],
    "revenue": ["revenue", "total_sales", "sales", "net_sales", "order_total", "gross_sales", "amount", "total"],
    "cost": ["cost", "cogs", "total_cost"],
    "profit": ["profit", "net_profit", "gross_profit", "margin_amount"],
    "payment_method": ["payment_method", "payment", "payment_type"],
    "status": ["status", "order_status", "fulfillment_status"],
}

# Columns whose values benefit from title-case normalization when messy
TITLE_CASE_FIELDS = ("region", "channel", "category", "payment_method", "status")


@dataclass
class SchemaMapping:
    """Maps canonical business field names to actual DataFrame column names."""

    fields: Dict[str, Optional[str]] = field(default_factory=dict)

    def get(self, key: str) -> Optional[str]:
        return self.fields.get(key)

    def has(self, key: str) -> bool:
        return bool(self.fields.get(key))

    def to_dict(self) -> Dict[str, Optional[str]]:
        return dict(self.fields)


@dataclass
class DataLoadResult:
    """Container returned by the data loading and cleaning step."""

    df: pd.DataFrame
    source_files: List[str]
    schema: SchemaMapping
    cleaning_report: Dict[str, object]


def _normalize_col_name(name: str) -> str:
    """Normalize a column header into clean snake_case."""
    cleaned = str(name).strip().lower()
    cleaned = re.sub(r"[^\w\s]", "", cleaned)
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned


def detect_schema(columns: List[str]) -> SchemaMapping:
    """Infer canonical business roles for the given column headers."""
    normalized_lookup = {_normalize_col_name(col): col for col in columns}
    mapping: Dict[str, Optional[str]] = {}

    for canonical, aliases in COLUMN_ALIASES.items():
        matched: Optional[str] = None
        for alias in aliases:
            if alias in normalized_lookup:
                matched = normalized_lookup[alias]
                break
        mapping[canonical] = matched

    return SchemaMapping(fields=mapping)


def discover_data_files(data_dir: Path, explicit_file: Optional[Path] = None) -> List[Path]:
    """Locate CSV/Excel files to analyze."""
    if explicit_file is not None:
        if not explicit_file.exists():
            raise FileNotFoundError(f"Specified data file not found: {explicit_file}")
        if explicit_file.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file format '{explicit_file.suffix}'. "
                f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            )
        return [explicit_file]

    if not data_dir.exists():
        raise FileNotFoundError(f"Data directory does not exist: {data_dir}")

    files = sorted(
        path
        for path in data_dir.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not files:
        raise FileNotFoundError(
            f"No CSV or Excel files found in '{data_dir}'. "
            f"Add a {', '.join(sorted(SUPPORTED_EXTENSIONS))} file and re-run."
        )
    return files


def _read_single_file(path: Path) -> pd.DataFrame:
    """Read a CSV or Excel file with safe encoding fallbacks."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        last_error: Optional[Exception] = None
        for encoding in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                return pd.read_csv(path, encoding=encoding)
            except UnicodeDecodeError as exc:
                last_error = exc
        raise ValueError(f"Unable to decode CSV file '{path.name}': {last_error}")

    return pd.read_excel(path, engine="openpyxl" if suffix == ".xlsx" else None)


def _normalize_discount_series(series: pd.Series) -> pd.Series:
    """Ensure discount values are expressed as percentages (0-100)."""
    numeric = pd.to_numeric(series, errors="coerce")
    non_null = numeric.dropna()
    if not non_null.empty and non_null.max() <= 1.0 and non_null.min() >= 0.0:
        return numeric * 100.0
    return numeric


def load_and_clean_data(
    data_dir: Path,
    explicit_file: Optional[Path] = None,
    log: Optional[Callable[[str], None]] = None,
) -> DataLoadResult:
    """Load CSV/Excel data, infer schema, and apply thorough data cleaning."""
    emit = log or (lambda msg: None)
    files = discover_data_files(data_dir, explicit_file)
    emit(f"  Found {len(files)} data file(s): {', '.join(f.name for f in files)}")

    loaded_frames: List[tuple[Path, pd.DataFrame]] = []
    for file_path in files:
        frame = _read_single_file(file_path)
        frame.columns = [_normalize_col_name(c) for c in frame.columns]
        loaded_frames.append((file_path, frame))
        emit(f"  Loaded '{file_path.name}' -> {len(frame):,} rows x {len(frame.columns)} columns")

    if len(loaded_frames) == 1:
        selected_files = [loaded_frames[0][0].name]
        df = loaded_frames[0][1].copy()
    else:
        base_cols = set(loaded_frames[0][1].columns)
        compatible = [item for item in loaded_frames if set(item[1].columns) == base_cols]
        if len(compatible) == len(loaded_frames):
            selected_files = [item[0].name for item in compatible]
            df = pd.concat([item[1] for item in compatible], ignore_index=True)
            emit(f"  Combined {len(compatible)} files with matching schemas ({len(df):,} total rows).")
        else:
            largest_path, largest_df = max(loaded_frames, key=lambda item: len(item[1]))
            selected_files = [largest_path.name]
            df = largest_df.copy()
            emit(
                f"  [WARN] Files have different schemas; analyzing largest file "
                f"'{largest_path.name}' ({len(df):,} rows)."
            )

    rows_before = len(df)
    missing_before = int(df.isna().sum().sum())
    actions: List[str] = []

    # 1. Trim whitespace on object/string columns & convert blank strings to NaN
    object_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
    for col in object_cols:
        cleaned = df[col].astype("string").str.strip()
        cleaned = cleaned.replace({"": pd.NA, "nan": pd.NA, "NaN": pd.NA, "None": pd.NA, "null": pd.NA, "N/A": pd.NA})
        df[col] = cleaned

    # 2. Detect canonical schema
    schema = detect_schema(df.columns.tolist())

    # 3. Standardize casing on low-cardinality categorical fields
    normalized_cols: List[str] = []
    for field_name in TITLE_CASE_FIELDS:
        col = schema.get(field_name)
        if col and col in df.columns:
            before_unique = int(df[col].dropna().nunique())
            df[col] = df[col].astype("string").str.title()
            after_unique = int(df[col].dropna().nunique())
            if after_unique < before_unique:
                normalized_cols.append(f"{col} ({before_unique} -> {after_unique} unique values)")
    if normalized_cols:
        actions.append(f"Standardized casing in: {', '.join(normalized_cols)}")
        emit(f"  Standardized text casing: {', '.join(normalized_cols)}")

    # 4. Drop exact duplicate rows
    exact_dupes = int(df.duplicated().sum())
    if exact_dupes > 0:
        df = df.drop_duplicates().reset_index(drop=True)
        actions.append(f"Removed {exact_dupes:,} exact duplicate row(s)")
        emit(f"  Removed {exact_dupes:,} exact duplicate row(s).")

    # 5. Parse date column
    date_col = schema.get("date")
    invalid_dates_dropped = 0
    if date_col:
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
        invalid_dates = int(df[date_col].isna().sum())
        if invalid_dates > 0:
            df = df.dropna(subset=[date_col]).reset_index(drop=True)
            invalid_dates_dropped = invalid_dates
            actions.append(f"Dropped {invalid_dates:,} row(s) with invalid/missing '{date_col}'")
            emit(f"  Dropped {invalid_dates:,} row(s) with invalid/missing '{date_col}'.")

    # 6. Coerce numeric columns
    for num_field in ("quantity", "unit_price", "revenue", "cost", "profit"):
        col = schema.get(num_field)
        if col:
            # Strip currency symbols or commas if stored as strings
            if pd.api.types.is_string_dtype(df[col]) or df[col].dtype == object:
                df[col] = (
                    df[col]
                    .astype("string")
                    .str.replace(r"[$,€£,\s]", "", regex=True)
                )
            df[col] = pd.to_numeric(df[col], errors="coerce")

    discount_col = schema.get("discount")
    discount_scaled = False
    if discount_col:
        raw_max = pd.to_numeric(df[discount_col], errors="coerce").dropna().max()
        df[discount_col] = _normalize_discount_series(df[discount_col])
        if raw_max is not None and pd.notna(raw_max) and raw_max <= 1.0:
            discount_scaled = True
            actions.append(f"Converted '{discount_col}' from decimal fraction to percentage (0-100%)")
        missing_disc = int(df[discount_col].isna().sum())
        if missing_disc > 0:
            df[discount_col] = df[discount_col].fillna(0.0)
            actions.append(f"Filled {missing_disc:,} missing '{discount_col}' value(s) with 0.0")

    # 7. Recalculate missing revenue / profit from related fields when possible
    qty_col = schema.get("quantity")
    price_col = schema.get("unit_price")
    rev_col = schema.get("revenue")
    cost_col = schema.get("cost")
    profit_col = schema.get("profit")

    recalculated_rev = 0
    if rev_col and qty_col and price_col:
        missing_rev_mask = df[rev_col].isna() & df[qty_col].notna() & df[price_col].notna()
        recalculated_rev = int(missing_rev_mask.sum())
        if recalculated_rev > 0:
            disc_factor = (1.0 - df[discount_col].fillna(0.0) / 100.0) if discount_col else 1.0
            df.loc[missing_rev_mask, rev_col] = (
                df.loc[missing_rev_mask, qty_col]
                * df.loc[missing_rev_mask, price_col]
                * (disc_factor.loc[missing_rev_mask] if discount_col else 1.0)
            ).round(2)
            actions.append(f"Recalculated {recalculated_rev:,} missing '{rev_col}' value(s) from quantity x unit_price x (1 - discount)")
            emit(f"  Recalculated {recalculated_rev:,} missing '{rev_col}' value(s).")
    elif not rev_col and qty_col and price_col:
        # Synthesize a revenue column if dataset only has qty & price
        disc_factor = (1.0 - df[discount_col].fillna(0.0) / 100.0) if discount_col else 1.0
        df["revenue"] = (df[qty_col] * df[price_col] * disc_factor).round(2)
        schema.fields["revenue"] = "revenue"
        rev_col = "revenue"
        actions.append("Derived 'revenue' column from quantity x unit_price")
        emit("  Derived 'revenue' column from quantity x unit_price.")

    recalculated_profit = 0
    if profit_col and rev_col and cost_col:
        missing_prof_mask = df[profit_col].isna() & df[rev_col].notna() & df[cost_col].notna()
        recalculated_profit = int(missing_prof_mask.sum())
        if recalculated_profit > 0:
            df.loc[missing_prof_mask, profit_col] = (
                df.loc[missing_prof_mask, rev_col] - df.loc[missing_prof_mask, cost_col]
            ).round(2)
            actions.append(f"Recalculated {recalculated_profit:,} missing '{profit_col}' value(s) from revenue - cost")
            emit(f"  Recalculated {recalculated_profit:,} missing '{profit_col}' value(s).")

    # 8. Handle remaining missing values
    filled_by_col: Dict[str, int] = {}
    for col in df.columns:
        na_count = int(df[col].isna().sum())
        if na_count == 0:
            continue
        if rev_col and col == rev_col:
            # Drop rows where revenue still cannot be determined
            df = df.dropna(subset=[rev_col]).reset_index(drop=True)
            actions.append(f"Dropped {na_count:,} row(s) with unrecoverable missing '{rev_col}'")
            emit(f"  Dropped {na_count:,} row(s) with unrecoverable missing '{rev_col}'.")
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            median_val = float(df[col].median()) if not df[col].dropna().empty else 0.0
            df[col] = df[col].fillna(median_val)
            filled_by_col[col] = na_count
        elif not pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].astype("string").fillna("Unknown")
            filled_by_col[col] = na_count

    if filled_by_col:
        details = ", ".join(f"{k} ({v})" for k, v in filled_by_col.items())
        actions.append(f"Imputed remaining missing values in: {details}")
        emit(f"  Imputed remaining missing values: {details}")

    # 9. Sort chronologically if a date column exists
    if date_col:
        df = df.sort_values(by=date_col).reset_index(drop=True)

    rows_after = len(df)
    missing_after = int(df.isna().sum().sum())

    if rows_after == 0:
        raise ValueError("Dataset is empty after cleaning. Check input data quality.")

    cleaning_report = {
        "source_files": selected_files,
        "rows_before": rows_before,
        "rows_after": rows_after,
        "rows_removed": rows_before - rows_after,
        "exact_duplicates_removed": exact_dupes,
        "invalid_dates_dropped": invalid_dates_dropped,
        "missing_values_before": missing_before,
        "missing_values_after": missing_after,
        "recalculated_revenue_rows": recalculated_rev,
        "recalculated_profit_rows": recalculated_profit,
        "discount_scaled_to_pct": discount_scaled,
        "imputed_columns": filled_by_col,
        "actions": actions or ["No major data quality issues detected."],
        "detected_schema": schema.to_dict(),
    }

    emit(
        f"  Cleaning complete: {rows_before:,} -> {rows_after:,} rows "
        f"({missing_before:,} -> {missing_after:,} missing cells)."
    )
    return DataLoadResult(
        df=df,
        source_files=selected_files,
        schema=schema,
        cleaning_report=cleaning_report,
    )
