#!/usr/bin/env bash
set -euo pipefail

API="http://localhost:8000"
COLD_START_WAIT=30
RETRIES=3
RETRY_GAP=30
CURL_TIMEOUT=120

sleep "$COLD_START_WAIT"

for ((attempt = 1; attempt <= RETRIES; attempt++)); do
  response=$(curl -fsS --connect-timeout 10 --max-time "$CURL_TIMEOUT" \
    "$API/health") || response=""

  echo "Attempt $attempt/$RETRIES: $response"

  if [ "$(echo "$response" | jq -r '.status' 2>/dev/null)" = "healthy" ]; then
    echo "Health check passed."
    exit 0
  fi

  if [ "$attempt" -lt "$RETRIES" ]; then
    sleep "$RETRY_GAP"
  fi
done

echo "Health check failed after $RETRIES attempts." >&2
exit 1