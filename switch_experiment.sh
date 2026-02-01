#!/bin/bash

# Usage: ./switch_experiment.sh [standard|deterministic]
STRATEGY=$1

if [[ "$STRATEGY" != "standard" && "$STRATEGY" != "deterministic" ]]; then
    echo "Usage: ./switch_experiment.sh [standard|deterministic]"
    exit 1
fi

echo "Changing CORRELATION_STRATEGY to: $STRATEGY"

# Update the .env file (cross-platform compatible)
if [[ "$OSTYPE" == "darwin"* ]]; then
  sed -i '' "s/^CORRELATION_STRATEGY=.*/CORRELATION_STRATEGY=$STRATEGY/" .env
else
  sed -i "s/^CORRELATION_STRATEGY=.*/CORRELATION_STRATEGY=$STRATEGY/" .env
fi

echo "Stopping entire stack to clean up..."
docker compose -f docker-compose.full.yaml down

# Rebuild and Start Observability Stack
echo "Rebuilding and starting the entire stack..."
docker compose -f docker-compose.full.yaml up --build -d

# Verify
echo -n "Current strategy in container: "
docker exec telemetry-middleware printenv CORRELATION_STRATEGY