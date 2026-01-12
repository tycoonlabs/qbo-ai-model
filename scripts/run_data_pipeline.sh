#!/bin/bash
#
# Master script to run the complete data pipeline:
# 1. Load CSV into transactions_json table
# 2. Create materialized view transactions_cleaned
# 3. Export sample for analysis
#
# Usage:
#   ./scripts/run_data_pipeline.sh [--full-reload]
#
# Options:
#   --full-reload    Drop and recreate all tables (default: incremental)
#

set -e  # Exit on error

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
CSV_FILE="${CSV_FILE:-merged.csv}"
BATCH_SIZE="${BATCH_SIZE:-5000}"
SAMPLE_SIZE="${SAMPLE_SIZE:-10000}"
FULL_RELOAD=false

# Parse arguments
for arg in "$@"; do
    case $arg in
        --full-reload)
            FULL_RELOAD=true
            shift
            ;;
        *)
            echo -e "${RED}Unknown argument: $arg${NC}"
            exit 1
            ;;
    esac
done

# Logging functions
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

# Print banner
echo "=============================================================================="
echo "               QuickBooks Transaction Data Pipeline"
echo "=============================================================================="
echo ""
log_info "Configuration:"
echo "  CSV File:        $CSV_FILE"
echo "  Batch Size:      $BATCH_SIZE"
echo "  Sample Size:     $SAMPLE_SIZE"
echo "  Full Reload:     $FULL_RELOAD"
echo ""

# Check if CSV exists
if [ ! -f "$CSV_FILE" ]; then
    log_error "CSV file not found: $CSV_FILE"
    exit 1
fi

# Activate virtual environment if it exists
if [ -d ".venv" ]; then
    log_info "Activating virtual environment..."
    source .venv/bin/activate
fi

# Step 1: Load transactions_json table
echo ""
echo "=============================================================================="
echo "STEP 1: Load CSV into transactions_json table"
echo "=============================================================================="
echo ""

if [ "$FULL_RELOAD" = true ]; then
    log_warning "Full reload requested - will drop existing table"
    python scripts/load_transactions_json.py \
        --csv "$CSV_FILE" \
        --batch-size "$BATCH_SIZE" \
        --drop-existing
else
    log_info "Incremental load (existing data will be preserved)"
    python scripts/load_transactions_json.py \
        --csv "$CSV_FILE" \
        --batch-size "$BATCH_SIZE"
fi

if [ $? -eq 0 ]; then
    log_success "transactions_json table loaded successfully"
else
    log_error "Failed to load transactions_json table"
    exit 1
fi

# Step 2: Create materialized view
echo ""
echo "=============================================================================="
echo "STEP 2: Create materialized view transactions_cleaned"
echo "=============================================================================="
echo ""

if [ "$FULL_RELOAD" = true ]; then
    log_info "Creating new materialized view..."
    python scripts/create_cleaned_view.py
else
    log_info "Refreshing existing materialized view..."
    python scripts/create_cleaned_view.py --refresh-only
fi

if [ $? -eq 0 ]; then
    log_success "transactions_cleaned view created successfully"
else
    log_error "Failed to create transactions_cleaned view"
    exit 1
fi

# Step 3: Export sample
echo ""
echo "=============================================================================="
echo "STEP 3: Export random sample for analysis"
echo "=============================================================================="
echo ""

python scripts/export_sample.py --size "$SAMPLE_SIZE"

if [ $? -eq 0 ]; then
    log_success "Sample exported successfully"
else
    log_warning "Failed to export sample (non-critical)"
fi

# Final summary
echo ""
echo "=============================================================================="
echo "                          PIPELINE COMPLETE"
echo "=============================================================================="
echo ""
log_success "All steps completed successfully!"
echo ""
log_info "Next steps:"
echo "  1. Review the sample: qbo_${SAMPLE_SIZE}_sample.csv"
echo "  2. Query the cleaned data:"
echo "     psql -h localhost -U qbo_user -d qbo_transactions -c 'SELECT COUNT(*) FROM qbo.transactions_cleaned;'"
echo "  3. Export additional samples:"
echo "     python scripts/export_sample.py --size 50000 --output my_sample.csv"
echo "  4. Proceed with Phase 2: EDA and Preprocessing (see DATA_PREPARATION_FEASIBILITY_REPORT.md)"
echo ""
