# Quick Start: Loading the 7.3M Row Dataset

## Prerequisites

1. **Install dependencies**:
```bash
pip install -r requirements_postgres_cleaning.txt
```

2. **Verify PostgreSQL is running**:
```bash
pg_isready
# Expected: /tmp:5432 - accepting connections
```

3. **Verify database exists**:
```bash
psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;"
```

## Step-by-Step Loading

### Step 1: Review Current State

```bash
cd /Users/zvikabadalov/workspaces/data/qbo-ai-model

# Check CSV file exists
ls -lh merged.csv

# Check current database state
psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;"
```

### Step 2: Run Robust Loader

```bash
# Basic usage (recommended for first run)
python3 scripts/load_csv_robust.py --csv merged.csv

# The script will:
# 1. Truncate the qbo.transactions_raw table
# 2. Count total rows in CSV
# 3. Process all 7.3M rows with progress bar
# 4. Generate detailed error report
# 5. Show final statistics
```

**Expected output**:
```
================================================================================
ROBUST CSV LOADER - STARTING
================================================================================
CSV file: merged.csv
Batch size: 5,000
Max columns: 1,000
Error log: errors.log

Truncating qbo.transactions_raw table...
Table truncated successfully
Counting rows in merged.csv...
Found 7,298,600 data rows
Starting CSV processing...

Loading: 100%|████████| 7.3M/7.3M [62:15<00:00, 1.95Krows/s] loaded: 6,850,234 errors: 63,075 skipped: 0

Writing error log to errors.log...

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

Detailed error log written to: errors.log

CSV loading completed successfully!
```

### Step 3: Verify Results

```bash
# Count loaded rows
psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;"

# Check date range
psql -U qbo_user -d qbo_transactions -c "
  SELECT
    MIN(txn_date) as earliest_transaction,
    MAX(txn_date) as latest_transaction,
    COUNT(*) as total_rows
  FROM qbo.transactions_raw;
"

# Check transaction types
psql -U qbo_user -d qbo_transactions -c "
  SELECT
    transaction_type,
    COUNT(*) as count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER(), 2) as percentage
  FROM qbo.transactions_raw
  GROUP BY transaction_type
  ORDER BY count DESC;
"
```

### Step 4: Review Error Log

```bash
# View error summary
head -50 errors.log

# Search for specific error types
grep "OVERSIZED ROWS" errors.log -A 20
grep "UNDERSIZED ROWS" errors.log -A 20
grep "PARSE ERRORS" errors.log -A 20
```

## Advanced Usage Examples

### Example 1: Larger Batch Size (Faster, More Memory)

```bash
python3 scripts/load_csv_robust.py \
  --csv merged.csv \
  --batch-size 10000
```

### Example 2: More Permissive Column Limit

```bash
# Allow rows with up to 2000 columns
python3 scripts/load_csv_robust.py \
  --csv merged.csv \
  --max-columns 2000
```

### Example 3: Append Mode (Don't Truncate)

```bash
# Useful for incremental loads
python3 scripts/load_csv_robust.py \
  --csv merged.csv \
  --no-truncate
```

### Example 4: Custom Error Log Location

```bash
python3 scripts/load_csv_robust.py \
  --csv merged.csv \
  --log-errors logs/load_errors_$(date +%Y%m%d_%H%M%S).log
```

### Example 5: Verbose Logging (Debug Mode)

```bash
python3 scripts/load_csv_robust.py \
  --csv merged.csv \
  --verbose
```

## Troubleshooting Common Issues

### Issue 1: "Module not found: psycopg2"

**Solution**:
```bash
pip install psycopg2-binary
```

### Issue 2: "Module not found: tqdm"

**Solution**:
```bash
pip install tqdm
```

### Issue 3: "Connection refused"

**Solution**:
```bash
# Check if PostgreSQL is running
brew services list | grep postgresql

# Start PostgreSQL if not running
brew services start postgresql@14

# Verify connection
psql -U qbo_user -d qbo_transactions
```

### Issue 4: "Permission denied" for table

**Solution**:
```bash
# Grant permissions
psql -U postgres -d qbo_transactions -c "
  GRANT ALL PRIVILEGES ON TABLE qbo.transactions_raw TO qbo_user;
  GRANT USAGE ON SCHEMA qbo TO qbo_user;
"
```

### Issue 5: Load is very slow

**Solutions**:
```bash
# Option 1: Increase batch size
python3 scripts/load_csv_robust.py --csv merged.csv --batch-size 10000

# Option 2: Drop indexes before loading (rebuild after)
psql -U qbo_user -d qbo_transactions -c "
  DROP INDEX IF EXISTS qbo.idx_transactions_raw_txn_date;
  DROP INDEX IF EXISTS qbo.idx_transactions_raw_category;
"

# Run loader...

# Rebuild indexes
psql -U qbo_user -d qbo_transactions -c "
  CREATE INDEX idx_transactions_raw_txn_date ON qbo.transactions_raw(txn_date);
  CREATE INDEX idx_transactions_raw_category ON qbo.transactions_raw(line_1_category);
"
```

