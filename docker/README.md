# PostgreSQL Database Setup for QBO Transaction Data

This directory contains the Docker setup for running PostgreSQL database to handle the QBO transaction data processing pipeline.

## Why PostgreSQL?

We switched from CSV-based processing to PostgreSQL because:

1. **CSV Corruption**: Pandas could only read 1.43M of 7.3M rows (20%) due to malformed CSV structure
2. **Better Error Handling**: PostgreSQL's COPY command has robust error handling for malformed rows
3. **Efficient Processing**: SQL-based data cleaning is faster and more memory-efficient
4. **Data Quality**: Better handling of duplicates, NULL values, and data validation
5. **Scalability**: Can handle full 7.3M dataset without memory issues

## Architecture

```
docker-compose.yml          # Container orchestration
docker/
├── postgres/
│   ├── init/               # Initialization scripts (run on first startup)
│   │   └── 01_create_schema.sql   # Database schema creation
│   └── scripts/            # Operational scripts (manual execution)
│       └── 02_clean_data.sql      # Data cleaning SQL
scripts/
├── setup_database.sh       # Automated setup script
└── load_csv_to_postgres.py # CSV loader with error handling
```

## Quick Start

### 1. Start PostgreSQL Database

```bash
# Automated setup (recommended)
./scripts/setup_database.sh

# OR Manual setup
docker-compose up -d postgres
```

### 2. Load CSV Data

```bash
# Activate Python environment
source .venv/bin/activate

# Load the original CSV (7.3M rows)
python scripts/load_csv_to_postgres.py --csv merged.csv --batch-size 5000

# OR load the corrected CSV (1.43M rows with fixed categories)
python scripts/load_csv_to_postgres.py --csv merged_corrected.csv
```

**Loading Options:**
- `--csv FILE`: CSV file to load (default: merged.csv)
- `--batch-size N`: Rows per batch insert (default: 5000)
- `--no-skip-errors`: Fail on first error instead of skipping

**Expected Output:**
```
Loading CSV from: merged.csv
CSV has 28 columns
Processing 7,298,600 rows...
Loading CSV: 100%|████████| 7298600/7298600 [15:30<00:00, 7847.23it/s]
============================================================
CSV LOADING COMPLETE
============================================================
Total rows processed: 7,298,600
Successfully loaded: 6,850,234 (93.9%)
Duplicate rows: 385,291 (5.3%)
Error rows: 63,075 (0.9%)
============================================================
```

### 3. Run Data Cleaning

```bash
# Execute cleaning SQL script
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -f /scripts/02_clean_data.sql
```

**Cleaning Operations:**
1. Fix numeric categories by extracting from Line JSON
2. Apply exclusion rules (deposits, withdrawals, transfers)
3. Remove duplicates
4. Create combined text fields
5. Generate data quality report

## Database Schema

### Tables

#### `qbo.transactions_raw`
Raw transaction data loaded directly from CSV.

**Key Columns:**
- `id`: Auto-generated primary key
- `qbo_id`: QuickBooks transaction ID
- `line_1_category`: Original category (may be numeric/incorrect)
- `line_1_description`: Transaction description
- `line_1_amount`: Transaction amount
- `line`: JSON string with full transaction details
- `txn_date`: Transaction date
- `row_number`: Original CSV row number

#### `qbo.transactions_cleaned`
Cleaned and processed transactions ready for ML.

**Additional Columns:**
- `category_corrected`: Fixed category (extracted from Line JSON if needed)
- `category_consolidated`: Mapped to consolidated categories
- `combined_text`: Description + Private Note
- `is_excluded`: Boolean flag for exclusion
- `exclusion_reason`: Why excluded

#### `qbo.category_mapping`
Mapping from original to consolidated categories.

#### `qbo.account_ref_catalog`
AccountRef ID to Name mappings extracted from Line JSON.

### Functions

#### `qbo.extract_category_from_line(line_json TEXT)`
Extracts category name from Line JSON string.

```sql
SELECT qbo.extract_category_from_line(line) FROM qbo.transactions_raw LIMIT 5;
```

#### `qbo.is_numeric_category(category TEXT)`
Checks if category is a numeric value (data quality issue).

```sql
SELECT COUNT(*) FROM qbo.transactions_raw
WHERE qbo.is_numeric_category(line_1_category);
```

### Views

#### `qbo.data_quality_summary`
Real-time data quality metrics.

```sql
SELECT * FROM qbo.data_quality_summary;
```

## Common Operations

### Accessing PostgreSQL Shell

```bash
# Direct psql access
docker-compose exec postgres psql -U qbo_user -d qbo_transactions

# Run SQL file
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -f /scripts/query.sql

# Run single query
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -c "SELECT COUNT(*) FROM qbo.transactions_raw;"
```

### Python Connection

```python
import psycopg2

conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='qbo_transactions',
    user='qbo_user',
    password='qbo_password_dev'
)

cursor = conn.cursor()
cursor.execute("SELECT COUNT(*) FROM qbo.transactions_raw")
print(cursor.fetchone())
```

### Using pgAdmin (Web UI)

1. Start pgAdmin: `docker-compose up -d pgadmin`
2. Open: http://localhost:5050
3. Login:
   - Email: `admin@qbo.local`
   - Password: `admin`
