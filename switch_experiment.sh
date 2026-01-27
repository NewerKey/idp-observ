#!/bin/bash

# Usage: ./switch_experiment.sh [standard|deterministic]
STRATEGY=$1

if [[ "$STRATEGY" != "standard" && "$STRATEGY" != "deterministic" ]]; then
    echo "Usage: ./switch_experiment.sh [standard|deterministic]"
    exit 1
fi

echo "Changing CORRELATION_STRATEGY to: $STRATEGY"

# Update the .env file (replaces the line regardless of current value)
if [[ "$OSTYPE" == "darwin"* ]]; then
  sed -i '' "s/^CORRELATION_STRATEGY=.*/CORRELATION_STRATEGY=$STRATEGY/" .env
else
  sed -i "s/^CORRELATION_STRATEGY=.*/CORRELATION_STRATEGY=$STRATEGY/" .env
fi

# Restart only the middleware to apply changes
docker compose -f docker-compose.full.yaml up -d middleware

# Verify
echo -n "Current strategy in container: "
docker exec telemetry-middleware printenv CORRELATION_STRATEGY