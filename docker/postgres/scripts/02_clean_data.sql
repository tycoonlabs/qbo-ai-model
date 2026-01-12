-- Data Cleaning SQL Script
-- This script performs data cleaning operations on the raw transactions table

-- Set search path
SET search_path TO qbo, public;

-- Start transaction
BEGIN;

-- Log start time
DO $$
BEGIN
    RAISE NOTICE 'Starting data cleaning at %', NOW();
END $$;

-- Step 1: Fix categories from Line JSON
-- Extract true category names from Line JSON where category is numeric
UPDATE qbo.transactions_raw
SET line_1_category = qbo.extract_category_from_line(line_1_account_id)
WHERE qbo.is_numeric_category(line_1_category)
  AND line_1_account_id IS NOT NULL
  AND line_1_account_id != ''
  AND qbo.extract_category_from_line(line_1_account_id) IS NOT NULL;

-- Log progress
DO $$
DECLARE
    fixed_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO fixed_count
    FROM qbo.transactions_raw
    WHERE qbo.is_numeric_category(line_1_category);

    RAISE NOTICE 'Step 1 complete: % numeric categories remaining', fixed_count;
END $$;

-- Step 2: Populate cleaned table
TRUNCATE TABLE qbo.transactions_cleaned;

INSERT INTO qbo.transactions_cleaned
SELECT
    t.*,
    -- category_corrected: Use extracted or original
    COALESCE(
        qbo.extract_category_from_line(t.line_1_account_id),
        t.line_1_category
    ) as category_corrected,
    -- category_consolidated: Will be populated later from mapping
    NULL as category_consolidated,
    -- combined_text: Description + Private Note
    CONCAT_WS(' ', t.line_1_description, t.private_note) as combined_text,
    -- is_excluded: Flag for exclusion based on patterns
    (
        -- Exclude deposits
        t.transaction_type = 'Deposit'
        -- Exclude withdrawals
        OR t.line_1_description ~* '\bwithdrawal\b'
        -- Exclude ATM transactions
        OR t.line_1_description ~* 'atm withdrawal'
        -- Exclude transfers
        OR t.line_1_description ~* '\btransfer\b|\btrnsfr\b'
        -- Exclude wire transactions
        OR t.line_1_description ~* 'incoming wire|wire out'
        -- Exclude "Ask Client" categories
        OR t.line_1_category ~* 'ask client'
    ) as is_excluded,
    -- exclusion_reason: Why was it excluded
    CASE
        WHEN t.transaction_type = 'Deposit' THEN 'Deposit transaction'
        WHEN t.line_1_description ~* '\bwithdrawal\b' THEN 'Withdrawal'
        WHEN t.line_1_description ~* 'atm withdrawal' THEN 'ATM withdrawal'
        WHEN t.line_1_description ~* '\btransfer\b|\btrnsfr\b' THEN 'Transfer'
        WHEN t.line_1_description ~* 'incoming wire|wire out' THEN 'Wire transaction'
        WHEN t.line_1_category ~* 'ask client' THEN 'Ask Client category'
        ELSE NULL
    END as exclusion_reason,
    -- cleaned_at
    NOW() as cleaned_at
FROM qbo.transactions_raw t;

-- Create index on cleaned table
CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_category ON qbo.transactions_cleaned(category_corrected);
CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_excluded ON qbo.transactions_cleaned(is_excluded);
CREATE INDEX IF NOT EXISTS idx_transactions_cleaned_combined_text ON qbo.transactions_cleaned
    USING gin(to_tsvector('english', combined_text));

-- Log progress
DO $$
DECLARE
    total_count INTEGER;
    excluded_count INTEGER;
    included_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO total_count FROM qbo.transactions_cleaned;
    SELECT COUNT(*) INTO excluded_count FROM qbo.transactions_cleaned WHERE is_excluded = TRUE;
    SELECT COUNT(*) INTO included_count FROM qbo.transactions_cleaned WHERE is_excluded = FALSE;

    RAISE NOTICE 'Step 2 complete: Populated cleaned table';
    RAISE NOTICE '  Total records: %', total_count;
    RAISE NOTICE '  Excluded: % (%.1f%%)', excluded_count, (excluded_count::FLOAT / total_count * 100);
    RAISE NOTICE '  Included: % (%.1f%%)', included_count, (included_count::FLOAT / total_count * 100);
END $$;

-- Step 3: Remove duplicates
-- Keep only the first occurrence of each duplicate
DELETE FROM qbo.transactions_cleaned
WHERE id IN (
    SELECT id
    FROM (
        SELECT
            id,
            ROW_NUMBER() OVER (
                PARTITION BY
                    line_1_description,
                    line_1_amount,
                    txn_date,
                    entity_ref_name
                ORDER BY loaded_at, id
            ) as rn
        FROM qbo.transactions_cleaned
        WHERE is_excluded = FALSE
    ) t
    WHERE rn > 1
);