4. Add Server:
   - Host: `postgres` (Docker network name)
   - Port: `5432`
   - Database: `qbo_transactions`
   - Username: `qbo_user`
   - Password: `qbo_password_dev`

### Data Quality Checks

```sql
-- Check loading progress
SELECT COUNT(*) as total_rows FROM qbo.transactions_raw;

-- Check for numeric categories
SELECT COUNT(*) as numeric_categories
FROM qbo.transactions_raw
WHERE qbo.is_numeric_category(line_1_category);

-- Category distribution
SELECT
    line_1_category,
    COUNT(*) as frequency,
    ROUND(COUNT(*)::NUMERIC / SUM(COUNT(*)) OVER () * 100, 2) as percentage
FROM qbo.transactions_raw
GROUP BY line_1_category
ORDER BY frequency DESC
LIMIT 20;

-- Exclusion statistics
SELECT
    exclusion_reason,
    COUNT(*) as count
FROM qbo.transactions_cleaned
WHERE is_excluded = TRUE
GROUP BY exclusion_reason
ORDER BY count DESC;

-- Clean records summary
SELECT
    COUNT(*) as total_clean_records,
    COUNT(DISTINCT category_corrected) as unique_categories,
    MIN(txn_date) as earliest_date,
    MAX(txn_date) as latest_date
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE;
```

### Exporting Data

```bash
# Export clean data to CSV
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -c \
  "COPY (SELECT * FROM qbo.transactions_cleaned WHERE is_excluded = FALSE) TO STDOUT WITH CSV HEADER" \
  > data/processed/transactions_cleaned.csv

# Export category mapping
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -c \
  "COPY qbo.category_mapping TO STDOUT WITH CSV HEADER" \
  > data/processed/category_mapping_postgres.csv
```

## Maintenance

### Viewing Logs

```bash
# Follow all logs
docker-compose logs -f

# PostgreSQL only
docker-compose logs -f postgres

# Last 100 lines
docker-compose logs --tail=100 postgres
```

### Database Backup

```bash
# Backup entire database
docker-compose exec postgres pg_dump -U qbo_user qbo_transactions > backup.sql

# Backup specific table
docker-compose exec postgres pg_dump -U qbo_user -t qbo.transactions_raw qbo_transactions > transactions_raw_backup.sql

# Restore backup
cat backup.sql | docker-compose exec -T postgres psql -U qbo_user qbo_transactions
```

### Performance Optimization

```bash
# Analyze tables (update statistics)
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -c "ANALYZE qbo.transactions_raw;"

# Vacuum database (reclaim storage)
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -c "VACUUM ANALYZE;"

# Check table sizes
docker-compose exec postgres psql -U qbo_user -d qbo_transactions -c "
  SELECT
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
  FROM pg_tables
  WHERE schemaname = 'qbo'
  ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
"
```

### Stopping and Cleanup

```bash
# Stop containers (keep data)
docker-compose down

# Stop and remove all data
docker-compose down -v

# Remove only pgAdmin data
docker volume rm qbo-ai-model_pgadmin_data

# Remove only PostgreSQL data
docker volume rm qbo-ai-model_postgres_data
```

## Troubleshooting

### Connection Refused

**Problem:** Can't connect to PostgreSQL

**Solutions:**
1. Check if container is running: `docker-compose ps`
2. Wait for PostgreSQL to be ready: `docker-compose exec postgres pg_isready`
3. Check logs: `docker-compose logs postgres`
4. Restart: `docker-compose restart postgres`

### Out of Memory

**Problem:** PostgreSQL runs out of memory

**Solutions:**
1. Increase Docker memory limit (Docker Desktop → Settings → Resources)
2. Reduce batch size: `--batch-size 1000`
3. Optimize PostgreSQL config in `docker-compose.yml`

### Slow Loading

**Problem:** CSV loading is very slow

**Solutions:**
1. Increase batch size: `--batch-size 10000`
2. Drop indexes before loading, recreate after
3. Disable fsync (only for initial load): Add `-c fsync=off` to postgres command

### Duplicate Key Errors

**Problem:** Duplicate key violations during loading

**Solutions:**
1. Truncate table first: `TRUNCATE qbo.transactions_raw CASCADE;`
2. The loader uses `ON CONFLICT DO NOTHING` to skip duplicates
3. Check uniqueness constraint if needed

## Connection Information

- **PostgreSQL Host:** localhost
- **PostgreSQL Port:** 5432
- **Database Name:** qbo_transactions
- **Username:** qbo_user
- **Password:** qbo_password_dev (change in production!)
- **pgAdmin URL:** http://localhost:5050

## Security Notes

⚠️ **Important:** This setup uses default credentials for development.

**For production:**
1. Change all passwords in `docker-compose.yml`
2. Use environment variables or secrets management
3. Enable SSL/TLS connections
4. Restrict network access
5. Set up proper backup strategy

## Next Steps

After loading and cleaning data:

1. **Update ML Pipeline:** Modify `scripts/data_cleaning.py` to use PostgreSQL as source
2. **Feature Engineering:** Use SQL for efficient feature generation
3. **Model Training:** Export clean data for training
4. **Monitoring:** Set up data quality monitoring queries

## References

- [PostgreSQL Documentation](https://www.postgresql.org/docs/)
- [Docker Compose Documentation](https://docs.docker.com/compose/)
- [psycopg2 Documentation](https://www.psycopg.org/docs/)
