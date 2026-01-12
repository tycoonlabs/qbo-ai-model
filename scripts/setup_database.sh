#!/bin/bash
# Setup PostgreSQL database and load QBO transaction data

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
DB_HOST="localhost"
DB_PORT="5432"
DB_NAME="qbo_transactions"
DB_USER="qbo_user"
DB_PASSWORD="qbo_password_dev"
MAX_RETRIES=30

echo -e "${GREEN}============================================================${NC}"
echo -e "${GREEN}QBO Transaction Database Setup${NC}"
echo -e "${GREEN}============================================================${NC}"
echo ""

# Step 1: Check if Docker is running
echo -e "${YELLOW}Step 1: Checking Docker...${NC}"
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}❌ Docker is not running. Please start Docker Desktop and try again.${NC}"
    exit 1
fi
echo -e "${GREEN}✅ Docker is running${NC}"
echo ""

# Step 2: Start PostgreSQL container
echo -e "${YELLOW}Step 2: Starting PostgreSQL container...${NC}"
docker-compose up -d postgres

# Wait for PostgreSQL to be ready
echo -e "${YELLOW}Waiting for PostgreSQL to be ready...${NC}"
RETRY_COUNT=0
until docker-compose exec -T postgres pg_isready -U $DB_USER -d $DB_NAME > /dev/null 2>&1; do
    RETRY_COUNT=$((RETRY_COUNT+1))
    if [ $RETRY_COUNT -ge $MAX_RETRIES ]; then
        echo -e "${RED}❌ PostgreSQL failed to start after $MAX_RETRIES attempts${NC}"
        echo -e "${YELLOW}Checking logs:${NC}"
        docker-compose logs postgres
        exit 1
    fi
    echo -n "."
    sleep 2
done
echo ""
echo -e "${GREEN}✅ PostgreSQL is ready${NC}"
echo ""

# Step 3: Verify schema creation
echo -e "${YELLOW}Step 3: Verifying database schema...${NC}"
TABLES=$(docker-compose exec -T postgres psql -U $DB_USER -d $DB_NAME -tAc "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='qbo'")
echo -e "${GREEN}✅ Found $TABLES tables in qbo schema${NC}"
echo ""

# Step 4: Show database connection info
echo -e "${YELLOW}Step 4: Database connection information${NC}"
echo -e "  Host: ${GREEN}$DB_HOST${NC}"
echo -e "  Port: ${GREEN}$DB_PORT${NC}"
echo -e "  Database: ${GREEN}$DB_NAME${NC}"
echo -e "  Username: ${GREEN}$DB_USER${NC}"
echo -e "  Password: ${GREEN}$DB_PASSWORD${NC}"
echo ""

# Step 5: Connection string for Python
echo -e "${YELLOW}Step 5: Connection strings${NC}"
echo -e "  PostgreSQL URL: ${GREEN}postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$DB_NAME${NC}"
echo -e "  psycopg2: ${GREEN}host=$DB_HOST port=$DB_PORT dbname=$DB_NAME user=$DB_USER password=$DB_PASSWORD${NC}"
echo ""

# Step 6: Display next steps
echo -e "${GREEN}============================================================${NC}"
echo -e "${GREEN}Database Setup Complete!${NC}"
echo -e "${GREEN}============================================================${NC}"
echo ""
echo -e "${YELLOW}Next steps:${NC}"
echo ""
echo -e "1. ${GREEN}Load CSV data into PostgreSQL:${NC}"
echo -e "   python scripts/load_csv_to_postgres.py --csv merged.csv"
echo ""
echo -e "2. ${GREEN}Run data cleaning SQL:${NC}"
echo -e "   docker-compose exec postgres psql -U $DB_USER -d $DB_NAME -f /scripts/02_clean_data.sql"
echo ""
echo -e "3. ${GREEN}Access PostgreSQL shell:${NC}"
echo -e "   docker-compose exec postgres psql -U $DB_USER -d $DB_NAME"
echo ""
echo -e "4. ${GREEN}Access pgAdmin (optional):${NC}"
echo -e "   Open http://localhost:5050 in your browser"
echo -e "   Email: admin@qbo.local"
echo -e "   Password: admin"
echo ""
echo -e "5. ${GREEN}View database logs:${NC}"
echo -e "   docker-compose logs -f postgres"
echo ""
echo -e "6. ${GREEN}Stop database:${NC}"
echo -e "   docker-compose down"
echo ""
echo -e "7. ${GREEN}Stop and remove data:${NC}"
echo -e "   docker-compose down -v"
echo ""
