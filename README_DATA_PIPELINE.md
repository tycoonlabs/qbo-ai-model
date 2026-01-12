# QuickBooks Transaction Data Pipeline

Automated pipeline for loading and cleaning QuickBooks transaction data for ML model training.

## Overview

This pipeline consists of three main components:

```
CSV File (merged.csv)
    ↓
[1] Load JSON → qbo.transactions_json (6.3M records)
    ↓
[2] Filter & Clean → qbo.transactions_cleaned (4.2M records)
    ↓
[3] Export Sample → qbo_10K_sample.csv
```

## Quick Start

### One-Command Full Pipeline

```bash
# Run complete pipeline (incremental load)
./scripts/run_data_pipeline.sh

# Run with full reload (drops existing tables)
./scripts/run_data_pipeline.sh --full-reload
```

### Individual Scripts

```bash
# 1. Load CSV into transactions_json table
python scripts/load_transactions_json.py --csv merged.csv --batch-size 5000

# 2. Create materialized view with filtering
python scripts/create_cleaned_view.py

# 3. Export random sample for analysis
python scripts/export_sample.py --size 10000

# 4. Refresh materialized view (after source data changes)
python scripts/create_cleaned_view.py --refresh-only
```

## Pipeline Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    DATA PIPELINE FLOW                        │
└─────────────────────────────────────────────────────────────┘

CSV File (merged.csv, 7M rows)
         ↓
[load_transactions_json.py]
         ↓
qbo.transactions_json (6.3M records)
         ↓
[create_cleaned_view.py]
         ↓
qbo.transactions_cleaned (4.2M records)
         ↓
[export_sample.py]
         ↓
qbo_10K_sample.csv (10K records)
```

## Scripts Reference

### `load_transactions_json.py`

Loads QuickBooks transaction data from CSV into PostgreSQL.

**Features:**
- Extracts JSON objects from CSV (ignores corrupted tabular structure)
- Parses both `AccountBasedExpenseLineDetail` and `DepositLineDetail` schemas
- Handles large CSV files (7M+ rows) with progress tracking
- Batch inserts for performance (configurable batch size)
- Stores full JSON as JSONB for advanced querying

**Usage:**
```bash
python scripts/load_transactions_json.py [OPTIONS]

Options:
  --csv PATH              Path to CSV file (default: merged.csv)
  --batch-size SIZE       Records per batch (default: 5000)
  --drop-existing         Drop existing table before loading
  -h, --help             Show help message
```

**Output:**
- Table: `qbo.transactions_json`
- Indexes: description, category_name, amount, detail_type, line_json
- Load stats: total rows, JSON found, records loaded, duration

**Example:**
```bash
# Load with default settings
python scripts/load_transactions_json.py

# Load with custom batch size
python scripts/load_transactions_json.py --batch-size 10000

# Full reload (drops existing data)
python scripts/load_transactions_json.py --drop-existing
```

### `create_cleaned_view.py`

Creates materialized view with filtered, ML-ready data focused on common operating expenses/revenues.

**Comprehensive Filtering Rules:**

1. **Data Quality:** Must have non-empty `description` and `category_name`

2. **Description Filters - Banking Operations:**
   - Check patterns, deposits, withdrawals, transfers, wires

3. **Description Filters - Payment Apps:**
   - Zelle, Venmo, Cash App transactions

4. **Category Filters - Balance Sheet Assets:**
   - Accounts Receivable, A/R, AR 3rd Party
   - Checking, Savings, Cash on Hand, Undeposited Funds

5. **Category Filters - Balance Sheet Liabilities:**
   - Accounts Payable, A/P
   - Credit Cards (Amex CC, Capital One CC, Chase CC, etc.)
   - Loans, Lines of Credit

6. **Category Filters - Balance Sheet Equity:**
   - Distributions (Shareholder/Partner/Owner, excluding charitable)
   - Shareholder/Partner Contributions

7. **Category Filters - Clearing/Suspense:**
   - Payroll Clearing, Square Clearing, Clearing Accounts
   - Suspense, Account Hold, PayPal Hold, Escrow

8. **Category Filters - Payment Processors:**
   - Square Income, PayPal Income, Venmo Income, Stripe Income
   - Zelle Income, Toast Income, Shopify Income, etc.
   - Merchant Income, Bankcard Income, etc.

9. **Category Filters - Generic/Vague:**
   - Stand-alone: Sales, Income, Revenue, Services
   - Generic COGS: Cost of Goods Sold, Cost of Labor, Supplies & Materials COGS
   - Contractors, 1099 Contractors, Uncategorized

10. **Category Filters - Customer-Specific:**
    - Numbered accounts (e.g., "4001 Professional Services", "1099 Contractors")

11. **Category Filters - Payroll/Tax:**
    - Stylist Payroll, Payroll Expense, Payroll Tax
    - Sales Tax, 401(k)

**Goal:** Focus on operating expense/revenue categories that are common across businesses and useful for training a general-purpose ML model

**Usage:**
```bash
python scripts/create_cleaned_view.py [OPTIONS]

