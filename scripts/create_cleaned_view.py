#!/usr/bin/env python3
"""
Create materialized view qbo.transactions_cleaned with filtered, ML-ready data.

This view applies comprehensive business rules to exclude:
1. Records missing description or category
2. Generic banking operations (deposits, withdrawals, transfers, wires, checks)
3. Payment app transactions (Zelle, Venmo, Cash App)
4. Balance sheet accounts:
   - Assets: Accounts Receivable, Checking, Savings, Undeposited Funds
   - Liabilities: Accounts Payable, Credit Cards, Loans, Lines of Credit
   - Equity: Distributions, Shareholder/Partner Contributions
5. Clearing/Suspense accounts (Payroll Clearing, Account Hold, Escrow)
6. Payment processor categories (Square Income, PayPal Income, etc.)
7. Generic/vague categories (Sales, Income, Contractors, Uncategorized)
8. Numbered account codes (customer-specific COA numbering)

The goal is to focus on operating expense/revenue categories that are:
- Common across most businesses
- Useful for training a general-purpose ML model
- Not customer-specific balance sheet movements

Usage:
    python scripts/create_cleaned_view.py [--refresh-only]
"""

import psycopg2
import logging
import argparse
import sys
from datetime import datetime

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Database configuration
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'qbo_transactions',
    'user': 'qbo_user',
    'password': 'qbo_password_dev'
}


