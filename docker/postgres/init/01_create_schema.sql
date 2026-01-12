-- QBO Transactions Database Schema
-- This script creates the database schema for loading QuickBooks transaction data

-- Create schema for organization
CREATE SCHEMA IF NOT EXISTS qbo;

-- Set search path
SET search_path TO qbo, public;

-- Drop existing table if exists (for re-runs)
DROP TABLE IF EXISTS qbo.transactions_raw CASCADE;
DROP TABLE IF EXISTS qbo.transactions_cleaned CASCADE;
DROP TABLE IF EXISTS qbo.category_mapping CASCADE;
DROP TABLE IF EXISTS qbo.account_ref_catalog CASCADE;

-- Create raw transactions table (matches CSV structure exactly)
CREATE TABLE qbo.transactions_raw (
    -- Primary identifiers
    id SERIAL PRIMARY KEY,

    -- Account Reference
    account_ref_name TEXT,
    account_ref_value TEXT,

    -- Currency Reference
    currency_ref_name TEXT,
    currency_ref_value TEXT,

    -- Deposit Account Reference
    deposit_to_account_ref_name TEXT,
    deposit_to_account_ref_value TEXT,

    -- Entity Reference (vendor/customer)
    entity_ref_name TEXT,
    entity_ref_type TEXT,
    entity_ref_value TEXT,

    -- Transaction ID
    qbo_id TEXT,

    -- Line item data (JSON)
    line TEXT,  -- JSON string

    -- Line item extracted fields
    line_1_account_id TEXT,  -- May contain JSON
    line_1_amount NUMERIC(15, 2),
    line_1_category TEXT,  -- Target variable
    line_1_description TEXT,
    line_1_detail_type TEXT,

    -- Metadata
    metadata_create_time TIMESTAMP,
    metadata_last_updated_time TIMESTAMP,

    -- Transaction details
    payment_type TEXT,
    print_status TEXT,
    private_note TEXT,
    purchase_ex_any TEXT,

    -- Sync and totals
    sync_token TEXT,
    total_amt NUMERIC(15, 2),

    -- Transaction type and date
    transaction_type TEXT,
    txn_date DATE,

    -- Source
    domain TEXT,
    sparse TEXT,

    -- Loading metadata
    loaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    row_number INTEGER,  -- Original CSV row number

    -- Create index on key columns for performance
    CONSTRAINT unique_transaction UNIQUE (qbo_id, line_1_description, txn_date, total_amt)
);

-- Create indexes for common query patterns
CREATE INDEX idx_transactions_raw_category ON qbo.transactions_raw(line_1_category);
CREATE INDEX idx_transactions_raw_txn_date ON qbo.transactions_raw(txn_date);
CREATE INDEX idx_transactions_raw_description ON qbo.transactions_raw USING gin(to_tsvector('english', line_1_description));
CREATE INDEX idx_transactions_raw_entity ON qbo.transactions_raw(entity_ref_name);
CREATE INDEX idx_transactions_raw_amount ON qbo.transactions_raw(line_1_amount);
CREATE INDEX idx_transactions_raw_type ON qbo.transactions_raw(transaction_type);

-- Create cleaned transactions table (will be populated after cleaning)
CREATE TABLE qbo.transactions_cleaned (
    LIKE qbo.transactions_raw INCLUDING ALL,

    -- Additional cleaned fields
    category_corrected TEXT,  -- Category extracted from Line JSON
    category_consolidated TEXT,  -- Mapped to consolidated categories
    combined_text TEXT,  -- Description + Private Note
    is_excluded BOOLEAN DEFAULT FALSE,  -- Flagged for exclusion
    exclusion_reason TEXT,

    -- Cleaning metadata
    cleaned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create category mapping table
CREATE TABLE qbo.category_mapping (
    id SERIAL PRIMARY KEY,
    original_category TEXT NOT NULL,
    consolidated_category TEXT NOT NULL,
    frequency INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT unique_category_mapping UNIQUE (original_category)
);

-- Create AccountRef catalog table
CREATE TABLE qbo.account_ref_catalog (
    id SERIAL PRIMARY KEY,
    account_ref_id TEXT NOT NULL,
    account_ref_name TEXT NOT NULL,
    frequency INTEGER DEFAULT 0,
    sample_description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT unique_account_ref UNIQUE (account_ref_id)
);

-- Create function to extract category from Line JSON
CREATE OR REPLACE FUNCTION qbo.extract_category_from_line(line_json TEXT)
RETURNS TEXT AS $$
DECLARE
    category_name TEXT;
BEGIN
    -- Try to parse JSON and extract AccountRef.name
    BEGIN
        -- Handle dict-like string representation
        SELECT
            CASE
                WHEN line_json ~ 'AccountRef.*name' THEN
                    -- Extract using regex for "name": "value" pattern
                    (regexp_matches(line_json, '''name'':\s*''([^'']+)''', 'g'))[1]
                ELSE NULL
            END
        INTO category_name;

        RETURN category_name;
    EXCEPTION WHEN OTHERS THEN
        RETURN NULL;
    END;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- Create function to check if category is numeric
CREATE OR REPLACE FUNCTION qbo.is_numeric_category(category TEXT)
RETURNS BOOLEAN AS $$
BEGIN
    RETURN category ~ '^\d+\.?\d*$';
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- Grant permissions
GRANT USAGE ON SCHEMA qbo TO qbo_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA qbo TO qbo_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA qbo TO qbo_user;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA qbo TO qbo_user;

-- Create view for data quality checks
CREATE OR REPLACE VIEW qbo.data_quality_summary AS
SELECT
    COUNT(*) as total_records,
    COUNT(DISTINCT line_1_category) as unique_categories,
    COUNT(*) FILTER (WHERE qbo.is_numeric_category(line_1_category)) as numeric_categories,
    COUNT(*) FILTER (WHERE line_1_category IS NULL) as null_categories,
    COUNT(*) FILTER (WHERE line_1_description IS NULL OR line_1_description = '') as missing_descriptions,
    COUNT(*) FILTER (WHERE txn_date IS NULL) as missing_dates,
    COUNT(*) FILTER (WHERE transaction_type = 'Deposit') as deposits,
    COUNT(*) FILTER (WHERE transaction_type = 'Purchase') as purchases,
    COUNT(*) FILTER (WHERE line_1_description ~* 'deposit|withdrawal|transfer') as transfer_transactions,
    MIN(txn_date) as earliest_date,
    MAX(txn_date) as latest_date,
    AVG(line_1_amount) as avg_amount,
    SUM(line_1_amount) as total_amount
FROM qbo.transactions_raw;

-- Add comments for documentation
COMMENT ON TABLE qbo.transactions_raw IS 'Raw QuickBooks transaction data loaded from CSV';
COMMENT ON TABLE qbo.transactions_cleaned IS 'Cleaned and processed transaction data ready for ML';
COMMENT ON TABLE qbo.category_mapping IS 'Mapping from original to consolidated categories';
COMMENT ON TABLE qbo.account_ref_catalog IS 'Catalog of AccountRef ID to Name mappings';
COMMENT ON FUNCTION qbo.extract_category_from_line IS 'Extracts category name from Line JSON string';
COMMENT ON FUNCTION qbo.is_numeric_category IS 'Checks if category is a numeric value';
