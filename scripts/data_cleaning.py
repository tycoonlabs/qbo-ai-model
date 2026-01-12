#!/usr/bin/env python3
"""
Data Cleaning Pipeline for QBO Transaction Categorization MVP
=============================================================
Processes raw transaction data and produces clean dataset ready for model training.

Features:
- Efficient chunked processing for large files (6.3GB)
- Comprehensive exclusion rule application
- Category consolidation mapping
- Text cleaning and normalization
- Missing value handling
- Duplicate removal
- Detailed reporting

Author: QBO AI Team
Date: 2025
"""

import argparse
import logging
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from tqdm import tqdm

# Add parent directory to path for imports
sys.path.append(str(Path(__file__).parent.parent))
from scripts.config_loader import get_config, Config


# Configure logging
def setup_logging(log_level: str = "INFO") -> None:
    """Setup logging configuration."""
    logging.basicConfig(
        level=getattr(logging, log_level),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(Path('logs') / 'data_cleaning.log'),
            logging.StreamHandler()
        ]
    )


logger = logging.getLogger(__name__)


class DataCleaner:
    """Main data cleaning pipeline for QBO transaction categorization."""

    def __init__(self, config: Config, sample_mode: bool = False, force: bool = False):
        """
        Initialize data cleaner.

        Args:
            config: Configuration object
            sample_mode: If True, process only 100K rows for testing
            force: If True, reprocess even if output exists
        """
        self.config = config
        self.sample_mode = sample_mode
        self.force = force
        self.chunk_size = 50000  # Process in 50K row chunks

        # Setup paths
        self.project_root = Path(config.project_root)
        self.raw_data_path = self.project_root / config['data']['raw_data']
        self.category_mapping_path = self.project_root / "data/processed/category_mapping_balanced.csv"
        self.output_path = self.project_root / "data/interim/data_cleaned.parquet"
        self.report_path = self.project_root / "data/interim/cleaning_report.txt"

        # Create directories if they don't exist
        self.output_path.parent.mkdir(parents=True, exist_ok=True)

        # Initialize statistics
        self.stats = {
            'total_records': 0,
            'records_after_exclusions': 0,
            'records_after_duplicates': 0,
            'exclusions_by_rule': {},
            'unmapped_categories': set(),
            'missing_values_before': {},
            'missing_values_after': {},
            'processing_time': 0
        }

    def load_category_mapping(self) -> pd.DataFrame:
        """Load category mapping from CSV."""
        logger.info(f"Loading category mapping from {self.category_mapping_path}")

        mapping = pd.read_csv(self.category_mapping_path)

        # Create mapping dictionary for fast lookup
        mapping_dict = {}
        for _, row in mapping.iterrows():
            original = row['original_category']
            consolidated = row['consolidated_category']

            # Handle missing consolidated categories
            if pd.isna(consolidated) or consolidated == '':
                # Skip Ask Client categories as per exclusion rules
                if original in ['Ask Client', 'ASK CLIENT']:
                    continue
                consolidated = 'Other - Uncategorized'

            mapping_dict[str(original)] = consolidated

        logger.info(f"Loaded {len(mapping_dict)} category mappings")
        return mapping_dict

    def clean_text(self, text: str) -> str:
        """
        Clean and normalize text.

        Args:
            text: Input text string

        Returns:
            Cleaned text
        """
        if pd.isna(text) or text == '':
            return ''

        # Convert to string if not already
        text = str(text)

        # Lowercase
        text = text.lower()

        # Remove accents
        text = unicodedata.normalize('NFD', text)
        text = ''.join(char for char in text if unicodedata.category(char) != 'Mn')

        # Remove special characters (keep alphanumeric, spaces, hyphens)
        text = re.sub(r'[^a-z0-9\s\-]', ' ', text)

        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)
        text = text.strip()

        # Truncate to max length
        max_length = self.config['preprocessing']['max_text_length']
        if len(text) > max_length:
            text = text[:max_length]

        return text

    def apply_exclusion_rules(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Apply exclusion rules from config.

        Args:
            df: Input dataframe

        Returns:
            Filtered dataframe
        """
        initial_count = len(df)

        # Get exclusion patterns and categories from config
        exclude_patterns = self.config['target']['exclude_patterns']
        exclude_categories = self.config['target']['exclude_categories']

        # Apply description pattern exclusions
        for pattern in exclude_patterns:
            pattern_lower = pattern.lower()
            before_count = len(df)

            # Apply pattern matching (case insensitive)
            mask = df['Line_1_Description'].str.lower().str.contains(
                pattern_lower,
                na=False,
                regex=True
            )
            df = df[~mask]

            excluded = before_count - len(df)
            if excluded > 0:
                self.stats['exclusions_by_rule'][pattern] = \
                    self.stats['exclusions_by_rule'].get(pattern, 0) + excluded

        # Apply category exclusions
        for category in exclude_categories:
            before_count = len(df)
            df = df[df['Line_1_Category'] != category]

            excluded = before_count - len(df)
            if excluded > 0:
                self.stats['exclusions_by_rule'][f"category:{category}"] = \
                    self.stats['exclusions_by_rule'].get(f"category:{category}", 0) + excluded

        total_excluded = initial_count - len(df)
        logger.info(f"Excluded {total_excluded:,} records ({total_excluded/initial_count*100:.1f}%)")

        return df

    def apply_category_mapping(self, df: pd.DataFrame, mapping: Dict[str, str]) -> pd.DataFrame:
        """
        Map original categories to consolidated categories.

        Args:
            df: Input dataframe
            mapping: Category mapping dictionary

        Returns:
            DataFrame with mapped categories
        """
        # Convert category to string for mapping
        df['Line_1_Category'] = df['Line_1_Category'].astype(str)

        # Track unmapped categories
        unique_categories = df['Line_1_Category'].unique()
        unmapped = set()

        # Apply mapping
        def map_category(cat):
            if cat in mapping:
                return mapping[cat]
            else:
                unmapped.add(cat)
                return 'Other - Uncategorized'

        df['consolidated_category'] = df['Line_1_Category'].apply(map_category)

        # Update statistics
        self.stats['unmapped_categories'].update(unmapped)

        if unmapped:
            logger.warning(f"Found {len(unmapped)} unmapped categories")

        return df

    def parse_dates(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Parse TxnDate to datetime.

        Args:
            df: Input dataframe

        Returns:
            DataFrame with parsed dates
        """
        try:
            df['TxnDate'] = pd.to_datetime(df['TxnDate'], errors='coerce')

            # Count invalid dates
            invalid_dates = df['TxnDate'].isna().sum()
            if invalid_dates > 0:
                logger.warning(f"Found {invalid_dates} invalid dates")
                # Fill with a default date (median of valid dates)
                valid_dates = df['TxnDate'].dropna()
                if len(valid_dates) > 0:
                    median_date = valid_dates.quantile(0.5)
                    df['TxnDate'].fillna(median_date, inplace=True)
                else:
                    # Fallback to current date if no valid dates
                    df['TxnDate'].fillna(pd.Timestamp.now(), inplace=True)

        except Exception as e:
            logger.error(f"Error parsing dates: {e}")
            df['TxnDate'] = pd.Timestamp.now()

        return df

    def handle_missing_values(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Handle missing values in the dataframe.

        Args:
            df: Input dataframe

        Returns:
            DataFrame with handled missing values
        """
        # Track missing values before
        for col in df.columns:
            self.stats['missing_values_before'][col] = \
                self.stats['missing_values_before'].get(col, 0) + df[col].isna().sum()

        # Numeric columns
        numeric_columns = ['Line_1_Amount', 'TotalAmt']
        for col in numeric_columns:
            if col in df.columns:
                # First convert to numeric, coercing errors to NaN
                df[col] = pd.to_numeric(df[col], errors='coerce')

                if self.config['preprocessing']['fill_numeric'] == 'median':
                    fill_value = df[col].median()
                elif self.config['preprocessing']['fill_numeric'] == 'mean':
                    fill_value = df[col].mean()
                else:
                    fill_value = -1

                # Handle cases where all values are NaN
                if pd.isna(fill_value):
                    fill_value = -1

                df[col].fillna(fill_value, inplace=True)

        # Categorical columns
        categorical_columns = ['PaymentType', 'TransactionType', 'EntityRef_type', 'AccountRef_name']
        for col in categorical_columns:
            if col in df.columns:
                df[col].fillna('unknown', inplace=True)

        # Text columns
        text_columns = ['Line_1_Description', 'PrivateNote']
        for col in text_columns:
            if col in df.columns:
                df[col].fillna('', inplace=True)

        # Track missing values after
        for col in df.columns:
            self.stats['missing_values_after'][col] = \
                self.stats['missing_values_after'].get(col, 0) + df[col].isna().sum()

        return df

    def clean_chunk(self, chunk: pd.DataFrame, category_mapping: Dict[str, str]) -> pd.DataFrame:
        """
        Clean a single chunk of data.

        Args:
            chunk: Data chunk to clean
            category_mapping: Category mapping dictionary

        Returns:
            Cleaned chunk
        """
        # Apply exclusion rules
        chunk = self.apply_exclusion_rules(chunk)

        if len(chunk) == 0:
            return chunk

        # Apply category mapping
        chunk = self.apply_category_mapping(chunk, category_mapping)

        # Parse dates
        chunk = self.parse_dates(chunk)

        # Handle missing values
        chunk = self.handle_missing_values(chunk)

        # Clean text columns
        chunk['Line_1_Description_clean'] = chunk['Line_1_Description'].apply(self.clean_text)
        chunk['PrivateNote_clean'] = chunk['PrivateNote'].apply(self.clean_text)

        # Create combined text
        chunk['combined_text'] = chunk['Line_1_Description_clean'] + ' ' + chunk['PrivateNote_clean']
        chunk['combined_text'] = chunk['combined_text'].str.strip()

        # Select relevant columns
        columns_to_keep = [
            'Id', 'TxnDate',
            'Line_1_Amount', 'TotalAmt',
            'Line_1_Category', 'consolidated_category',
            'Line_1_Description', 'Line_1_Description_clean',
            'PrivateNote', 'PrivateNote_clean',
            'combined_text',
            'PaymentType', 'TransactionType',
            'EntityRef_type', 'AccountRef_name'
        ]

        # Keep only columns that exist
        columns_to_keep = [col for col in columns_to_keep if col in chunk.columns]
        chunk = chunk[columns_to_keep]

        return chunk

    def remove_duplicates(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Remove duplicate records based on Id column.

        Args:
            df: Input dataframe

        Returns:
            DataFrame without duplicates
        """
        before_count = len(df)
        df = df.drop_duplicates(subset=['Id'], keep='first')
        after_count = len(df)

        duplicates_removed = before_count - after_count
        if duplicates_removed > 0:
            logger.info(f"Removed {duplicates_removed:,} duplicate records")

        return df

    def generate_report(self) -> str:
        """Generate cleaning report."""
        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("DATA CLEANING REPORT")
        report_lines.append("=" * 80)
        report_lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append(f"Mode: {'SAMPLE (100K rows)' if self.sample_mode else 'FULL DATASET'}")
        report_lines.append("")

        # Processing statistics
        report_lines.append("PROCESSING STATISTICS")
        report_lines.append("-" * 40)
        report_lines.append(f"Total records processed: {self.stats['total_records']:,}")
        report_lines.append(f"Records after exclusions: {self.stats['records_after_exclusions']:,}")
        report_lines.append(f"Records after deduplication: {self.stats['records_after_duplicates']:,}")

        retention_rate = (self.stats['records_after_duplicates'] / self.stats['total_records'] * 100
                         if self.stats['total_records'] > 0 else 0)
        report_lines.append(f"Overall retention rate: {retention_rate:.1f}%")
        report_lines.append(f"Processing time: {self.stats['processing_time']:.2f} seconds")
        report_lines.append("")

        # Exclusion statistics
        report_lines.append("EXCLUSIONS BY RULE")
        report_lines.append("-" * 40)
        if self.stats['exclusions_by_rule']:
            for rule, count in sorted(self.stats['exclusions_by_rule'].items(),
                                     key=lambda x: x[1], reverse=True):
                report_lines.append(f"  {rule}: {count:,}")
        else:
            report_lines.append("  No exclusions applied")
        report_lines.append("")

        # Category mapping
        report_lines.append("CATEGORY MAPPING")
        report_lines.append("-" * 40)
        report_lines.append(f"Unmapped categories: {len(self.stats['unmapped_categories'])}")
        if self.stats['unmapped_categories'] and len(self.stats['unmapped_categories']) <= 20:
            report_lines.append("  Sample unmapped categories:")
            for cat in list(self.stats['unmapped_categories'])[:20]:
                report_lines.append(f"    - {cat}")
        report_lines.append("")

        # Missing value statistics
        report_lines.append("MISSING VALUE HANDLING")
        report_lines.append("-" * 40)

        if self.stats['missing_values_before']:
            report_lines.append("Before cleaning:")
            for col, count in sorted(self.stats['missing_values_before'].items()):
                if count > 0:
                    report_lines.append(f"  {col}: {count:,}")

        if self.stats['missing_values_after']:
            report_lines.append("\nAfter cleaning:")
            any_missing = False
            for col, count in sorted(self.stats['missing_values_after'].items()):
                if count > 0:
                    any_missing = True
                    report_lines.append(f"  {col}: {count:,}")
            if not any_missing:
                report_lines.append("  No missing values")
        report_lines.append("")

        # Data quality warnings
        report_lines.append("DATA QUALITY WARNINGS")
        report_lines.append("-" * 40)

        warnings = []

        # High exclusion rate warning
        exclusion_rate = 1 - (self.stats['records_after_exclusions'] / self.stats['total_records']
                              if self.stats['total_records'] > 0 else 1)
        if exclusion_rate > 0.3:
            warnings.append(f"⚠ High exclusion rate: {exclusion_rate*100:.1f}% of records excluded")

        # Many unmapped categories warning
        if len(self.stats['unmapped_categories']) > 100:
            warnings.append(f"⚠ Large number of unmapped categories: {len(self.stats['unmapped_categories'])}")

        # Low retention warning
        if retention_rate < 70:
            warnings.append(f"⚠ Low overall retention rate: {retention_rate:.1f}%")

        if warnings:
            for warning in warnings:
                report_lines.append(warning)
        else:
            report_lines.append("✓ No data quality warnings")

        report_lines.append("")
        report_lines.append("=" * 80)
        report_lines.append("CLEANING COMPLETED SUCCESSFULLY")
        report_lines.append("=" * 80)

        return "\n".join(report_lines)

    def run(self) -> None:
        """Run the complete data cleaning pipeline."""
        start_time = datetime.now()

        # Check if output exists
        if self.output_path.exists() and not self.force:
            logger.info(f"Output file already exists: {self.output_path}")
            logger.info("Use --force flag to reprocess")
            return

        logger.info("Starting data cleaning pipeline")
        logger.info(f"Processing file: {self.raw_data_path}")

        # Load category mapping
        category_mapping = self.load_category_mapping()

        # Determine number of chunks to process
        if self.sample_mode:
            max_chunks = 2  # 100K rows with 50K chunk size
            logger.info("Running in SAMPLE mode (100K rows)")
        else:
            max_chunks = None
            logger.info("Running in FULL mode")

        # Process data in chunks
        cleaned_chunks = []
        chunk_num = 0

        # Get total number of rows for progress bar
        if not self.sample_mode:
            logger.info("Counting total rows (this may take a moment)...")
            # Use wc -l for faster line counting
            import subprocess
            result = subprocess.run(
                ['wc', '-l', str(self.raw_data_path)],
                capture_output=True,
                text=True
            )
            total_rows = int(result.stdout.split()[0]) - 1  # Subtract header
            total_chunks = (total_rows // self.chunk_size) + 1
        else:
            total_chunks = max_chunks

        # Initialize CSV reader with proper settings
        csv_kwargs = {
            'chunksize': self.chunk_size,
            'low_memory': False,
            'on_bad_lines': 'warn',  # Log warnings but continue
            'engine': 'c',  # Use faster C engine
            'encoding': 'utf-8',
            'escapechar': '\\',  # Handle escaped characters
            'skipinitialspace': True
        }

        # Track skipped lines
        skipped_lines = 0

        with tqdm(total=total_chunks, desc="Processing chunks") as pbar:
            try:
                for chunk in pd.read_csv(self.raw_data_path, **csv_kwargs):
                    chunk_num += 1

                    # Update statistics
                    self.stats['total_records'] += len(chunk)

                    # Clean chunk
                    cleaned_chunk = self.clean_chunk(chunk, category_mapping)

                    if len(cleaned_chunk) > 0:
                        cleaned_chunks.append(cleaned_chunk)

                    # Update progress
                    pbar.update(1)

                    # Check if we've processed enough chunks in sample mode
                    if max_chunks and chunk_num >= max_chunks:
                        break

            except pd.errors.ParserError as e:
                logger.error(f"CSV parsing error: {e}")
                logger.info("Attempting alternative parsing method...")
                # Fall back to Python engine if C engine fails
                csv_kwargs['engine'] = 'python'
                csv_kwargs['on_bad_lines'] = 'skip'

                # Reset and retry
                cleaned_chunks = []
                chunk_num = 0
                self.stats['total_records'] = 0

                for chunk in pd.read_csv(self.raw_data_path, **csv_kwargs):
                    chunk_num += 1
                    self.stats['total_records'] += len(chunk)
                    cleaned_chunk = self.clean_chunk(chunk, category_mapping)
                    if len(cleaned_chunk) > 0:
                        cleaned_chunks.append(cleaned_chunk)
                    pbar.update(1)
                    if max_chunks and chunk_num >= max_chunks:
                        break

        logger.info(f"Processed {chunk_num} chunks")

        # Combine all chunks
        logger.info("Combining cleaned chunks...")
        if cleaned_chunks:
            df_cleaned = pd.concat(cleaned_chunks, ignore_index=True)

            # Update statistics
            self.stats['records_after_exclusions'] = len(df_cleaned)

            # Remove duplicates from combined data
            logger.info("Removing duplicates...")
            df_cleaned = self.remove_duplicates(df_cleaned)
            self.stats['records_after_duplicates'] = len(df_cleaned)

            # Save to parquet
            logger.info(f"Saving cleaned data to {self.output_path}")
            df_cleaned.to_parquet(self.output_path, index=False, compression='snappy')

            logger.info(f"Saved {len(df_cleaned):,} records to {self.output_path}")
        else:
            logger.warning("No data remaining after cleaning!")
            df_cleaned = pd.DataFrame()

        # Calculate processing time
        end_time = datetime.now()
        self.stats['processing_time'] = (end_time - start_time).total_seconds()

        # Generate and save report
        report = self.generate_report()
        with open(self.report_path, 'w') as f:
            f.write(report)

        # Print report to console
        print("\n" + report)

        logger.info(f"Report saved to {self.report_path}")
        logger.info("Data cleaning completed successfully!")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Clean QBO transaction data for model training"
    )
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Process only 100K rows for testing"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force reprocessing even if output exists"
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level"
    )

    args = parser.parse_args()

    # Setup logging
    Path('logs').mkdir(exist_ok=True)
    setup_logging(args.log_level)

    try:
        # Load configuration
        config = get_config()

        # Initialize and run cleaner
        cleaner = DataCleaner(
            config=config,
            sample_mode=args.sample,
            force=args.force
        )
        cleaner.run()

    except Exception as e:
        logger.error(f"Error in data cleaning pipeline: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()