def create_materialized_view(conn, refresh_only=False):
    """
    Create or refresh materialized view qbo.transactions_cleaned.

    Parameters:
    -----------
    conn : psycopg2.connection
        Database connection
    refresh_only : bool
        If True, only refresh existing view (don't recreate)

    Returns:
    --------
    dict : Statistics about the view
    """
    logger.info("Creating materialized view qbo.transactions_cleaned...")

    with conn.cursor() as cur:
        # If refresh_only, just refresh and return
        if refresh_only:
            logger.info("Refreshing existing materialized view...")
            cur.execute("REFRESH MATERIALIZED VIEW qbo.transactions_cleaned")
            conn.commit()
            logger.info("✓ Materialized view refreshed")
            return get_view_stats(conn)

        # Drop existing view
        logger.info("Dropping existing materialized view if it exists...")
        cur.execute("DROP MATERIALIZED VIEW IF EXISTS qbo.transactions_cleaned CASCADE")

        # Create materialized view with comprehensive filters
        logger.info("Creating materialized view with comprehensive filtering rules...")
        cur.execute("""
            CREATE MATERIALIZED VIEW qbo.transactions_cleaned AS
            SELECT
                id,
                csv_row_number,
                line_id,
                description,
                category_name,
                amount,
                detail_type,
                account_id,
                billable_status,
                tax_code,
                customer_name,
                customer_id,
                class_name,
                class_id,
                entity_name,
                entity_type,
                entity_id,
                payment_method,
                line_num,
                line_json,
                loaded_at
            FROM qbo.transactions_json
            WHERE
                -- SECTION 1: Data Quality Filters
                -- Must have both description and category
                description IS NOT NULL
                AND category_name IS NOT NULL
                AND description != ''
                AND category_name != ''

                -- SECTION 2: Description Filters - Banking Operations
                -- Exclude check patterns
                AND description !~* 'check'

                -- Exclude deposit patterns
                AND description !~* '[[:<:]]deposit[[:>:]]'
                AND description !~* 'mobile deposit'
                AND description !~* 'atm deposit'

                -- Exclude withdrawal patterns
                AND description !~* 'atm withdrawal'
                AND description !~* '[[:<:]]withdrawal[[:>:]]'

                -- Exclude transfer patterns
                AND description !~* '[[:<:]]transfers?[[:>:]]'
                AND description !~* '[[:<:]]trnsfr[[:>:]]'
                AND description !~* 'online transfer'

                -- Exclude wire patterns
                AND description !~* 'incoming wire'
                AND description !~* 'wire out'

                -- SECTION 3: Description Filters - Payment Apps
                -- Exclude Zelle, Venmo, Cash App transactions
                AND description !~* 'zelle'
                AND description !~* 'venmo'
                AND description !~* 'cash app'
                AND description !~* 'check posted'
                AND description !~* 'check deposit'

                -- SECTION 4: Category Filters - Balance Sheet Assets
                -- Exclude Accounts Receivable (any variation)
                AND category_name !~* 'accounts receivable'
                AND category_name !~* '^a/r(\s|$)'
                AND category_name !~* 'ar 3rd party'

                -- Exclude cash, checking, savings, undeposited
                AND category_name !~* 'checking'
                AND category_name !~* 'savings'
                AND category_name !~* 'cash on hand'
                AND category_name !~* 'undeposited'

                -- SECTION 5: Category Filters - Balance Sheet Liabilities
                -- Exclude Accounts Payable (any variation)
                AND category_name !~* 'accounts payable'
                AND category_name !~* '^a/p(\s|$)'

                -- Exclude credit cards (as liability accounts)
                AND category_name !~* 'amex cc'
                AND category_name !~* 'american express cc'
                AND category_name !~* 'capital one cc'
                AND category_name !~* 'chase cc'
                AND category_name !~* 'boa cc'
                AND category_name !~* 'wells fargo cc'
                AND category_name !~* 'visa cc'
                AND category_name !~* '\scc\.\.\.'
                AND category_name !~* 'credit card.*cc'

                -- Exclude loans and lines of credit (anywhere in name)
                AND category_name !~* 'loan'
                AND category_name !~* 'line of credit'

                -- SECTION 6: Category Filters - Balance Sheet Equity
                -- Exclude distributions (but keep charitable contributions)
                AND NOT (category_name ~* 'distribution' AND category_name NOT ILIKE '%charitable%')

                -- Exclude shareholder/partner equity accounts
                AND category_name !~* 'shareholder equity'
                AND category_name !~* 'partner.*equity'
                AND category_name !~* 'owner.*equity'
                AND category_name !~* 'shareholder contribution'
                AND category_name !~* 'partner contribution'

                -- SECTION 7: Category Filters - Clearing/Suspense Accounts
                AND category_name !~* 'payroll clearing'
                AND category_name !~* 'clearing account'
                AND category_name !~* 'square clearing'
                AND category_name !~* 'suspense'
                AND category_name !~* 'paypal hold'
                AND category_name !~* 'account hold'
                AND category_name !~* 'paypal acct hold'
                AND category_name !~* 'escrow'

                -- SECTION 8: Category Filters - Payment Processors
                -- These are payment methods, not actual expense/revenue categories
                AND category_name !~* 'square income'
                AND category_name !~* 'paypal income'
                AND category_name !~* 'venmo income'
                AND category_name !~* 'stripe income'
                AND category_name !~* 'zelle income'
                AND category_name !~* 'cash app.*income'
                AND category_name !~* 'toast income'
                AND category_name !~* 'shopify.*income'
                AND category_name !~* 'lightspeed.*income'
                AND category_name !~* 'clover income'
                AND category_name !~* 'vagaro income'
                AND category_name !~* 'glofox income'
                AND category_name !~* 'mindbody income'
                AND category_name !~* 'grubhub.*income'
                AND category_name !~* 'uber.*income'
                AND category_name !~* 'doordash.*income'
                AND category_name !~* 'merchant.*income'
                AND category_name !~* 'bankcard.*income'

                -- SECTION 9: Category Filters - Generic/Vague Categories
                -- Exclude overly generic categories that aren't useful for ML
                AND category_name !~* '^sales$'
                AND category_name !~* '^income$'
                AND category_name !~* '^revenue$'
                AND category_name !~* '^services$'
                AND category_name !~* '^sales of product income$'
                AND category_name !~* '^services income$'
                AND category_name !~* '^cost of goods sold$'
                AND category_name !~* '^cost of labor$'
                AND category_name !~* '^cost of services$'
                AND category_name !~* '^supplies & materials cogs$'
                AND category_name !~* '^supplies and materials cogs$'
                AND category_name !~* '^contractors$'
                AND category_name !~* '^subcontractor$'
                AND category_name !~* '^1099.*contractor'
                AND category_name !~* '^uncategorized'

                -- Exclude "Ask Client" (any variation)
                AND category_name !~* 'ask.*client'

                -- SECTION 10: Category Filters - Numbered Accounts
                -- Exclude customer-specific numbered chart of accounts
                AND category_name !~ '^[0-9]{3,5}(\s|-)'

                -- SECTION 11: Category Filters - Payroll/Tax Specific
                AND category_name !~* 'stylist payroll'
                AND category_name !~* 'payroll expense'
                AND category_name !~* 'payroll tax'
                AND category_name !~* 'sales tax'
                AND category_name !~* '401k'
                AND category_name !~* '401\(k\)'
        """)

        # Create indexes on materialized view
        logger.info("Creating indexes on materialized view...")
        cur.execute("CREATE INDEX idx_cleaned_description ON qbo.transactions_cleaned(description)")
        cur.execute("CREATE INDEX idx_cleaned_category ON qbo.transactions_cleaned(category_name)")
        cur.execute("CREATE INDEX idx_cleaned_amount ON qbo.transactions_cleaned(amount)")
        cur.execute("CREATE INDEX idx_cleaned_detail_type ON qbo.transactions_cleaned(detail_type)")
        cur.execute("CREATE INDEX idx_cleaned_csv_row ON qbo.transactions_cleaned(csv_row_number)")

    conn.commit()
    logger.info("✓ Materialized view and indexes created successfully")

    return get_view_stats(conn)


