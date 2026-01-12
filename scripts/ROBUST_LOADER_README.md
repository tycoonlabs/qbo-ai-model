# Extremely Robust CSV Loader for PostgreSQL

## Overview

The `load_csv_robust.py` script is designed to handle the full 7.3M row dataset with severe data quality issues. Unlike the original loader that stops at ~126K rows, this loader continues processing even on catastrophic errors.

## Key Features

### 1. Extreme Robustness
- **Handles ANY column count**: 1 to 10,000+ columns
- **Never stops on errors**: Continues processing no matter what
- **Always loads something**: Prefers incomplete data over no data
- **Individual row recovery**: If batch fails, retries row-by-row

### 2. Data Handling
- **Oversized rows (>28 cols)**: Takes first 28 columns, logs warning
- **Undersized rows (<28 cols)**: Pads with NULL, logs warning
- **Parse errors**: Returns row of NULLs but still attempts to load
- **Duplicates**: Automatically skipped with ON CONFLICT DO NOTHING

### 3. Error Tracking
- Counts: malformed rows, oversized, undersized, parse errors
- Logs first 10 examples of each error type
- Generates detailed error report

### 4. Performance
- Batch inserts with configurable size (default: 5,000)
- Progress bar with live statistics
- Commits after each batch

## Installation

```bash
# Install dependencies
pip install psycopg2-binary tqdm

# Or if you have a requirements.txt:
pip install -r requirements.txt
```

## Usage

### Basic Usage

```bash
# Load with default settings
python3 scripts/load_csv_robust.py --csv merged.csv
```

### Advanced Options

```bash
# Custom batch size and max columns
python3 scripts/load_csv_robust.py \
    --csv merged.csv \
    --batch-size 10000 \
    --max-columns 500 \
    --log-errors my_errors.log

# Append mode (don't truncate table)
python3 scripts/load_csv_robust.py \
    --csv merged.csv \
    --no-truncate

# Verbose logging
python3 scripts/load_csv_robust.py \
    --csv merged.csv \
    --verbose
```

### CLI Options

| Option | Default | Description |
|--------|---------|-------------|
| `--csv` | Required | CSV file to load |
| `--batch-size` | 5000 | Number of rows per batch insert |
| `--max-columns` | 1000 | Skip rows exceeding this column count (too corrupted) |
| `--log-errors` | errors.log | Path to detailed error log file |
| `--no-truncate` | False | Append mode (don't truncate table before loading) |
| `--verbose` | False | Enable debug-level logging |

## Output

### Console Output

```
================================================================================
ROBUST CSV LOADING COMPLETE
================================================================================
Total rows in CSV:              7,298,600
Successfully loaded:            6,850,234 (93.9%)
Duplicates skipped:             385,291 (5.3%)
Malformed (>28 cols):           45,123 (0.6%)
Malformed (<28 cols):           12,456 (0.2%)
Parse errors:                   5,496 (0.1%)
Skipped (too corrupted):        0 (0.0%)
================================================================================
SUCCESS: 93.9% of rows loaded successfully!
================================================================================
```

### Progress Bar

```
Loading: 100%|████████████| 7.3M/7.3M [15:23<00:00, 7.9Krows/s] loaded: 6,850,234 errors: 63,075 skipped: 0
```

### Error Log File

The error log (`errors.log` by default) contains:
- First 10 examples of oversized rows
- First 10 examples of undersized rows
- First 10 examples of parse errors
- First 10 examples of skipped rows
- Row numbers and data samples for debugging

## How It Differs from Original Loader

| Feature | Original | Robust |
|---------|----------|--------|
| **Stops on severe errors** | Yes | Never |
| **Handles >28 columns** | Truncates | Truncates + logs |
| **Handles <28 columns** | Pads | Pads + logs |
| **Parse errors** | Returns None | Returns NULLs |
| **Batch failures** | Aborts | Retries individually |
| **Error reporting** | Silent | Detailed |
| **Progress tracking** | Basic | Live stats |
| **Extremely corrupted rows** | Fails | Configurable skip |

## Database Configuration

The script connects to PostgreSQL using:

```python
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}
```

Modify these values in the script if your database configuration differs.

## Expected Table Schema

The script expects the `qbo.transactions_raw` table with 28 data columns + 1 row_number column:

1. account_ref_name
2. account_ref_value
3. currency_ref_name
4. currency_ref_value
5. deposit_to_account_ref_name
6. deposit_to_account_ref_value
7. entity_ref_name
8. entity_ref_type
9. entity_ref_value
10. qbo_id
11. line (JSON)
12. line_1_account_id
13. line_1_amount (NUMERIC)
14. line_1_category
15. line_1_description
16. line_1_detail_type
17. metadata_create_time (TIMESTAMP)
18. metadata_last_updated_time (TIMESTAMP)
19. payment_type
20. print_status
21. private_note
22. purchase_ex_any
23. sync_token
24. total_amt (NUMERIC)
25. transaction_type
26. txn_date (DATE)
27. domain
28. sparse
29. row_number (INTEGER)

## Troubleshooting

### Module Not Found Errors

```bash
# Install missing dependencies
pip install psycopg2-binary tqdm
```

### Connection Errors

- Verify PostgreSQL is running: `pg_isready`
- Check connection settings in script
- Verify user has write permissions on table

### Memory Issues

If loading a very large file causes memory issues:
- Reduce `--batch-size` (try 1000 or 500)
- The script uses streaming reads, so it shouldn't load entire file into memory

### Too Many Errors

If getting too many errors:
- Check CSV delimiter and quote character
- Verify CSV encoding (should be UTF-8)
- Review error log for patterns
- Consider adjusting `--max-columns` threshold

## Performance Tips

1. **Batch Size**:
   - Larger batches (10,000) = faster but more memory
   - Smaller batches (1,000) = slower but more robust

2. **Max Columns**:
   - Lower value (100) = skip more corrupted rows, faster
   - Higher value (10,000) = keep more rows, slower

3. **Database Tuning**:
   - Disable indexes before loading, rebuild after
   - Increase `work_mem` for better batch performance
   - Use `UNLOGGED` table for initial load (if data loss acceptable)

## Success Criteria

The loader is successful if:
- ≥90% of rows loaded (excellent)
- ≥80% of rows loaded (good)
- ≥70% of rows loaded (acceptable)

The goal is to load as close to 7.3M rows as possible, accepting that some rows may have incomplete data rather than being rejected entirely.

## Example Workflow

```bash
# 1. Ensure database is ready
psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;"

# 2. Run robust loader
python3 scripts/load_csv_robust.py --csv merged.csv --batch-size 5000

# 3. Check results
psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;"

# 4. Review error log
less errors.log

# 5. Verify data quality
psql -U qbo_user -d qbo_transactions -c "SELECT * FROM qbo.data_quality_summary;"
```

## Support

For issues or questions:
1. Check error log for specific failures
2. Review PostgreSQL logs for database errors
3. Try with `--verbose` flag for detailed logging
4. Reduce batch size if encountering memory issues