### Issue 6: Out of memory

**Solution**:
```bash
# Reduce batch size
python3 scripts/load_csv_robust.py --csv merged.csv --batch-size 1000
```

## Monitoring Progress

### In Another Terminal During Loading

```bash
# Watch database row count
watch -n 10 'psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;" '

# Monitor PostgreSQL activity
psql -U qbo_user -d qbo_transactions -c "
  SELECT
    pid,
    now() - pg_stat_activity.query_start AS duration,
    query,
    state
  FROM pg_stat_activity
  WHERE datname = 'qbo_transactions' AND state != 'idle';
"
```

## Expected Performance

| Dataset Size | Batch Size | Expected Time | Memory Usage |
|--------------|-----------|---------------|--------------|
| 100K rows | 5,000 | ~1 min | ~100MB |
| 1M rows | 5,000 | ~8 min | ~200MB |
| 7.3M rows | 5,000 | ~60 min | ~500MB |
| 7.3M rows | 10,000 | ~45 min | ~800MB |

*Times are approximate and depend on:*
- Hardware (CPU, RAM, disk speed)
- Data quality (more errors = slower)
- Database configuration
- Network latency (if remote DB)

## Success Metrics

After loading, verify success:

```bash
# Calculate success rate
psql -U qbo_user -d qbo_transactions -c "
  WITH stats AS (
    SELECT COUNT(*) as loaded FROM qbo.transactions_raw
  )
  SELECT
    loaded,
    7298600 as total_in_csv,
    ROUND(loaded * 100.0 / 7298600, 2) as success_rate_pct
  FROM stats;
"
```

**Success criteria**:
- ✅ **≥90%**: Excellent - minimal data loss
- ✅ **80-90%**: Good - acceptable data loss
- ⚠️ **70-80%**: Fair - review error log
- ❌ **<70%**: Poor - investigate issues

## Next Steps After Loading

1. **Validate data quality**:
```bash
psql -U qbo_user -d qbo_transactions -c "SELECT * FROM qbo.data_quality_summary;"
```

2. **Check for duplicates**:
```bash
psql -U qbo_user -d qbo_transactions -c "
  SELECT
    qbo_id,
    line_1_description,
    txn_date,
    COUNT(*) as duplicate_count
  FROM qbo.transactions_raw
  GROUP BY qbo_id, line_1_description, txn_date
  HAVING COUNT(*) > 1
  LIMIT 10;
"
```

3. **Analyze transaction patterns**:
```bash
psql -U qbo_user -d qbo_transactions -c "
  SELECT
    DATE_TRUNC('month', txn_date) as month,
    COUNT(*) as transaction_count,
    SUM(total_amt) as total_amount
  FROM qbo.transactions_raw
  WHERE txn_date IS NOT NULL
  GROUP BY month
  ORDER BY month DESC
  LIMIT 12;
"
```

4. **Review error log for patterns**:
```bash
# Look for common error patterns
grep "Row" errors.log | head -20

# Count error types
grep "OVERSIZED ROWS" errors.log
grep "UNDERSIZED ROWS" errors.log
grep "PARSE ERRORS" errors.log
```

## Complete Example Session

```bash
# 1. Navigate to project
cd /Users/zvikabadalov/workspaces/data/qbo-ai-model

# 2. Verify prerequisites
ls merged.csv
psql -U qbo_user -d qbo_transactions -c "\dt qbo.*"

# 3. Run loader
python3 scripts/load_csv_robust.py --csv merged.csv

# 4. Wait for completion (~60 minutes)
# ... progress bar will show live updates ...

# 5. Verify results
psql -U qbo_user -d qbo_transactions -c "
  SELECT
    COUNT(*) as total_rows,
    COUNT(DISTINCT qbo_id) as unique_transactions,
    MIN(txn_date) as earliest,
    MAX(txn_date) as latest
  FROM qbo.transactions_raw;
"

# 6. Review errors
less errors.log

# 7. Done!
echo "Loading complete!"
```

## Getting Help

If you encounter issues:

1. **Check the error log**: `less errors.log`
2. **Enable verbose mode**: `--verbose` flag
3. **Review database logs**: Check PostgreSQL logs
4. **Reduce batch size**: Try `--batch-size 1000`
5. **Check disk space**: `df -h`
6. **Monitor memory**: `top` or `htop`

For specific errors, search the error message in:
- `ROBUST_LOADER_README.md` - Full documentation
- `LOADER_COMPARISON.md` - Comparison with original loader
- PostgreSQL documentation
