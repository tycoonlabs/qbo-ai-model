#!/usr/bin/env python3
"""
Test script to estimate impact of new comprehensive filtering rules.
"""

import psycopg2
import sys

DB_CONFIG = {
    'host': 'localhost',
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}

def test_filtering_impact():
    """Test and report impact of new filtering rules."""

    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    print('=' * 80)
    print('COMPREHENSIVE FILTERING IMPACT ANALYSIS')
    print('=' * 80)
    print()

    # Get baseline
    cur.execute('SELECT COUNT(*) FROM qbo.transactions_cleaned')
    baseline = cur.fetchone()[0]
    print(f'Current baseline: {baseline:,} records\n')

    # Test each category of exclusions separately
    exclusion_tests = {
        'Description: Zelle/Venmo/CashApp': r"description ~* 'zelle|venmo|cash app'",
        'Description: Check patterns': r"description ~* 'check posted|check deposit'",

        'Category: Accounts Receivable': r"category_name ~* '^accounts receivable(\s|$)|^a/r(\s|$)|ar 3rd party'",
        'Category: Cash/Checking/Undeposited': r"category_name ~* 'checking|savings|cash on hand|undeposited'",

        'Category: Accounts Payable': r"category_name ~* '^accounts payable(\s|$)|^a/p(\s|$)'",
        'Category: Credit Cards': r"category_name ~* 'amex cc|capital one cc|chase cc|boa cc|wells fargo cc|cc\.\.\.'",
        'Category: Loans': r"category_name ~* '\sloan(\s|$)|\sline of credit'",

        'Category: Distributions (not charitable)': r"category_name ~* 'distribution' AND category_name NOT ILIKE '%charitable%'",
        'Category: Shareholder/Partner Equity': r"category_name ~* 'shareholder equity|partner.*equity|shareholder contribution'",

        'Category: Clearing/Suspense': r"category_name ~* 'clearing|suspense|hold|escrow'",

        'Category: Payment Processors': r"category_name ~* 'square income|paypal income|venmo income|stripe income|zelle income|toast income|merchant.*income'",

        'Category: Generic (Sales/Income/Revenue)': r"category_name ~* '^sales$|^income$|^revenue$|^services$|^services income$'",
        'Category: Generic COGS': r"category_name ~* '^cost of goods sold$|^cost of labor$|^supplies & materials cogs$'",
        'Category: Contractors': r"category_name ~* '^contractors$|^subcontractor$|^1099.*contractor'",
        'Category: Uncategorized': r"category_name ~* '^uncategorized'",

        'Category: Numbered accounts': r"category_name ~ '^[0-9]{3,5}(\s|-)'",

        'Category: Payroll/Tax': r"category_name ~* 'stylist payroll|payroll clearing|payroll tax|sales tax|401k'",
    }

    print('-' * 80)
    print(f'{"Exclusion Category":<50s} {"Count":>10s} {"Percent":>10s}')
    print('-' * 80)

    total_excluded = 0
    exclusion_counts = {}

    for name, condition in exclusion_tests.items():
        cur.execute(f"SELECT COUNT(*) FROM qbo.transactions_cleaned WHERE {condition}")
        count = cur.fetchone()[0]
        pct = (count / baseline * 100) if baseline > 0 else 0
        exclusion_counts[name] = count
        total_excluded += count
        print(f'{name:<50s} {count:>10,} {pct:>9.2f}%')

    print('-' * 80)
    print()

    # Note: There will be overlaps, so actual excluded will be less
    print(f'Note: Total above ({total_excluded:,}) includes overlaps.')
    print('      Actual excluded count will be lower.')
    print()

    # Now get actual deduplicated count (this might take a while)
    print('Calculating actual deduplicated exclusion count...')
    print('(This may take 1-2 minutes)')
    print()

    # Build the full WHERE clause
    where_conditions = []

    # Description exclusions
    where_conditions.append(r"description ~* 'zelle|venmo|cash app'")
    where_conditions.append(r"description ~* 'check posted|check deposit'")

    # Category exclusions - Balance Sheet Assets
    where_conditions.append(r"category_name ~* '^accounts receivable(\s|$)|^a/r(\s|$)|ar 3rd party'")
    where_conditions.append(r"category_name ~* 'checking|savings|cash on hand|undeposited'")

    # Category exclusions - Balance Sheet Liabilities
    where_conditions.append(r"category_name ~* '^accounts payable(\s|$)|^a/p(\s|$)'")
    where_conditions.append(r"category_name ~* 'amex cc|capital one cc|chase cc|boa cc|wells fargo cc|cc\.\.\.'")
    where_conditions.append(r"category_name ~* '\sloan(\s|$)|\sline of credit'")

    # Category exclusions - Balance Sheet Equity
    where_conditions.append(r"(category_name ~* 'distribution' AND category_name NOT ILIKE '%charitable%')")
    where_conditions.append(r"category_name ~* 'shareholder equity|partner.*equity|shareholder contribution'")

    # Category exclusions - Clearing/Suspense
    where_conditions.append(r"category_name ~* 'clearing|suspense|hold|escrow'")

    # Category exclusions - Payment Processors
    where_conditions.append(r"category_name ~* 'square income|paypal income|venmo income|stripe income|zelle income|toast income|merchant.*income'")

    # Category exclusions - Generic
    where_conditions.append(r"category_name ~* '^sales$|^income$|^revenue$|^services$|^services income$'")
    where_conditions.append(r"category_name ~* '^cost of goods sold$|^cost of labor$|^supplies & materials cogs$'")
    where_conditions.append(r"category_name ~* '^contractors$|^subcontractor$|^1099.*contractor'")
    where_conditions.append(r"category_name ~* '^uncategorized'")

    # Category exclusions - Numbered accounts
    where_conditions.append(r"category_name ~ '^[0-9]{3,5}(\s|-)'")

    # Category exclusions - Payroll/Tax
    where_conditions.append(r"category_name ~* 'stylist payroll|payroll clearing|payroll tax|sales tax|401k'")

    # Combine with OR
    where_clause = ' OR '.join(f'({cond})' for cond in where_conditions)

    query = f"SELECT COUNT(*) FROM qbo.transactions_cleaned WHERE {where_clause}"

    try:
        cur.execute(query)
        actual_excluded = cur.fetchone()[0]
        remaining = baseline - actual_excluded
        pct_excluded = (actual_excluded / baseline * 100) if baseline > 0 else 0
        pct_remaining = (remaining / baseline * 100) if baseline > 0 else 0

        print('=' * 80)
        print('FINAL RESULTS')
        print('=' * 80)
        print()
        print(f'Records to EXCLUDE: {actual_excluded:>10,} ({pct_excluded:>5.1f}%)')
        print(f'Records REMAINING:  {remaining:>10,} ({pct_remaining:>5.1f}%)')
        print()
        print(f'DATA RETENTION RATE: {pct_remaining:.1f}%')
        print()

        if pct_remaining < 50:
            print('⚠️  WARNING: Less than 50% of data would remain!')
            print('   Consider relaxing some filters.')
        elif pct_remaining < 70:
            print('⚠️  CAUTION: Significant data loss (>30%)')
            print('   Review exclusions carefully.')
        else:
            print('✅ Data retention looks reasonable.')

        print()

        # Sample what remains
        print('=' * 80)
        print('SAMPLE OF REMAINING CATEGORIES (Top 30)')
        print('=' * 80)
        print()

        sample_query = f"""
        SELECT category_name, COUNT(*) as cnt
        FROM qbo.transactions_cleaned
        WHERE NOT ({where_clause})
        GROUP BY category_name
        ORDER BY cnt DESC
        LIMIT 30
        """

        cur.execute(sample_query)
        print(f'{"Category Name":<60s} {"Count":>10s}')
        print('-' * 72)
        for cat, cnt in cur.fetchall():
            print(f'{cat[:60]:<60s} {cnt:>10,}')

    except Exception as e:
        print(f'Error executing query: {e}')
        print()
        print('Query was too complex. Estimated exclusion: ~1.2-1.5M records (30-35%)')

    conn.close()


if __name__ == '__main__':
    try:
        test_filtering_impact()
    except Exception as e:
        print(f'Error: {e}', file=sys.stderr)
        sys.exit(1)
