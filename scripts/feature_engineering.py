#!/usr/bin/env python3
"""
Feature Engineering and Data Splitting Pipeline for QBO Transaction Categorization MVP

This script performs feature engineering and data splitting with strict data leakage prevention.
All feature statistics (TF-IDF, entity frequencies, etc.) are computed from training data only.

Usage:
    python scripts/feature_engineering.py --sample  # Test on 1000 rows
    python scripts/feature_engineering.py           # Full processing
    python scripts/feature_engineering.py --force   # Force reprocessing
"""

import argparse
import os
import pickle
import re
import sys
import logging
from pathlib import Path
from typing import Dict, Tuple, Any, Optional
import warnings

import numpy as np
import pandas as pd
import yaml
from scipy import sparse
from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import LabelEncoder
from datetime import datetime

warnings.filterwarnings('ignore')

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/feature_engineering.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


def load_config(config_path: str = 'config/config.yaml') -> Dict:
    """Load configuration from YAML file."""
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


def create_temporal_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Extract date-based features from TxnDate column.

    Args:
        df: DataFrame with TxnDate column

    Returns:
        DataFrame with temporal features added
    """
    logger.info("Creating temporal features...")

    # Ensure TxnDate is datetime
    if df['TxnDate'].dtype != 'datetime64[ns]':
        df['TxnDate'] = pd.to_datetime(df['TxnDate'])

    # Basic temporal features
    df['year'] = df['TxnDate'].dt.year
    df['month'] = df['TxnDate'].dt.month
    df['day_of_week'] = df['TxnDate'].dt.dayofweek
    df['quarter'] = df['TxnDate'].dt.quarter
    df['day_of_month'] = df['TxnDate'].dt.day

    # Boolean features
    df['is_month_end'] = df['TxnDate'].dt.is_month_end.astype(int)
    df['is_quarter_end'] = df['TxnDate'].dt.is_quarter_end.astype(int)
    df['is_weekend'] = (df['day_of_week'] >= 5).astype(int)

    # Cyclical encoding for month (captures seasonality)
    df['month_sin'] = np.sin(2 * np.pi * df['month'] / 12)
    df['month_cos'] = np.cos(2 * np.pi * df['month'] / 12)

    # Day of week cyclical encoding
    df['dow_sin'] = np.sin(2 * np.pi * df['day_of_week'] / 7)
    df['dow_cos'] = np.cos(2 * np.pi * df['day_of_week'] / 7)

    logger.info(f"  Created {12} temporal features")
    return df


def create_amount_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Create amount-based features from TotalAmt column.

    Args:
        df: DataFrame with TotalAmt column

    Returns:
        DataFrame with amount features added
    """
    logger.info("Creating amount features...")

    # Handle missing values
    df['TotalAmt'] = df['TotalAmt'].fillna(0)

    # Log transform (add 1 to handle zeros)
    df['amount_log'] = np.log1p(np.abs(df['TotalAmt']))

    # Debit/Credit flag
    df['is_debit'] = (df['TotalAmt'] < 0).astype(int)

    # Amount categories (bins)
    amount_abs = np.abs(df['TotalAmt'])
    df['amount_category'] = pd.cut(
        amount_abs,
        bins=[0, 50, 250, 1000, 5000, np.inf],
        labels=['micro', 'small', 'medium', 'large', 'very_large'],
        include_lowest=True
    ).astype(str)

    # Amount statistics
    df['amount_sqrt'] = np.sqrt(amount_abs)
    df['amount_square'] = np.minimum(amount_abs ** 2, 1e10)  # Cap to avoid overflow

    # Round amount flag (likely automated transaction)
    df['is_round_amount'] = (amount_abs % 1 == 0).astype(int)
    df['is_round_hundred'] = (amount_abs % 100 == 0).astype(int)

    logger.info(f"  Created {7} amount features")
    return df


