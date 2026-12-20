# Business Analyst Agent

A clean, modular, local Python pipeline for Windows that turns raw CSV/Excel sales or business datasets into **executive-ready Markdown reports** and **publication-quality matplotlib charts** — with optional Google Gemini commentary and a full offline rule-based fallback.
![Revenue Trend](assets/revenue_trend.png)


---

## Architecture

```text
business-analyst-agent/
├── agent.py                  # Main CLI orchestrator (5-step pipeline)
├── modules/
│   ├── __init__.py
│   ├── loader.py             # CSV/Excel discovery, schema detection & data cleaning
│   ├── analyzer.py           # KPIs, MoM trends, breakdowns & IQR/Z-score anomaly detection
│   ├── visualizer.py         # Adaptive matplotlib charts saved to ./output/*.png
│   └── reporter.py           # Gemini API executive report + offline rule-based fallback
├── data/
│   └── sample_data.csv       # Realistic 2026 retail dataset (123 raw rows with duplicates/missing values/outliers)
├── output/                   # Generated charts (*.png) and executive report (report.md)
├── requirements.txt          # pandas, openpyxl, matplotlib, python-dotenv, google-genai
├── .env.example              # Template for API_KEY
├── .gitignore                # Ignores .env, venv/, __pycache__/, and generated outputs
├── run.bat                   # One-click Windows launcher
└── README.md
```

### Pipeline Flow

```text
./data/*.csv, *.xlsx
        │
        ▼
[1] .env Loader        ──► Reads API_KEY (optional) via python-dotenv
        │
        ▼
[2] modules/loader.py  ──► Normalizes headers & casing, removes duplicates,
        │                  recalculates missing revenue/profit, imputes nulls
        ▼
[3] modules/analyzer.py ─► Computes KPIs, monthly trends, category/region/product
        │                  breakdowns & IQR / Z-score anomalies (JSON summary)
        ▼
[4] modules/visualizer.py► Renders clean PNG charts into ./output/
        │
        ▼
[5] modules/reporter.py ─► Sends structured JSON summary to Gemini API
                           (or falls back seamlessly to offline rule-based report)
                           ──► ./output/report.md
```

> **Privacy & Security:** API keys are stored strictly in `.env` (git-ignored) and loaded via `python-dotenv`. Only the compact, aggregated JSON summary is sent to the LLM API — never raw CSV rows.

---

## Quick Start (Windows)