-- Log progress
DO $$
DECLARE
    remaining_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO remaining_count FROM qbo.transactions_cleaned WHERE is_excluded = FALSE;
    RAISE NOTICE 'Step 3 complete: Removed duplicates, % records remaining', remaining_count;
END $$;

-- Step 4: Create category statistics
-- Analyze category distribution for consolidation
CREATE TEMPORARY TABLE category_stats AS
SELECT
    category_corrected,
    COUNT(*) as frequency,
    COUNT(*) * 100.0 / SUM(COUNT(*)) OVER () as percentage,
    STRING_AGG(DISTINCT line_1_description, ' | ' ORDER BY line_1_description LIMIT 3) as sample_descriptions
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
  AND category_corrected IS NOT NULL
GROUP BY category_corrected
ORDER BY frequency DESC;

-- Log top categories
DO $$
DECLARE
    cat_rec RECORD;
    counter INTEGER := 0;
BEGIN
    RAISE NOTICE 'Step 4 complete: Category statistics';
    RAISE NOTICE '  Top 20 categories:';

    FOR cat_rec IN
        SELECT category_corrected, frequency, percentage
        FROM category_stats
        LIMIT 20
    LOOP
        counter := counter + 1;
        RAISE NOTICE '    %. % - % records (%.1f%%)',
            counter, cat_rec.category_corrected, cat_rec.frequency, cat_rec.percentage;
    END LOOP;
END $$;

-- Step 5: Create quality report
CREATE TEMPORARY TABLE cleaning_report AS
SELECT
    'Total Raw Records' as metric,
    COUNT(*)::TEXT as value
FROM qbo.transactions_raw
UNION ALL
SELECT
    'Records After Cleaning',
    COUNT(*)::TEXT
FROM qbo.transactions_cleaned
UNION ALL
SELECT
    'Excluded Records',
    COUNT(*)::TEXT || ' (' ||
    ROUND(COUNT(*)::NUMERIC / (SELECT COUNT(*) FROM qbo.transactions_cleaned) * 100, 1) || '%)'
FROM qbo.transactions_cleaned
WHERE is_excluded = TRUE
UNION ALL
SELECT
    'Clean Records (for training)',
    COUNT(*)::TEXT
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
UNION ALL
SELECT
    'Unique Categories',
    COUNT(DISTINCT category_corrected)::TEXT
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
UNION ALL
SELECT
    'Numeric Categories Remaining',
    COUNT(*)::TEXT || ' (' ||
    ROUND(COUNT(*)::NUMERIC / (SELECT COUNT(*) FROM qbo.transactions_cleaned WHERE is_excluded = FALSE) * 100, 1) || '%)'
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
  AND qbo.is_numeric_category(category_corrected)
UNION ALL
SELECT
    'Missing Descriptions',
    COUNT(*)::TEXT
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
  AND (line_1_description IS NULL OR line_1_description = '')
UNION ALL
SELECT
    'Date Range',
    MIN(txn_date)::TEXT || ' to ' || MAX(txn_date)::TEXT
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE
UNION ALL
SELECT
    'Total Transaction Amount',
    '$' || ROUND(SUM(line_1_amount)::NUMERIC, 2)::TEXT
FROM qbo.transactions_cleaned
WHERE is_excluded = FALSE;

-- Display report
DO $$
DECLARE
    report_rec RECORD;
BEGIN
    RAISE NOTICE '';
    RAISE NOTICE '============================================================';
    RAISE NOTICE 'DATA CLEANING REPORT';
    RAISE NOTICE '============================================================';

    FOR report_rec IN SELECT * FROM cleaning_report LOOP
        RAISE NOTICE '  %: %', RPAD(report_rec.metric, 35), report_rec.value;
    END LOOP;

    RAISE NOTICE '============================================================';
END $$;

-- Commit transaction
COMMIT;

-- Analyze tables for query optimization
ANALYZE qbo.transactions_raw;
ANALYZE qbo.transactions_cleaned;

-- Final message
DO $$
BEGIN
    RAISE NOTICE '';
    RAISE NOTICE '✅ Data cleaning completed successfully at %', NOW();
    RAISE NOTICE '';
    RAISE NOTICE 'Next steps:';
    RAISE NOTICE '  1. Run category consolidation mapping';
    RAISE NOTICE '  2. Export clean data for ML pipeline';
    RAISE NOTICE '  3. Generate features using SQL queries';
END $$;