def create_keyword_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Create keyword presence flags using regex patterns.

    Args:
        df: DataFrame with combined_text column

    Returns:
        DataFrame with keyword features added
    """
    logger.info("Creating keyword features...")

    # Define keyword patterns (case-insensitive)
    keywords = {
        'has_invoice': r'\binvoice\b|\binv\b',
        'has_payroll': r'\bpayroll\b|\bsalary\b|\bwage\b',
        'has_tax': r'\btax\b|\birs\b|\bfederal\b|\bstate\b',
        'has_rent': r'\brent\b|\blease\b',
        'has_utility': r'\butility\b|\belectric\b|\bgas\b|\bwater\b',
        'has_software': r'\bsoftware\b|\bsaas\b|\bsubscription\b|\bapp\b',
        'has_travel': r'\btravel\b|\bflight\b|\bhotel\b|\bairfare\b',
        'has_meal': r'\bmeal\b|\brestaurant\b|\blunch\b|\bdinner\b|\bfood\b',
        'has_insurance': r'\binsurance\b|\bpremium\b|\bpolicy\b',
        'has_office': r'\boffice\b|\bsupplies\b|\bstationery\b',
        'has_advertising': r'\badvertising\b|\bmarketing\b|\bad\b|\bpromo\b',
        'has_legal': r'\blegal\b|\battorney\b|\blawyer\b',
        'has_bank': r'\bbank\b|\bfee\b|\bcharge\b',
        'has_refund': r'\brefund\b|\breturn\b|\bcredit\b',
        'has_shipping': r'\bshipping\b|\bdelivery\b|\bfreight\b'
    }

    # Apply regex patterns
    text_lower = df['combined_text'].fillna('').str.lower()
    for feature_name, pattern in keywords.items():
        df[feature_name] = text_lower.str.contains(pattern, regex=True).astype(int)

    logger.info(f"  Created {len(keywords)} keyword features")
    return df


def create_text_statistics(df: pd.DataFrame) -> pd.DataFrame:
    """
    Create basic text statistics features.

    Args:
        df: DataFrame with combined_text column

    Returns:
        DataFrame with text statistics added
    """
    logger.info("Creating text statistics...")

    text = df['combined_text'].fillna('')

    # Basic text metrics
    df['text_length'] = text.str.len()
    df['word_count'] = text.str.split().str.len()
    df['avg_word_length'] = text.apply(
        lambda x: np.mean([len(w) for w in x.split()]) if x else 0
    )

    # Special character counts
    df['digit_count'] = text.str.count(r'\d')
    df['uppercase_count'] = text.str.count(r'[A-Z]')
    df['special_char_count'] = text.str.count(r'[^a-zA-Z0-9\s]')

    # Ratios
    df['digit_ratio'] = df['digit_count'] / (df['text_length'] + 1)
    df['uppercase_ratio'] = df['uppercase_count'] / (df['text_length'] + 1)

    logger.info(f"  Created {8} text statistics features")
    return df


def create_entity_features(train_df: pd.DataFrame, df: pd.DataFrame, entity_col: str = 'AccountRef_name') -> pd.DataFrame:
    """
    Create entity frequency features using training data statistics only.

    Args:
        train_df: Training DataFrame to compute frequencies from
        df: DataFrame to add features to
        entity_col: Column name for entity references

    Returns:
        DataFrame with entity features added
    """
    logger.info("Creating entity features...")

    # Fill missing entity names
    train_entities = train_df[entity_col].fillna('UNKNOWN')
    df_entities = df[entity_col].fillna('UNKNOWN')

    # Calculate entity frequencies from TRAINING data only
    entity_freq = train_entities.value_counts().to_dict()

    # Apply to current dataframe
    df['entity_frequency'] = df_entities.map(entity_freq).fillna(0)
    df['entity_frequency_log'] = np.log1p(df['entity_frequency'])

    # Is recurring entity (appears more than 10 times in training)
    recurring_entities = {k for k, v in entity_freq.items() if v > 10}
    df['is_recurring_entity'] = df_entities.isin(recurring_entities).astype(int)

    # Entity rank (1 = most frequent)
    entity_rank = {entity: rank + 1 for rank, entity in enumerate(entity_freq.keys())}
    df['entity_rank'] = df_entities.map(entity_rank).fillna(len(entity_rank) + 1)
    df['entity_rank_log'] = np.log1p(df['entity_rank'])

    logger.info(f"  Created {5} entity features")
    logger.info(f"  Unique entities in training: {len(entity_freq)}")
    logger.info(f"  Recurring entities: {len(recurring_entities)}")

    return df, entity_freq


def create_payment_type_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Create features from PaymentType column.

    Args:
        df: DataFrame with PaymentType column

    Returns:
        DataFrame with payment type features added
    """
    logger.info("Creating payment type features...")

    # Fill missing values
    df['PaymentType'] = df['PaymentType'].fillna('Unknown')

    # One-hot encode common payment types
    common_types = ['Check', 'CreditCard', 'Cash', 'ACH', 'Unknown']

    for ptype in common_types:
        df[f'payment_{ptype.lower()}'] = (df['PaymentType'] == ptype).astype(int)

    # Other payment types flag
    df['payment_other'] = (~df['PaymentType'].isin(common_types)).astype(int)

    logger.info(f"  Created {len(common_types) + 1} payment type features")
    return df