Options:
  --refresh-only         Only refresh existing view (don't recreate)
  -h, --help            Show help message
```

**Output:**
- Materialized View: `qbo.transactions_cleaned`
- Indexes: description, category_name, amount, detail_type, csv_row_number
- Statistics: records filtered, retention rate, unique categories
- Verification: ensures filtering rules are applied correctly

**Example:**
```bash
# Create new view
python scripts/create_cleaned_view.py

# Refresh existing view (after source data changes)
python scripts/create_cleaned_view.py --refresh-only
```

### `export_sample.py`

Exports random sample from cleaned data for analysis.

**Features:**
- Truly random sampling using PostgreSQL's `ORDER BY RANDOM()`
- Configurable sample size
- Calculates sample statistics (unique categories, amount distribution, etc.)
- Shows top categories in sample
- Compatible with Pandas for enhanced statistics

**Usage:**
```bash
python scripts/export_sample.py [OPTIONS]

Options:
  --size SIZE           Number of records to sample (default: 10000)
  --output PATH         Output CSV file path (default: qbo_{size}_sample.csv)
  -h, --help           Show help message
```

**Output:**
- CSV file with sampled records
- Statistics: unique categories, descriptions, amount distribution
- Top 10 categories in sample

**Example:**
```bash
# Export 10K sample (default)
python scripts/export_sample.py

# Export 50K sample to custom file
python scripts/export_sample.py --size 50000 --output my_analysis.csv

# Export 1K sample for quick testing
python scripts/export_sample.py --size 1000
```

### `run_data_pipeline.sh`

Master orchestration script that runs the complete pipeline.

**Features:**
- Runs all three steps sequentially
- Validates CSV file exists
- Handles errors gracefully
- Color-coded output for readability
- Exports sample automatically

**Usage:**
```bash
./scripts/run_data_pipeline.sh [OPTIONS]

Options:
  --full-reload         Drop and recreate all tables
```

**Environment Variables:**
```bash
# Customize via environment variables
export CSV_FILE="my_data.csv"
export BATCH_SIZE=10000
export SAMPLE_SIZE=20000

./scripts/run_data_pipeline.sh
```

## Database Schema

### Table: `qbo.transactions_json`

Source table containing all parsed JSON records.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL | Primary key |
| `csv_row_number` | INTEGER | Original CSV row number |
| `line_id` | TEXT | Transaction line ID from QuickBooks |
| `description` | TEXT | **Bank transaction description (ML input)** |
| `category_name` | TEXT | **Chart of Account category (ML target)** |
| `amount` | NUMERIC(15,2) | Transaction amount |
| `detail_type` | TEXT | AccountBasedExpense or DepositLine |
| `account_id` | TEXT | QuickBooks account ID |
| `billable_status` | TEXT | Billable/NotBillable |
| `tax_code` | TEXT | Tax code reference |
| `customer_name` | TEXT | Associated customer name |
| `customer_id` | TEXT | Customer ID |
| `class_name` | TEXT | QuickBooks class name |
| `class_id` | TEXT | Class ID |
| `entity_name` | TEXT | Entity name (deposits) |
| `entity_type` | TEXT | Entity type (CUSTOMER, VENDOR, etc.) |
| `entity_id` | TEXT | Entity ID |
| `payment_method` | TEXT | Payment method reference |
| `line_num` | INTEGER | Line number |
| `line_json` | JSONB | Full JSON for advanced queries |
| `loaded_at` | TIMESTAMP | Load timestamp |

**Indexes:**
- `idx_tj_description` on `description`
- `idx_tj_category` on `category_name`
- `idx_tj_amount` on `amount`
- `idx_tj_detail_type` on `detail_type`
- `idx_tj_line_json` on `line_json` (GIN)
- `idx_tj_csv_row` on `csv_row_number`

### Materialized View: `qbo.transactions_cleaned`

Filtered, ML-ready data (same schema as source table).

**Row Count:**
- Source: ~6.3M records
- Cleaned: ~2.7-3.5M records (estimated 40-55% retention with comprehensive filters)
- Filtered out: ~2.8-3.6M records (45-60%)

**Quality Guarantees:**
- ✓ All records have non-empty `description` and `category_name`
- ✓ No balance sheet accounts (A/R, A/P, checking, credit cards, loans, distributions)
- ✓ No payment processor categories (Square Income, PayPal Income, etc.)
- ✓ No generic/vague categories (Sales, Income, Contractors, Uncategorized)
- ✓ No customer-specific numbered accounts
- ✓ No "Ask Client" categories
- ✓ No check patterns, payment apps (Zelle, Venmo, Cash App)
- ✓ No clearing/suspense accounts
- ✓ Focused on common operating expense/revenue categories

## Data Quality Statistics

From the cleaned view (`qbo.transactions_cleaned`):

**Note:** Statistics will be updated after the comprehensive filtering completes. Expected:
- **Total Records:** ~2.7-3.5M (down from 4.2M previously)
- **Unique Categories:** ~8,000-12,000 (reduced from 20K due to filtering)
- **Unique Descriptions:** ~1.5-2M
- **Amount Range:** Varies by dataset
- **Average Amount:** ~$300-600

**Expected Top Categories:**
- Meals & Entertainment
- Office Supplies
- Professional Services
- Travel Expenses
- Advertising & Marketing
- Software & Technology
- Insurance

Run `python scripts/export_sample.py --size 10000` to get updated statistics.

## SQL Query Examples

### Basic Queries

```sql
-- Count all cleaned records
SELECT COUNT(*) FROM qbo.transactions_cleaned;

-- Top 10 categories by volume
SELECT
    category_name,
    COUNT(*) as count,
    AVG(amount) as avg_amount
FROM qbo.transactions_cleaned
GROUP BY category_name
ORDER BY count DESC
LIMIT 10;

-- Find all Amazon transactions
SELECT description, category_name, amount
FROM qbo.transactions_cleaned
WHERE description ILIKE '%amazon%'
LIMIT 20;
```

### Advanced Queries (Using JSONB)

```sql
-- Query JSON fields directly
SELECT
    description,
    category_name,
    line_json->>'Id' as transaction_id,
    line_json->'AccountBasedExpenseLineDetail'->'AccountRef'->>'value' as account_ref
FROM qbo.transactions_json
WHERE line_json @> '{"DetailType": "AccountBasedExpenseLineDetail"}'
LIMIT 10;

-- Find transactions with customer references
SELECT
    description,
    category_name,
    line_json->'AccountBasedExpenseLineDetail'->'CustomerRef'->>'name' as customer
FROM qbo.transactions_json
WHERE line_json @> '{"AccountBasedExpenseLineDetail": {"CustomerRef": {}}}'
LIMIT 20;
```

### ML Training Queries

```sql
-- Export training data (description → category)
COPY (
    SELECT description, category_name, amount
    FROM qbo.transactions_cleaned
    ORDER BY RANDOM()
) TO '/tmp/training_data.csv' WITH CSV HEADER;

-- Stratified sample (10K records, preserving class distribution)
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY category_name ORDER BY RANDOM()) as rn
    FROM qbo.transactions_cleaned
)
SELECT description, category_name, amount
FROM ranked
WHERE rn <= 100  -- Adjust to control sample size per category
LIMIT 10000;
```

## Maintenance

### Refresh Materialized View

When source data changes (e.g., new records loaded):

```bash
# Refresh view with new data
python scripts/create_cleaned_view.py --refresh-only
```

Or via SQL:

```sql
REFRESH MATERIALIZED VIEW qbo.transactions_cleaned;
```

### Monitor Table Sizes

```sql
-- Check table sizes
SELECT
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
FROM pg_tables
WHERE schemaname = 'qbo'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
```

### Vacuum and Analyze

After large loads:

```sql
VACUUM ANALYZE qbo.transactions_json;
ANALYZE qbo.transactions_cleaned;
```

## Troubleshooting

### Issue: Load is slow

**Solution:** Increase batch size

```bash
python scripts/load_transactions_json.py --batch-size 10000
```

### Issue: Out of memory

**Solution:** Decrease batch size or use Dask (see report)

```bash
python scripts/load_transactions_json.py --batch-size 1000
```

### Issue: Materialized view not updating

**Solution:** Refresh manually

```bash
python scripts/create_cleaned_view.py --refresh-only
```

### Issue: Database connection errors

**Solution:** Check PostgreSQL is running and credentials are correct

```bash
# Test connection
psql -h localhost -U qbo_user -d qbo_transactions -c "SELECT 1;"

