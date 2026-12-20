"""Local Business Analyst Agent — main CLI orchestrator.

Pipeline:
  1. Load environment variables (.env) safely
  2. Discover, load, and clean CSV/Excel data from ./data
  3. Compute KPIs, trends, breakdowns, and statistical anomalies
  4. Render matplotlib charts saved to ./output/*.png
  5. Generate executive report via Gemini API (or offline fallback) -> ./output/report.md
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time
from typing import Optional

from dotenv import load_dotenv

from modules.analyzer import analyze_dataset
from modules.loader import load_and_clean_data
from modules.reporter import generate_executive_report
from modules.visualizer import generate_charts


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = BASE_DIR / "data"
DEFAULT_OUTPUT_DIR = BASE_DIR / "output"


def log(message: str) -> None:
    """Print timestamped console log line."""
    print(message, flush=True)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze CSV/Excel business data and generate charts + an executive report."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=None,
        help="Optional path to a specific CSV or Excel file to analyze instead of scanning ./data.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing input CSV/Excel files (default: ./data).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for generated charts and report.md (default: ./output).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Force offline rule-based report generation without calling the LLM API.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    start_time = time.perf_counter()
    args = parse_args(argv)

    # Load environment variables strictly from .env (never hardcoded)
    env_path = BASE_DIR / ".env"
    load_dotenv(dotenv_path=env_path)

    log("=" * 64)
    log("  BUSINESS ANALYST AGENT — Local Executive Reporting Pipeline")
    log("=" * 64)
    if env_path.exists():
        log(f"[Step 1/5] Loaded environment configuration from {env_path.name}")
    else:
        log("[Step 1/5] No .env file found — running with offline fallback if no env var is set.")

    try:
        # Step 2: Load & clean data
        log(f"\n[Step 2/5] Loading and cleaning data from {args.file or args.data_dir}...")
        load_result = load_and_clean_data(
            data_dir=args.data_dir,
            explicit_file=args.file,
            log=log,
        )

        # Step 3: Compute KPIs, trends & anomalies
        log("\n[Step 3/5] Computing KPIs, trends, and anomalies...")
        summary = analyze_dataset(
            df=load_result.df,
            schema=load_result.schema,
            cleaning_report=load_result.cleaning_report,
            log=log,
        )

        # Step 4: Generate charts
        log(f"\n[Step 4/5] Generating charts in {args.output_dir}...")
        charts = generate_charts(
            df=load_result.df,
            schema=load_result.schema,
            summary=summary,
            output_dir=args.output_dir,
            log=log,
        )
        if not charts:
            log("  [WARN] No charts were generated for the available columns.")

        # Step 5: Generate executive report
        log("\n[Step 5/5] Generating executive report...")
        report_path, mode = generate_executive_report(
            summary=summary,
            charts=charts,
            output_dir=args.output_dir,
            force_offline=args.offline,
            log=log,
        )

    except FileNotFoundError as exc:
        log(f"\n[ERROR] {exc}")
        return 1
    except ValueError as exc:
        log(f"\n[ERROR] Data error: {exc}")
        return 1
    except Exception as exc:
        log(f"\n[ERROR] Unexpected failure: {type(exc).__name__}: {exc}")
        return 1

    elapsed = time.perf_counter() - start_time
    log("\n" + "=" * 64)
    log(f"  DONE in {elapsed:.2f}s | Mode: {mode}")
    log(f"  Report : {report_path}")
    log(f"  Charts : {len(charts)} PNG file(s) saved to {args.output_dir}")
    log("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())