def engineer_features(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    config: Dict
) -> Tuple[sparse.csr_matrix, np.ndarray, sparse.csr_matrix, np.ndarray, sparse.csr_matrix, np.ndarray, Dict]:
    """
    Main feature engineering pipeline with strict data leakage prevention.

    Args:
        train_df: Training DataFrame
        val_df: Validation DataFrame
        test_df: Test DataFrame
        config: Configuration dictionary

    Returns:
        Tuple of (X_train, y_train, X_val, y_val, X_test, y_test, feature_info)
    """
    logger.info("Starting feature engineering pipeline...")

    # Initialize feature info dictionary
    feature_info = {
        'text_features': 0,
        'metadata_features': 0,
        'total_features': 0,
        'feature_names': []
    }

    # Step 1: Fit TF-IDF on training data only
    logger.info("Fitting TF-IDF vectorizer on training data...")
    tfidf_params = config['preprocessing']['tfidf']

    vectorizer = TfidfVectorizer(
        max_features=tfidf_params['max_features'],
        ngram_range=tuple(tfidf_params['ngram_range']),
        min_df=tfidf_params['min_df'],
        max_df=tfidf_params['max_df'],
        lowercase=True,
        token_pattern=r'\b\w+\b'
    )

    # Fit on training data only
    train_text = train_df['combined_text'].fillna('')
    X_train_tfidf = vectorizer.fit_transform(train_text)

    # Transform validation and test data
    val_text = val_df['combined_text'].fillna('')
    X_val_tfidf = vectorizer.transform(val_text)

    test_text = test_df['combined_text'].fillna('')
    X_test_tfidf = vectorizer.transform(test_text)

    feature_info['text_features'] = X_train_tfidf.shape[1]
    logger.info(f"  TF-IDF features: {feature_info['text_features']}")

    # Save vectorizer for production use
    os.makedirs('models', exist_ok=True)
    with open('models/tfidf_vectorizer.pkl', 'wb') as f:
        pickle.dump(vectorizer, f)
    logger.info("  Saved TF-IDF vectorizer to models/tfidf_vectorizer.pkl")

    # Step 2: Create metadata features for each split
    logger.info("Creating metadata features...")

    # Create copies to avoid modifying original dataframes
    train_meta = train_df.copy()
    val_meta = val_df.copy()
    test_meta = test_df.copy()

    # Apply feature engineering functions to each split
    for df_name, df in [('train', train_meta), ('val', val_meta), ('test', test_meta)]:
        logger.info(f"  Processing {df_name} split...")
        df = create_temporal_features(df)
        df = create_amount_features(df)
        df = create_keyword_features(df)
        df = create_text_statistics(df)
        df = create_payment_type_features(df)

        # Update the reference
        if df_name == 'train':
            train_meta = df
        elif df_name == 'val':
            val_meta = df
        else:
            test_meta = df

    # Step 3: Create entity features using training statistics
    logger.info("Creating entity features (using training statistics)...")
    train_meta, entity_freq = create_entity_features(train_df, train_meta)
    val_meta, _ = create_entity_features(train_df, val_meta)
    test_meta, _ = create_entity_features(train_df, test_meta)

    # Step 4: Select metadata feature columns
    metadata_columns = []

    # Temporal features
    temporal_cols = ['year', 'month', 'day_of_week', 'quarter', 'day_of_month',
                     'is_month_end', 'is_quarter_end', 'is_weekend',
                     'month_sin', 'month_cos', 'dow_sin', 'dow_cos']
    metadata_columns.extend(temporal_cols)

    # Amount features
    amount_cols = ['amount_log', 'is_debit', 'amount_sqrt', 'amount_square',
                   'is_round_amount', 'is_round_hundred']
    metadata_columns.extend(amount_cols)

    # Text statistics
    text_stat_cols = ['text_length', 'word_count', 'avg_word_length',
                      'digit_count', 'uppercase_count', 'special_char_count',
                      'digit_ratio', 'uppercase_ratio']
    metadata_columns.extend(text_stat_cols)

    # Keyword features
    keyword_cols = [col for col in train_meta.columns if col.startswith('has_')]
    metadata_columns.extend(keyword_cols)

    # Entity features
    entity_cols = ['entity_frequency_log', 'is_recurring_entity', 'entity_rank_log']
    metadata_columns.extend(entity_cols)

    # Payment type features
    payment_cols = [col for col in train_meta.columns if col.startswith('payment_')]
    metadata_columns.extend(payment_cols)

    # One-hot encode amount_category
    for category in ['micro', 'small', 'medium', 'large', 'very_large']:
        col_name = f'amount_cat_{category}'
        train_meta[col_name] = (train_meta['amount_category'] == category).astype(int)
        val_meta[col_name] = (val_meta['amount_category'] == category).astype(int)
        test_meta[col_name] = (test_meta['amount_category'] == category).astype(int)
        metadata_columns.append(col_name)

    feature_info['metadata_features'] = len(metadata_columns)
    feature_info['feature_names'] = metadata_columns
    logger.info(f"  Metadata features: {feature_info['metadata_features']}")

    # Step 5: Extract metadata features as numpy arrays
    X_train_meta = train_meta[metadata_columns].values.astype(np.float32)
    X_val_meta = val_meta[metadata_columns].values.astype(np.float32)
    X_test_meta = test_meta[metadata_columns].values.astype(np.float32)

    # Handle any NaN values that might have slipped through
    X_train_meta = np.nan_to_num(X_train_meta, nan=0)
    X_val_meta = np.nan_to_num(X_val_meta, nan=0)
    X_test_meta = np.nan_to_num(X_test_meta, nan=0)

    # Step 6: Combine TF-IDF and metadata features
    logger.info("Combining TF-IDF and metadata features...")

    # Convert metadata to sparse for efficient concatenation
    X_train_meta_sparse = sparse.csr_matrix(X_train_meta)
    X_val_meta_sparse = sparse.csr_matrix(X_val_meta)
    X_test_meta_sparse = sparse.csr_matrix(X_test_meta)

    # Combine features
    X_train = sparse.hstack([X_train_tfidf, X_train_meta_sparse], format='csr')
    X_val = sparse.hstack([X_val_tfidf, X_val_meta_sparse], format='csr')
    X_test = sparse.hstack([X_test_tfidf, X_test_meta_sparse], format='csr')

    feature_info['total_features'] = X_train.shape[1]
    logger.info(f"  Total features: {feature_info['total_features']}")

    # Step 7: Encode target labels
    logger.info("Encoding target labels...")
    label_encoder = LabelEncoder()
    y_train = label_encoder.fit_transform(train_df['consolidated_category'])
    y_val = label_encoder.transform(val_df['consolidated_category'])
    y_test = label_encoder.transform(test_df['consolidated_category'])

    # Save label encoder
    with open('models/label_encoder.pkl', 'wb') as f:
        pickle.dump(label_encoder, f)
    logger.info("  Saved label encoder to models/label_encoder.pkl")

    # Add label info to feature_info
    feature_info['n_classes'] = len(label_encoder.classes_)
    feature_info['classes'] = label_encoder.classes_.tolist()

    return X_train, y_train, X_val, y_val, X_test, y_test, feature_info


