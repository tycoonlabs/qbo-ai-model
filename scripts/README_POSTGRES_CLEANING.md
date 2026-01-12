# PostgreSQL Data Cleaning Pipeline

This document explains how to use the Python-based data cleaning pipeline for QBO transaction data stored in PostgreSQL.

## Overview

The `clean_postgres_data.py` script replaces the SQL-based cleaning approach with a pure Python solution that:

1. Reads data in batches from `qbo.transactions_raw`
2. Applies cleaning operations in Python (JSON parsing, exclusions, deduplication)
3. Writes cleaned data to `qbo.transactions_cleaned`
4. Generates a comprehensive data quality report

## Prerequisites

### Required Python Packages

```bash
pip install pandas numpy psycopg2-binary tqdm
```

### Database Setup

Ensure PostgreSQL is running with:
- Database: `qbo_transactions`
- User: `qbo_user`
- Password: `qbo_password_dev`
- Schema: `qbo`
- Tables: `transactions_raw` (loaded), `transactions_cleaned` (empty/ready)

### Verify Setup

Run the test script first:

```bash
python scripts/test_postgres_connection.py
```

Expected output:
```
✓ Connection successful
✓ Raw table exists: 7,300,000 rows
✓ Cleaned table exists: 0 rows
✓ All required columns present
```

## Usage

### Basic Usage

```bash
python scripts/clean_postgres_data.py
```

This will:
- Read 10K rows at a time from `transactions_raw`
- Apply all cleaning rules
- Write 5K rows at a time to `transactions_cleaned`
- Remove duplicates
- Create indexes
- Generate a report

### Advanced Options

#### Custom Batch Sizes

```bash
# Larger batches for faster processing (more memory)
python scripts/clean_postgres_data.py --read-batch-size 20000 --write-batch-size 10000

# Smaller batches for limited memory
python scripts/clean_postgres_data.py --read-batch-size 5000 --write-batch-size 2000
```

#### Resume Mode

If the script was interrupted, use `--resume` to continue without truncating:

```bash
python scripts/clean_postgres_data.py --resume
```

#### Custom Database Connection

```bash
python scripts/clean_postgres_data.py \
  --host localhost \
  --port 5432 \
  --database qbo_transactions \
  --user qbo_user \
  --password your_password
```

#### Debug Mode

```bash
python scripts/clean_postgres_data.py --log-level DEBUG
```

### Full Command Reference

```
usage: clean_postgres_data.py [-h] [--host HOST] [--port PORT]
                              [--database DATABASE] [--user USER]
                              [--password PASSWORD]
                              [--read-batch-size READ_BATCH_SIZE]
                              [--write-batch-size WRITE_BATCH_SIZE]
                              [--resume]
                              [--log-level {DEBUG,INFO,WARNING,ERROR}]

Options:
  --host HOST           PostgreSQL host (default: localhost)
  --port PORT           PostgreSQL port (default: 5432)
  --database DATABASE   Database name (default: qbo_transactions)
  --user USER           Database user (default: qbo_user)
  --password PASSWORD   Database password (default: qbo_password_dev)
  --read-batch-size N   Rows to fetch at a time (default: 10000)
  --write-batch-size N  Rows to insert at a time (default: 5000)
  --resume              Keep existing data in cleaned table
  --log-level LEVEL     Logging level (default: INFO)
```

## Cleaning Operations

### 1. Category Correction

**Problem**: Some categories are numeric IDs instead of names.

**Solution**: Extract category name from `line_1_account_id` JSON:

```python
# Parses JSON like:
{
  "AccountBasedExpenseLineDetail": {
    "AccountRef": {
      "name": "Office Supplies"
    }
  }
}
```

**Output**: `category_corrected` field with proper category names.

### 2. Exclusion Rules

Records are flagged as excluded based on these rules:

| Rule | Field | Pattern | Reason |
|------|-------|---------|--------|
| Deposits | `transaction_type` | `= 'Deposit'` | Deposit transaction |
| Withdrawals | `line_1_description` | `\bwithdrawal\b` | Withdrawal |
| ATM | `line_1_description` | `atm withdrawal\|atm deposit` | ATM transaction |
| Transfers | `line_1_description` | `\btransfer\b\|\btrnsfr\b` | Transfer |
| Wires | `line_1_description` | `incoming wire\|wire out` | Wire transaction |
| Ask Client | `line_1_category` | `ask client` | Ask Client category |

**Output**:
- `is_excluded` (boolean)
- `exclusion_reason` (text)

### 3. Combined Text

Creates a combined text field for ML training:

```
combined_text = line_1_description + ' ' + private_note
```

### 4. Duplicate Removal

Removes duplicates based on:
- `line_1_description`
- `line_1_amount`
- `txn_date`
- `entity_ref_name`

Keeps the first occurrence (by `loaded_at`, `id`).

### 5. Indexing

Creates indexes for query performance:
- `category_corrected`
- `is_excluded`
- `txn_date`
- `combined_text` (full-text search)

## Output Schema

The `qbo.transactions_cleaned` table includes all original columns plus:

| Column | Type | Description |
|--------|------|-------------|
| `category_corrected` | TEXT | Category name (extracted from JSON if needed) |
| `category_consolidated` | TEXT | Mapped to consolidated categories (NULL initially) |
| `combined_text` | TEXT | Description + Private Note |
| `is_excluded` | BOOLEAN | True if flagged for exclusion |
| `exclusion_reason` | TEXT | Reason for exclusion |
| `cleaned_at` | TIMESTAMP | When this record was cleaned |

