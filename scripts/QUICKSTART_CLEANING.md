# Quick Start Guide - PostgreSQL Data Cleaning

## 3-Step Process

### Step 1: Verify Setup

```bash
# Test database connection and table structure
python scripts/test_postgres_connection.py
```

Expected output:
```
✓ Connection successful
✓ Raw table exists: 7,300,000 rows
✓ Cleaned table exists: 0 rows
✓ All required columns present
✓ All tests passed! Ready to run clean_postgres_data.py
```

### Step 2: Run Cleaning Pipeline

```bash
# Basic usage (recommended for first run)
python scripts/clean_postgres_data.py
```

You'll see progress bars like:
```
Reading & Cleaning: 100%|████████████| 7298600/7298600 [10:45<00:00, 11340.23rows/s]
```

### Step 3: Review Results

Check the report in `logs/postgres_cleaning_report.txt` or in the console output.

Key metrics to review:
- **Clean records**: Should be 70-75% of total
- **Unique categories**: Should be ~10-15K
- **Numeric categories remaining**: Should be <1%
- **Processing time**: ~15 min for 7.3M rows

## Common Commands

### Default Run
```bash
python scripts/clean_postgres_data.py
```

### Faster Processing (More Memory)
```bash
python scripts/clean_postgres_data.py --read-batch-size 20000 --write-batch-size 10000
```

### Resume Interrupted Run
```bash
python scripts/clean_postgres_data.py --resume
```

### Debug Mode
```bash
python scripts/clean_postgres_data.py --log-level DEBUG
```

## Quick Verification Queries

After cleaning, run these SQL queries:

```sql
-- 1. Check total counts
SELECT
    COUNT(*) as total,
    COUNT(*) FILTER (WHERE is_excluded = FALSE) as clean,
    COUNT(*) FILTER (WHERE is_excluded = TRUE) as excluded
FROM qbo.transactions_cleaned;

-- 2. Check exclusion breakdown
SELECT exclusion_reason, COUNT(*)
FROM qbo.transactions_cleaned
WHERE is_excluded = TRUE
GROUP BY exclusion_reason
ORDER BY COUNT(*) DESC;

-- 3. Top 20 categories
SELECT category_corrected, COUNT(*)
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
GROUP BY category_corrected
ORDER BY COUNT(*) DESC
LIMIT 20;

-- 4. Check numeric categories still remaining
SELECT COUNT(*)
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
  AND category_corrected ~ '^\d+\.?\d*$';
```

## What Gets Cleaned?

1. **Category Extraction**: Numeric categories → Real names from JSON
2. **Exclusions**: Deposits, withdrawals, transfers, ATM, wires, "Ask Client"
3. **Combined Text**: Description + Private Note
4. **Duplicates**: Removed based on (description, amount, date, entity)
5. **Indexes**: Created for fast queries

## Output Columns

| Column | Description |
|--------|-------------|
| `category_corrected` | Fixed category name |
| `combined_text` | Description + Note |
| `is_excluded` | TRUE if excluded |
| `exclusion_reason` | Why excluded |
| `cleaned_at` | Timestamp |

## Troubleshooting

| Problem | Solution |
|---------|----------|
| "Connection refused" | Start PostgreSQL: `brew services start postgresql` |
| "Out of memory" | Use `--read-batch-size 5000` |
| "Table doesn't exist" | Run schema creation SQL first |
| Slow performance | Increase batch sizes or check disk space |

## Next Steps

1. Run: `python scripts/clean_postgres_data.py`
2. Review: `logs/postgres_cleaning_report.txt`
3. Verify: Run the SQL queries above
4. Export: Ready for ML pipeline!

## Need Help?

- Check logs: `logs/postgres_cleaning.log`
- Run test: `python scripts/test_postgres_connection.py`
- Read full docs: `README_POSTGRES_CLEANING.md`