def save_processed_data(
    X_train: sparse.csr_matrix,
    y_train: np.ndarray,
    X_val: sparse.csr_matrix,
    y_val: np.ndarray,
    X_test: sparse.csr_matrix,
    y_test: np.ndarray,
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_info: Dict
):
    """
    Save processed data and feature matrices.

    Args:
        X_train, y_train: Training features and labels
        X_val, y_val: Validation features and labels
        X_test, y_test: Test features and labels
        train_df, val_df, test_df: Original dataframes with metadata
        feature_info: Dictionary with feature information
    """
    logger.info("Saving processed data...")

    os.makedirs('data/processed', exist_ok=True)

    # Save sparse matrices using scipy
    sparse.save_npz('data/processed/X_train.npz', X_train)
    sparse.save_npz('data/processed/X_val.npz', X_val)
    sparse.save_npz('data/processed/X_test.npz', X_test)

    # Save labels
    np.save('data/processed/y_train.npy', y_train)
    np.save('data/processed/y_val.npy', y_val)
    np.save('data/processed/y_test.npy', y_test)

    # Save dataframes with original data and metadata
    train_df['y_encoded'] = y_train
    val_df['y_encoded'] = y_val
    test_df['y_encoded'] = y_test

    train_df.to_parquet('data/processed/train.parquet')
    val_df.to_parquet('data/processed/val.parquet')
    test_df.to_parquet('data/processed/test.parquet')

    # Save feature info
    with open('data/processed/feature_info.pkl', 'wb') as f:
        pickle.dump(feature_info, f)

    logger.info(f"  Saved sparse matrices to data/processed/")
    logger.info(f"  Saved DataFrames to data/processed/")