## Data Quality Report

After processing, the script generates a comprehensive report:

```
================================================================================
POSTGRESQL DATA CLEANING REPORT
================================================================================
Generated: 2025-10-06 14:30:00
Database: qbo_transactions @ localhost:5432

PROCESSING STATISTICS
--------------------------------------------------------------------------------
Total records processed:              7,298,600
Records written to cleaned:           7,298,600
Records excluded:                     2,145,800 ( 29.4%)
Clean records (for training):         5,152,800 ( 70.6%)
Duplicates removed:                      45,320
Processing time:                        645.23 seconds
Read batch size:                        10,000 rows
Write batch size:                        5,000 rows

EXCLUSIONS BY REASON
--------------------------------------------------------------------------------
  Deposit transaction                   1,450,200 ( 19.9%)
  Transfer                                485,300 (  6.7%)
  Withdrawal                              145,200 (  2.0%)
  ATM transaction                          42,100 (  0.6%)
  Wire transaction                         18,500 (  0.3%)
  Ask Client category                       4,500 (  0.1%)

CATEGORY STATISTICS
--------------------------------------------------------------------------------
Unique categories:                        12,456
Numeric categories fixed:                 85,420
Numeric categories remaining:              3,210
JSON parse errors:                           145

DATA QUALITY METRICS
--------------------------------------------------------------------------------
Retention rate:                            70.6%
Exclusion rate:                            29.4%
```

## Logs

All logs are saved to:
- `logs/postgres_cleaning.log` - Detailed processing log
- `logs/postgres_cleaning_report.txt` - Final data quality report

## Performance

Expected performance on typical hardware:

| Dataset Size | Read Batch | Write Batch | Processing Time | Memory Usage |
|--------------|------------|-------------|-----------------|--------------|
| 1M rows | 10K | 5K | ~2 min | ~500 MB |
| 5M rows | 10K | 5K | ~10 min | ~500 MB |
| 7.3M rows | 10K | 5K | ~15 min | ~500 MB |

### Performance Tips

1. **Increase batch sizes** for faster processing (if you have enough RAM)
2. **Disable indexes temporarily** if doing multiple runs:
   ```sql
   DROP INDEX IF EXISTS idx_transactions_cleaned_category_corrected;
   -- Re-create after final run
   ```
3. **Use SSD storage** for PostgreSQL data directory
4. **Tune PostgreSQL** for bulk operations:
   ```sql
   SET maintenance_work_mem = '1GB';
   SET work_mem = '256MB';
   ```

## Next Steps

After cleaning is complete:

1. **Verify data quality**:
   ```sql
   -- Check exclusion breakdown
   SELECT exclusion_reason, COUNT(*)
   FROM qbo.transactions_cleaned
   WHERE is_excluded = TRUE
   GROUP BY exclusion_reason
   ORDER BY COUNT(*) DESC;

   -- Check category distribution
   SELECT category_corrected, COUNT(*)
   FROM qbo.transactions_cleaned
   WHERE is_excluded = FALSE
   GROUP BY category_corrected
   ORDER BY COUNT(*) DESC
   LIMIT 50;

   -- Check numeric categories still remaining
   SELECT category_corrected, line_1_account_id, COUNT(*)
   FROM qbo.transactions_cleaned
   WHERE is_excluded = FALSE
     AND category_corrected ~ '^\d+\.?\d*$'
   GROUP BY category_corrected, line_1_account_id
   ORDER BY COUNT(*) DESC;
   ```

2. **Apply category consolidation mapping** (future step)

3. **Export clean data for ML pipeline**:
   ```bash
   python scripts/export_clean_data.py
   ```

## Troubleshooting

### Connection Errors

```
psycopg2.OperationalError: could not connect to server
```

**Solution**: Verify PostgreSQL is running and credentials are correct:
```bash
psql -h localhost -p 5432 -U qbo_user -d qbo_transactions
```

### Memory Errors

```
MemoryError: Unable to allocate array
```

**Solution**: Reduce batch sizes:
```bash
python scripts/clean_postgres_data.py --read-batch-size 5000 --write-batch-size 2000
```

### Slow Performance

**Check**:
1. PostgreSQL is running on local machine (not network)
2. Using SSD storage
3. Sufficient RAM available
4. No other heavy processes running

**Tune**:
- Increase batch sizes if you have RAM
- Disable indexes during initial load
- Vacuum and analyze tables after loading

### Missing Columns

```
KeyError: 'line_1_account_id'
```

**Solution**: Verify table schema matches expected structure:
```bash
python scripts/test_postgres_connection.py
```

## Comparison: SQL vs Python Approach

| Aspect | SQL (Old) | Python (New) |
|--------|-----------|--------------|
| JSON Parsing | Limited regex | Full JSON library |
| Error Handling | Basic | Comprehensive |
| Progress Tracking | None | Real-time with tqdm |
| Logging | PostgreSQL logs only | Structured Python logging |
| Flexibility | Rigid | Easy to modify |
| Testing | Manual queries | Unit testable |
| Debugging | Difficult | Easy with debugger |

## Support

For issues or questions:
1. Check logs in `logs/postgres_cleaning.log`
2. Review the data quality report
3. Run test script to verify setup
4. Check this README for common issues

## License

Internal use only - QBO AI Team
