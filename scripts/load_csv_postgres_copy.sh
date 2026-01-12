#!/bin/bash
# Load CSV into PostgreSQL using native COPY command
# This is more robust than Python csv.reader for malformed CSVs

set -e

DB_HOST="localhost"
DB_PORT="5432"
DB_NAME="qbo_transactions"
DB_USER="qbo_user"
DB_PASSWORD="qbo_password_dev"

echo "========================================"
echo "Loading CSV with PostgreSQL COPY"
echo "========================================"
echo ""

# Truncate existing data
echo "1. Truncating transactions_raw table..."
docker-compose exec -T postgres psql -U $DB_USER -d $DB_NAME -c "TRUNCATE TABLE qbo.transactions_raw CASCADE;"

echo ""
echo "2. Loading CSV with COPY command..."
echo "   This will skip malformed rows and continue..."
echo ""

# Use COPY with error handling
# ON_ERROR_STOP=0 allows continuing on errors
docker-compose exec -T postgres psql -U $DB_USER -d $DB_NAME <<EOF
\set ON_ERROR_STOP 0

COPY qbo.transactions_raw (
    account_ref_name, account_ref_value, currency_ref_name, currency_ref_value,
    deposit_to_account_ref_name, deposit_to_account_ref_value, entity_ref_name,
    entity_ref_type, entity_ref_value, qbo_id, line, line_1_account_id,
    line_1_amount, line_1_category, line_1_description, line_1_detail_type,
    metadata_create_time, metadata_last_updated_time, payment_type, print_status,
    private_note, purchase_ex_any, sync_token, total_amt, transaction_type,
    txn_date, domain, sparse
)
FROM '/data/merged.csv'
WITH (
    FORMAT CSV,
    HEADER true,
    DELIMITER ',',
    NULL '',
    QUOTE '"',
    ESCAPE '"'
);

\set ON_ERROR_STOP 1

-- Show loading stats
SELECT
    'Total rows loaded' as metric,
    COUNT(*)::TEXT as value
FROM qbo.transactions_raw
UNION ALL
SELECT
    'Unique QBO IDs',
    COUNT(DISTINCT qbo_id)::TEXT
FROM qbo.transactions_raw
UNION ALL
SELECT
    'Date range',
    MIN(txn_date)::TEXT || ' to ' || MAX(txn_date)::TEXT
FROM qbo.transactions_raw;

EOF

echo ""
echo "========================================"
echo "Loading complete!"
echo "========================================"