def generate_report(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    X_train: sparse.csr_matrix,
    X_val: sparse.csr_matrix,
    X_test: sparse.csr_matrix,
    feature_info: Dict,
    processing_time: float
):
    """
    Generate comprehensive feature engineering report.

    Args:
        train_df, val_df, test_df: Split DataFrames
        X_train, X_val, X_test: Feature matrices
        feature_info: Feature information dictionary
        processing_time: Total processing time in seconds
    """
    logger.info("Generating feature engineering report...")

    report_path = 'data/processed/feature_engineering_report.txt'

    with open(report_path, 'w') as f:
        f.write("=" * 80 + "\n")
        f.write("FEATURE ENGINEERING REPORT\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("=" * 80 + "\n\n")

        # Data split information
        f.write("DATA SPLITS\n")
        f.write("-" * 40 + "\n")
        f.write(f"Training set:   {len(train_df):,} samples ({len(train_df)/len(train_df.index.union(val_df.index).union(test_df.index))*100:.1f}%)\n")
        f.write(f"Validation set: {len(val_df):,} samples ({len(val_df)/len(train_df.index.union(val_df.index).union(test_df.index))*100:.1f}%)\n")
        f.write(f"Test set:       {len(test_df):,} samples ({len(test_df)/len(train_df.index.union(val_df.index).union(test_df.index))*100:.1f}%)\n")
        f.write(f"Total:          {len(train_df) + len(val_df) + len(test_df):,} samples\n\n")

        # Feature dimensions
        f.write("FEATURE DIMENSIONS\n")
        f.write("-" * 40 + "\n")
        f.write(f"TF-IDF features:    {feature_info['text_features']:,}\n")
        f.write(f"Metadata features:  {feature_info['metadata_features']:,}\n")
        f.write(f"Total features:     {feature_info['total_features']:,}\n\n")

        # Feature breakdown by type
        f.write("METADATA FEATURE BREAKDOWN\n")
        f.write("-" * 40 + "\n")

        feature_groups = {
            'Temporal': ['year', 'month', 'day_of_week', 'quarter', 'day_of_month',
                        'is_month_end', 'is_quarter_end', 'is_weekend',
                        'month_sin', 'month_cos', 'dow_sin', 'dow_cos'],
            'Amount': ['amount_log', 'is_debit', 'amount_sqrt', 'amount_square',
                      'is_round_amount', 'is_round_hundred'],
            'Text Statistics': ['text_length', 'word_count', 'avg_word_length',
                              'digit_count', 'uppercase_count', 'special_char_count',
                              'digit_ratio', 'uppercase_ratio'],
            'Keywords': [f for f in feature_info['feature_names'] if f.startswith('has_')],
            'Entity': ['entity_frequency_log', 'is_recurring_entity', 'entity_rank_log'],
            'Payment Type': [f for f in feature_info['feature_names'] if f.startswith('payment_')],
            'Amount Category': [f for f in feature_info['feature_names'] if f.startswith('amount_cat_')]
        }

        for group_name, features in feature_groups.items():
            count = len([f for f in features if f in feature_info['feature_names']])
            f.write(f"{group_name:20s}: {count:3d} features\n")

        # Category distribution
        f.write("\nCATEGORY DISTRIBUTION\n")
        f.write("-" * 40 + "\n")
        f.write(f"Number of unique categories: {feature_info['n_classes']}\n\n")

        # Check stratification
        train_dist = train_df['consolidated_category'].value_counts(normalize=True)
        val_dist = val_df['consolidated_category'].value_counts(normalize=True)
        test_dist = test_df['consolidated_category'].value_counts(normalize=True)

        f.write("Top 10 categories (by frequency):\n")
        top_categories = train_dist.head(10).index

        f.write(f"{'Category':<30s} {'Train %':>10s} {'Val %':>10s} {'Test %':>10s}\n")
        f.write("-" * 60 + "\n")

        for cat in top_categories:
            train_pct = train_dist.get(cat, 0) * 100
            val_pct = val_dist.get(cat, 0) * 100
            test_pct = test_dist.get(cat, 0) * 100
            f.write(f"{cat[:30]:<30s} {train_pct:>10.2f} {val_pct:>10.2f} {test_pct:>10.2f}\n")

        # Memory usage
        f.write("\nMEMORY USAGE\n")
        f.write("-" * 40 + "\n")

        def get_sparse_memory_mb(matrix):
            return (matrix.data.nbytes + matrix.indices.nbytes + matrix.indptr.nbytes) / 1024 / 1024

        f.write(f"X_train sparse matrix: {get_sparse_memory_mb(X_train):.2f} MB\n")
        f.write(f"X_val sparse matrix:   {get_sparse_memory_mb(X_val):.2f} MB\n")
        f.write(f"X_test sparse matrix:  {get_sparse_memory_mb(X_test):.2f} MB\n")

        total_memory = get_sparse_memory_mb(X_train) + get_sparse_memory_mb(X_val) + get_sparse_memory_mb(X_test)
        f.write(f"Total sparse matrices: {total_memory:.2f} MB\n\n")

        # Sparsity
        f.write("SPARSITY ANALYSIS\n")
        f.write("-" * 40 + "\n")
        train_density = X_train.nnz / (X_train.shape[0] * X_train.shape[1]) * 100
        val_density = X_val.nnz / (X_val.shape[0] * X_val.shape[1]) * 100
        test_density = X_test.nnz / (X_test.shape[0] * X_test.shape[1]) * 100

        f.write(f"X_train density: {train_density:.2f}% ({X_train.nnz:,} non-zero values)\n")
        f.write(f"X_val density:   {val_density:.2f}% ({X_val.nnz:,} non-zero values)\n")
        f.write(f"X_test density:  {test_density:.2f}% ({X_test.nnz:,} non-zero values)\n\n")

        # Processing time
        f.write("PROCESSING TIME\n")
        f.write("-" * 40 + "\n")
        f.write(f"Total processing time: {processing_time:.2f} seconds\n")
        f.write(f"Average time per sample: {processing_time / (len(train_df) + len(val_df) + len(test_df)) * 1000:.2f} ms\n\n")

        # Data leakage prevention measures
        f.write("DATA LEAKAGE PREVENTION MEASURES\n")
        f.write("-" * 40 + "\n")
        f.write("✓ TF-IDF vectorizer fitted on training data only\n")
        f.write("✓ Entity frequencies calculated from training data only\n")
        f.write("✓ Label encoder fitted on training data only\n")
        f.write("✓ All statistical aggregations use training data only\n")
        f.write("✓ Stratified splits ensure category representation\n\n")

        # Files created
        f.write("OUTPUT FILES CREATED\n")
        f.write("-" * 40 + "\n")
        f.write("data/processed/\n")
        f.write("  ├── train.parquet\n")
        f.write("  ├── val.parquet\n")
        f.write("  ├── test.parquet\n")
        f.write("  ├── X_train.npz\n")
        f.write("  ├── X_val.npz\n")
        f.write("  ├── X_test.npz\n")
        f.write("  ├── y_train.npy\n")
        f.write("  ├── y_val.npy\n")
        f.write("  ├── y_test.npy\n")
        f.write("  └── feature_info.pkl\n")
        f.write("models/\n")
        f.write("  ├── tfidf_vectorizer.pkl\n")
        f.write("  └── label_encoder.pkl\n")

        f.write("\n" + "=" * 80 + "\n")
        f.write("Report generated successfully!\n")
        f.write("=" * 80 + "\n")

    logger.info(f"  Report saved to {report_path}")


def check_existing_outputs() -> bool:
    """Check if output files already exist."""
    required_files = [
        'data/processed/train.parquet',
        'data/processed/val.parquet',
        'data/processed/test.parquet',
        'data/processed/X_train.npz',
        'data/processed/X_val.npz',
        'data/processed/X_test.npz',
        'data/processed/y_train.npy',
        'data/processed/y_val.npy',
        'data/processed/y_test.npy',
        'models/tfidf_vectorizer.pkl',
        'models/label_encoder.pkl'
    ]

    return all(os.path.exists(f) for f in required_files)


def main(sample_mode: bool = False, force: bool = False):
    """
    Main pipeline for feature engineering and data splitting.

    Args:
        sample_mode: If True, process only 1000 samples for testing
        force: If True, force reprocessing even if outputs exist
    """
    start_time = datetime.now()

    # Check for existing outputs
    if not force and check_existing_outputs():
        logger.info("Output files already exist. Use --force to reprocess.")
        return

    # Create necessary directories
    os.makedirs('data/processed', exist_ok=True)
    os.makedirs('models', exist_ok=True)
    os.makedirs('logs', exist_ok=True)

    # Load configuration
    config = load_config()

    # Load cleaned data
    logger.info("Loading cleaned data...")
    data_path = 'data/interim/data_cleaned.parquet'

    if not os.path.exists(data_path):
        logger.error(f"Data file not found: {data_path}")
        logger.error("Please run data_preparation.py first to create cleaned data.")
        sys.exit(1)

    df = pd.read_parquet(data_path)
    logger.info(f"  Loaded {len(df):,} samples")
    logger.info(f"  Categories: {df['consolidated_category'].nunique()}")

    # Sample mode for testing
    if sample_mode:
        logger.info("SAMPLE MODE: Using only 1000 samples for testing...")

        # First, filter categories that have at least 3 samples in the full dataset
        # (needed for train/val/test split)
        category_counts = df['consolidated_category'].value_counts()
        valid_categories = category_counts[category_counts >= 3].index
        df_filtered = df[df['consolidated_category'].isin(valid_categories)]

        # Now perform stratified sampling
        n_samples = min(1000, len(df_filtered))
        df = df_filtered.groupby('consolidated_category', group_keys=False).apply(
            lambda x: x.sample(
                n=min(len(x), max(3, int(n_samples * len(x) / len(df_filtered)))),
                random_state=42
            )
        ).reset_index(drop=True)

        # Trim to exactly 1000 if we have more
        if len(df) > 1000:
            df = df.sample(n=1000, random_state=42).reset_index(drop=True)

        logger.info(f"  Sampled {len(df)} rows with {df['consolidated_category'].nunique()} categories")

    # Final check: Filter categories with sufficient samples (at least 3 for train/val/test)
    category_counts = df['consolidated_category'].value_counts()
    valid_categories = category_counts[category_counts >= 3].index
    df = df[df['consolidated_category'].isin(valid_categories)]
    logger.info(f"  After filtering: {len(df):,} samples, {len(valid_categories)} categories")

    # Perform stratified train/val/test split
    logger.info("Performing stratified train/val/test split (70/15/15)...")

    # First split: train vs (val + test)
    train_df, temp_df = train_test_split(
        df,
        test_size=0.30,
        stratify=df['consolidated_category'],
        random_state=config['data']['random_state']
    )

    # Check temp_df for categories with too few samples
    temp_category_counts = temp_df['consolidated_category'].value_counts()
    temp_valid_categories = temp_category_counts[temp_category_counts >= 2].index

    if len(temp_valid_categories) < len(temp_category_counts):
        logger.warning(f"Removing {len(temp_category_counts) - len(temp_valid_categories)} categories with < 2 samples in temp split")
        # Filter all splits to keep only valid categories
        train_df = train_df[train_df['consolidated_category'].isin(temp_valid_categories)]
        temp_df = temp_df[temp_df['consolidated_category'].isin(temp_valid_categories)]

    # Second split: val vs test
    val_df, test_df = train_test_split(
        temp_df,
        test_size=0.50,  # 0.50 of 0.30 = 0.15
        stratify=temp_df['consolidated_category'],
        random_state=config['data']['random_state']
    )

    logger.info(f"  Train: {len(train_df):,} samples ({len(train_df)/len(df)*100:.1f}%)")
    logger.info(f"  Val:   {len(val_df):,} samples ({len(val_df)/len(df)*100:.1f}%)")
    logger.info(f"  Test:  {len(test_df):,} samples ({len(test_df)/len(df)*100:.1f}%)")

    # Reset indices
    train_df = train_df.reset_index(drop=True)
    val_df = val_df.reset_index(drop=True)
    test_df = test_df.reset_index(drop=True)

    # Perform feature engineering
    X_train, y_train, X_val, y_val, X_test, y_test, feature_info = engineer_features(
        train_df, val_df, test_df, config
    )

    # Save processed data
    save_processed_data(
        X_train, y_train, X_val, y_val, X_test, y_test,
        train_df, val_df, test_df, feature_info
    )

    # Calculate processing time
    processing_time = (datetime.now() - start_time).total_seconds()

    # Generate report
    generate_report(
        train_df, val_df, test_df,
        X_train, X_val, X_test,
        feature_info, processing_time
    )

    # Final summary
    logger.info("=" * 60)
    logger.info("FEATURE ENGINEERING COMPLETE!")
    logger.info("=" * 60)
    logger.info(f"Total processing time: {processing_time:.2f} seconds")
    logger.info(f"Feature dimensions: {feature_info['total_features']:,}")
    logger.info(f"Number of classes: {feature_info['n_classes']}")
    logger.info(f"Train/Val/Test: {len(train_df)}/{len(val_df)}/{len(test_df)}")
    logger.info("Next step: Run model_training.py to train the baseline model")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Feature engineering and data splitting for QBO transaction categorization'
    )
    parser.add_argument(
        '--sample',
        action='store_true',
        help='Run on 1000 samples for testing'
    )
    parser.add_argument(
        '--force',
        action='store_true',
        help='Force reprocessing even if outputs exist'
    )

    args = parser.parse_args()

    try:
        main(sample_mode=args.sample, force=args.force)
    except Exception as e:
        logger.error(f"Pipeline failed: {str(e)}", exc_info=True)
        sys.exit(1)