### 1. Prerequisites
- **Windows 10/11**
- **Python 3.10+** installed with **"Add Python to PATH"** checked (download from [python.org](https://www.python.org/downloads/)).

### 2. Optional: Configure LLM API Key
By default, the agent runs **completely offline** using its built-in rule-based executive report generator.

To enable AI-written executive commentary via Google Gemini:
1. Copy `.env.example` to `.env`:
   ```cmd
   copy .env.example .env
   ```
2. Edit `.env` and replace the placeholder with your real key:
   ```env
   API_KEY=your_real_gemini_api_key
   # Optional model override (default: gemini-2.5-flash)
   # LLM_MODEL=gemini-2.5-flash
   ```

*(If `API_KEY` is blank, invalid, left as the placeholder, or the network/API fails, the agent logs a warning and falls back gracefully to the offline report.)*

### 3. Run via `run.bat`
Simply **double-click `run.bat`** (or run it from Command Prompt/PowerShell).

`run.bat` automatically:
1. Detects Python (`python` or `py -3`).
2. Activates `.\venv` if present, or creates it automatically.
3. Checks whether dependencies are installed and runs `pip install -r requirements.txt` only if missing.
4. Executes `python agent.py`.
5. **Pauses** at the end so you can inspect logs or any errors.

### Optional CLI Flags
You can pass flags through `run.bat` or directly via `python agent.py`:

```cmd
run.bat --offline                         # Force offline mode even if API_KEY is set
run.bat --file data\my_sales.xlsx         # Analyze a specific CSV or Excel file
run.bat --data-dir C:\reports\q4          # Scan a custom input directory
run.bat --output-dir C:\reports\out       # Write report.md and PNG charts elsewhere
```

---

## Using Your Own Data

Drop any `.csv`, `.xlsx`, or `.xls` file into `./data/`. The schema detector automatically recognizes common business column aliases (case-insensitive):

| Role | Recognized Column Names |
| :--- | :--- |
| Revenue *(or auto-derived from `quantity × unit_price`)* | `revenue`, `total_sales`, `sales`, `net_sales`, `order_total`, `gross_sales`, `amount`, `total` |
| Date | `order_date`, `date`, `transaction_date`, `sale_date`, `invoice_date`, `created_at` |
| Order ID | `order_id`, `invoice_id`, `transaction_id`, `tx_id`, `id` |
| Customer | `customer_id`, `client_id`, `user_id`, `account_id`, `customer` |
| Category / Product | `category`, `product_category`, `department`, `segment`, `product`, `product_name`, `item`, `sku` |
| Region / Channel | `region`, `territory`, `country`, `state`, `channel`, `sales_channel`, `platform`, `source` |
| Quantity / Price / Discount | `quantity`, `qty`, `units`, `unit_price`, `price`, `discount_pct`, `discount` |
| Cost / Profit / Status | `cost`, `cogs`, `profit`, `net_profit`, `gross_profit`, `status`, `order_status` |

Charts whose required columns are absent are skipped gracefully, so minimal spreadsheets work out of the box.

---

## Generated Outputs

Running against the included `data/sample_data.csv` creates:

- `output/report.md` — Executive report with KPI table, cleaning audit, trends, breakdowns, anomaly callouts, embedded charts, and prioritized recommendations.
- `output/revenue_trend.png` — Monthly revenue bars, 3-month moving average, trend direction, and peak callout.
- `output/category_performance.png` — Revenue and profit comparison by product category.
- `output/top_products.png` — Top 10 products ranked by revenue.
- `output/regional_breakdown.png` — Revenue and share % across regions and sales channels.
- `output/anomaly_detection.png` — Order revenue scatter plot highlighting IQR / Z-score outliers.

### Sample Console Output

```text
================================================================
  BUSINESS ANALYST AGENT — Local Executive Reporting Pipeline
================================================================
[Step 1/5] No .env file found — running with offline fallback if no env var is set.

[Step 2/5] Loading and cleaning data from ...\data...
  Found 1 data file(s): sample_data.csv
  Loaded 'sample_data.csv' -> 123 rows x 15 columns
  Standardized text casing: region, channel, category, status
  Removed 3 exact duplicate row(s).
  Recalculated 1 missing 'revenue' value(s).
  Recalculated 1 missing 'profit' value(s).
  Imputed remaining missing values: region (1), channel (1), customer_id (1)
  Cleaning complete: 123 -> 120 rows (6 -> 0 missing cells).

[Step 3/5] Computing KPIs, trends, and anomalies...
  KPIs computed: Revenue=$52,028.16 | Orders=120 | AOV=$433.57
  Trend detected: Upward ...
  Anomalies detected: ... revenue outlier(s), 2 negative-profit order(s), 2 high-discount order(s).

[Step 4/5] Generating charts in ...\output...
  Saved chart: output/revenue_trend.png
  Saved chart: output/category_performance.png
  Saved chart: output/top_products.png
  Saved chart: output/regional_breakdown.png
  Saved chart: output/anomaly_detection.png

[Step 5/5] Generating executive report...
  Skipping LLM API (no valid API_KEY found in .env). Generating rule-based offline report...
  Saved report: output/report.md (mode: offline-rule-based)
```

### Sample Report Excerpt (`output/report.md`)

```markdown
## 2. Key Performance Indicators

| Metric | Value |
| :--- | ---: |
| Total Revenue | $52,028.16 |
| Total Orders | 120 |
| Average Order Value (AOV) | $433.57 |
| Total Profit | $20,724.16 |
| Profit Margin | 39.8% |
```

---

## Troubleshooting

- **`Python 3 was not found`:** Re-run the Python installer, select **Modify**, and enable **Add Python to environment variables**.
- **Excel `.xlsx` fails to read:** Make sure `openpyxl` is installed inside `venv` (`venv\Scripts\pip install openpyxl`).
- **Gemini API call fails:** Confirm your key in `.env` uses `API_KEY=...` (no quotes needed) and check internet access. The agent automatically falls back to offline mode so you still get a complete report.