def get_view_stats(conn):
    """
    Get statistics about the materialized view.

    Returns:
    --------
    dict : View statistics
    """
    with conn.cursor() as cur:
        # Count records in source table
        cur.execute("SELECT COUNT(*) FROM qbo.transactions_json")
        total_before = cur.fetchone()[0]

        # Count records in cleaned view
        cur.execute("SELECT COUNT(*) FROM qbo.transactions_cleaned")
        total_after = cur.fetchone()[0]

        # Get unique categories
        cur.execute("SELECT COUNT(DISTINCT category_name) FROM qbo.transactions_cleaned")
        unique_categories = cur.fetchone()[0]

        # Get unique descriptions
        cur.execute("SELECT COUNT(DISTINCT description) FROM qbo.transactions_cleaned")
        unique_descriptions = cur.fetchone()[0]

        # Get amount statistics
        cur.execute("""
            SELECT
                MIN(amount),
                MAX(amount),
                AVG(amount)
            FROM qbo.transactions_cleaned
            WHERE amount IS NOT NULL
        """)
        min_amt, max_amt, avg_amt = cur.fetchone()

        stats = {
            'total_before': total_before,
            'total_after': total_after,
            'removed': total_before - total_after,
            'retention_pct': (total_after / total_before * 100) if total_before > 0 else 0,
            'unique_categories': unique_categories,
            'unique_descriptions': unique_descriptions,
            'min_amount': min_amt,
            'max_amount': max_amt,
            'avg_amount': avg_amt
        }

        return stats


def print_summary(stats):
    """Print view creation summary."""
    logger.info("\n" + "="*80)
    logger.info("MATERIALIZED VIEW CREATED")
    logger.info("="*80)
    logger.info(f"Records before filtering:  {stats['total_before']:,}")
    logger.info(f"Records after filtering:   {stats['total_after']:,}")
    logger.info(f"Records removed:           {stats['removed']:,} ({100 - stats['retention_pct']:.1f}%)")
    logger.info(f"Records retained:          {stats['retention_pct']:.1f}%")
    logger.info(f"")
    logger.info(f"Unique categories:         {stats['unique_categories']:,}")
    logger.info(f"Unique descriptions:       {stats['unique_descriptions']:,}")
    logger.info(f"")
    logger.info(f"Amount range:              ${stats['min_amount']:,.2f} to ${stats['max_amount']:,.2f}")
    logger.info(f"Average amount:            ${stats['avg_amount']:,.2f}")
    logger.info("="*80)


