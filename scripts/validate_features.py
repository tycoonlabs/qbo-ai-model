#!/usr/bin/env python3
"""
Validate the feature engineering outputs to ensure they're ready for model training.
"""

import os
import pickle
import numpy as np
import pandas as pd
from scipy import sparse

def validate_features():
    """Validate all feature engineering outputs."""

    print("=" * 60)
    print("VALIDATING FEATURE ENGINEERING OUTPUTS")
    print("=" * 60)

    errors = []

    # 1. Check sparse matrices
    print("\n1. Checking sparse feature matrices...")
    try:
        X_train = sparse.load_npz('data/processed/X_train.npz')
        X_val = sparse.load_npz('data/processed/X_val.npz')
        X_test = sparse.load_npz('data/processed/X_test.npz')

        print(f"   ✓ X_train: {X_train.shape} (density: {X_train.nnz / (X_train.shape[0] * X_train.shape[1]) * 100:.2f}%)")
        print(f"   ✓ X_val:   {X_val.shape} (density: {X_val.nnz / (X_val.shape[0] * X_val.shape[1]) * 100:.2f}%)")
        print(f"   ✓ X_test:  {X_test.shape} (density: {X_test.nnz / (X_test.shape[0] * X_test.shape[1]) * 100:.2f}%)")

        # Check dimensions match
        if X_train.shape[1] != X_val.shape[1] or X_train.shape[1] != X_test.shape[1]:
            errors.append("Feature dimensions don't match across splits!")
    except Exception as e:
        errors.append(f"Failed to load sparse matrices: {e}")

    # 2. Check labels
    print("\n2. Checking label arrays...")
    try:
        y_train = np.load('data/processed/y_train.npy')
        y_val = np.load('data/processed/y_val.npy')
        y_test = np.load('data/processed/y_test.npy')

        print(f"   ✓ y_train: {y_train.shape} ({np.unique(y_train).shape[0]} classes)")
        print(f"   ✓ y_val:   {y_val.shape} ({np.unique(y_val).shape[0]} classes)")
        print(f"   ✓ y_test:  {y_test.shape} ({np.unique(y_test).shape[0]} classes)")

        # Check shapes match
        if X_train.shape[0] != y_train.shape[0]:
            errors.append(f"X_train and y_train shapes don't match: {X_train.shape[0]} vs {y_train.shape[0]}")
        if X_val.shape[0] != y_val.shape[0]:
            errors.append(f"X_val and y_val shapes don't match: {X_val.shape[0]} vs {y_val.shape[0]}")
        if X_test.shape[0] != y_test.shape[0]:
            errors.append(f"X_test and y_test shapes don't match: {X_test.shape[0]} vs {y_test.shape[0]}")
    except Exception as e:
        errors.append(f"Failed to load labels: {e}")

    # 3. Check DataFrames
    print("\n3. Checking DataFrames with metadata...")
    try:
        train_df = pd.read_parquet('data/processed/train.parquet')
        val_df = pd.read_parquet('data/processed/val.parquet')
        test_df = pd.read_parquet('data/processed/test.parquet')

        print(f"   ✓ train.parquet: {train_df.shape}")
        print(f"   ✓ val.parquet:   {val_df.shape}")
        print(f"   ✓ test.parquet:  {test_df.shape}")

        # Check for y_encoded column
        if 'y_encoded' not in train_df.columns:
            errors.append("Missing y_encoded column in train.parquet")
    except Exception as e:
        errors.append(f"Failed to load DataFrames: {e}")

    # 4. Check models
    print("\n4. Checking saved models...")
    try:
        with open('models/tfidf_vectorizer.pkl', 'rb') as f:
            vectorizer = pickle.load(f)
        print(f"   ✓ TF-IDF vectorizer: {len(vectorizer.get_feature_names_out())} features")

        with open('models/label_encoder.pkl', 'rb') as f:
            label_encoder = pickle.load(f)
        print(f"   ✓ Label encoder: {len(label_encoder.classes_)} classes")

        # Verify label encoder classes match the data
        if len(label_encoder.classes_) != np.unique(y_train).shape[0]:
            errors.append(f"Label encoder classes ({len(label_encoder.classes_)}) don't match unique labels in training data ({np.unique(y_train).shape[0]})")
    except Exception as e:
        errors.append(f"Failed to load models: {e}")

    # 5. Check feature info
    print("\n5. Checking feature information...")
    try:
        with open('data/processed/feature_info.pkl', 'rb') as f:
            feature_info = pickle.load(f)

        print(f"   ✓ Total features: {feature_info['total_features']}")
        print(f"   ✓ TF-IDF features: {feature_info['text_features']}")
        print(f"   ✓ Metadata features: {feature_info['metadata_features']}")
        print(f"   ✓ Number of classes: {feature_info['n_classes']}")

        # Verify feature count matches
        if feature_info['total_features'] != X_train.shape[1]:
            errors.append(f"Feature info total ({feature_info['total_features']}) doesn't match X_train shape ({X_train.shape[1]})")
    except Exception as e:
        errors.append(f"Failed to load feature info: {e}")

    # 6. Data leakage check
    print("\n6. Performing data leakage checks...")
    try:
        # Check that no train samples appear in val/test
        train_ids = set(train_df['Id'].values) if 'Id' in train_df.columns else set(train_df.index)
        val_ids = set(val_df['Id'].values) if 'Id' in val_df.columns else set(val_df.index)
        test_ids = set(test_df['Id'].values) if 'Id' in test_df.columns else set(test_df.index)

        train_val_overlap = train_ids.intersection(val_ids)
        train_test_overlap = train_ids.intersection(test_ids)
        val_test_overlap = val_ids.intersection(test_ids)

        if train_val_overlap:
            errors.append(f"Data leakage: {len(train_val_overlap)} samples appear in both train and val")
        if train_test_overlap:
            errors.append(f"Data leakage: {len(train_test_overlap)} samples appear in both train and test")
        if val_test_overlap:
            errors.append(f"Data leakage: {len(val_test_overlap)} samples appear in both val and test")

        if not train_val_overlap and not train_test_overlap and not val_test_overlap:
            print("   ✓ No data leakage detected between splits")
    except Exception as e:
        print(f"   ⚠ Could not perform data leakage check: {e}")

    # 7. Summary
    print("\n" + "=" * 60)
    if errors:
        print("VALIDATION FAILED!")
        print("-" * 60)
        for error in errors:
            print(f"   ✗ {error}")
    else:
        print("VALIDATION SUCCESSFUL!")
        print("-" * 60)
        print("All feature engineering outputs are valid and ready for model training.")
        print("\nQuick Stats:")
        print(f"  • Training samples: {X_train.shape[0]:,}")
        print(f"  • Validation samples: {X_val.shape[0]:,}")
        print(f"  • Test samples: {X_test.shape[0]:,}")
        print(f"  • Feature dimensions: {X_train.shape[1]:,}")
        print(f"  • Number of classes: {len(label_encoder.classes_)}")
        print(f"  • Average samples per class: {X_train.shape[0] / len(label_encoder.classes_):.1f}")
        print("\nNext step: Run model_training.py to train the baseline model")

    print("=" * 60)

    return len(errors) == 0


if __name__ == '__main__':
    success = validate_features()
    exit(0 if success else 1)