# Update credentials in scripts/load_transactions_json.py
# and scripts/create_cleaned_view.py if needed
```

## Performance Benchmarks

**Environment:** MacBook Pro M1, 16GB RAM, PostgreSQL 14

| Operation | Records | Time | Rate |
|-----------|---------|------|------|
| CSV Load | 7.1M | ~23 min | ~5,000 rows/sec |
| View Creation | 4.2M | ~15 sec | N/A |
| View Refresh | 4.2M | ~12 sec | N/A |
| Sample Export (10K) | 10K | ~2 sec | N/A |

## Next Steps

After running the pipeline, proceed with:

1. **Phase 2: EDA and Preprocessing** (see `DATA_PREPARATION_FEASIBILITY_REPORT.md`)
   - Run full EDA pipeline
   - Analyze class distribution
   - Engineer features

2. **Phase 3: Model Development**
   - Implement baseline model
   - Train transformer model (DistilBERT)
   - Evaluate and tune

3. **Phase 4: Deployment**
   - Deploy to AWS SageMaker
   - Build API for categorization
   - Implement monitoring

## Support

For issues or questions:
1. Check troubleshooting section above
2. Review logs in terminal output
3. Verify database connection and table structure
4. Consult `DATA_PREPARATION_FEASIBILITY_REPORT.md` for detailed guidance