def verify_filters(conn):
    """
    Verify that comprehensive filtering rules are working correctly.

    Returns:
    --------
    dict : Verification results
    """
    logger.info("\nVerifying filtering rules...")

    verification = {}

    with conn.cursor() as cur:
        # Check for records with null description or category (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE description IS NULL
               OR category_name IS NULL
               OR description = ''
               OR category_name = ''
        """)
        verification['null_count'] = cur.fetchone()[0]

        # Check for check patterns in descriptions (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE description ~* 'check'
        """)
        verification['check_pattern_count'] = cur.fetchone()[0]

        # Check for Zelle/Venmo/CashApp patterns (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE description ~* 'zelle|venmo|cash app'
        """)
        verification['payment_app_count'] = cur.fetchone()[0]

        # Check for "Ask Client" categories (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~* 'ask.*client'
        """)
        verification['ask_client_count'] = cur.fetchone()[0]

        # Check for balance sheet asset categories (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~* 'accounts receivable|checking|savings|undeposited'
        """)
        verification['asset_accounts_count'] = cur.fetchone()[0]

        # Check for balance sheet liability categories (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~* 'accounts payable|amex cc|capital one cc|loan|line of credit'
        """)
        verification['liability_accounts_count'] = cur.fetchone()[0]

        # Check for distributions (should be 0, except charitable)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~* 'distribution' AND category_name NOT ILIKE '%charitable%'
        """)
        verification['distribution_count'] = cur.fetchone()[0]

        # Check for payment processor income categories (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~* 'square income|paypal income|venmo income|stripe income|toast income'
        """)
        verification['processor_income_count'] = cur.fetchone()[0]

        # Check for generic categories (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~* '^sales$|^income$|^contractors$|^uncategorized$'
        """)
        verification['generic_categories_count'] = cur.fetchone()[0]

        # Check for numbered account codes (should be 0)
        cur.execute("""
            SELECT COUNT(*)
            FROM qbo.transactions_cleaned
            WHERE category_name ~ '^[0-9]{3,5}(\s|-)'
        """)
        verification['numbered_accounts_count'] = cur.fetchone()[0]

    # Print verification results
    logger.info("\nFilter Verification Results:")
    logger.info(f"  Null/empty values:           {verification['null_count']:,} {'✓' if verification['null_count'] == 0 else '✗'}")
    logger.info(f"  Check patterns:              {verification['check_pattern_count']:,} {'✓' if verification['check_pattern_count'] == 0 else '✗'}")
    logger.info(f"  Zelle/Venmo/CashApp:         {verification['payment_app_count']:,} {'✓' if verification['payment_app_count'] == 0 else '✗'}")
    logger.info(f"  'Ask Client' categories:     {verification['ask_client_count']:,} {'✓' if verification['ask_client_count'] == 0 else '✗'}")
    logger.info(f"  Asset accounts:              {verification['asset_accounts_count']:,} {'✓' if verification['asset_accounts_count'] == 0 else '✗'}")
    logger.info(f"  Liability accounts:          {verification['liability_accounts_count']:,} {'✓' if verification['liability_accounts_count'] == 0 else '✗'}")
    logger.info(f"  Distributions:               {verification['distribution_count']:,} {'✓' if verification['distribution_count'] == 0 else '✗'}")
    logger.info(f"  Payment processor income:    {verification['processor_income_count']:,} {'✓' if verification['processor_income_count'] == 0 else '✗'}")
    logger.info(f"  Generic categories:          {verification['generic_categories_count']:,} {'✓' if verification['generic_categories_count'] == 0 else '✗'}")
    logger.info(f"  Numbered account codes:      {verification['numbered_accounts_count']:,} {'✓' if verification['numbered_accounts_count'] == 0 else '✗'}")

    return verification


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Create materialized view with cleaned transaction data'
    )
    parser.add_argument(
        '--refresh-only',
        action='store_true',
        help='Only refresh existing view (do not recreate)'
    )

    args = parser.parse_args()

    try:
        # Connect to database
        conn = psycopg2.connect(**DB_CONFIG)

        # Create or refresh view
        stats = create_materialized_view(conn, refresh_only=args.refresh_only)

        # Print summary
        print_summary(stats)

        # Verify filters
        verification = verify_filters(conn)

        # Close connection
        conn.close()

        # Exit with success if view has data and all filters work correctly
        success = (
            stats['total_after'] > 0 and
            verification['null_count'] == 0 and
            verification['check_pattern_count'] == 0 and
            verification['payment_app_count'] == 0 and
            verification['ask_client_count'] == 0 and
            verification['asset_accounts_count'] == 0 and
            verification['liability_accounts_count'] == 0 and
            verification['distribution_count'] == 0 and
            verification['processor_income_count'] == 0 and
            verification['generic_categories_count'] == 0 and
            verification['numbered_accounts_count'] == 0
        )

        sys.exit(0 if success else 1)

    except Exception as e:
        logger.error(f"View creation failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
