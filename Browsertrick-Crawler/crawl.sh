#!/bin/bash
set -e
#https://crawler.docs.browsertrix.com/user-guide/

if [ "$#" -ne 3 ]; then
    echo "Error: Missing parameters."
    echo "Usage: crawl website_link folder_name depth(-1 for unlimited depth, 0 for none)"
    exit 1
fi

WEBSITE_LINK=$1
COLLECTION_NAME=$2
DEPTH=$3

# --- Queue lock: if another crawl is running, wait for it to finish ---
LOCK_DIR="/var/lock/crawl-script"
LOCK_FILE="${LOCK_DIR}/crawl.lock"
mkdir -p "$LOCK_DIR"          # create once; www-data must own/write it (see note below)

exec 200>"$LOCK_FILE"
echo "Waiting for crawl lock (queued if another crawl is running)..."
flock 200
echo "Lock acquired — starting crawl for $WEBSITE_LINK"
# --- fd 200 stays open+locked until this script exits, then auto-releases ---

TARGET_DIR="/var/www/projects/Server-Monitor/Browsertrick-Crawler"

echo "Moving to $TARGET_DIR..."
cd "$TARGET_DIR" || { echo "Failed to cd to $TARGET_DIR. Does the directory exist?"; exit 1; }

echo "Starting Docker crawl for $WEBSITE_LINK (Collection: $COLLECTION_NAME, Depth: $DEPTH)..."

DOCKER_ARGS=(
  run
  -v "$PWD":/crawls
  webrecorder/browsertrix-crawler
  crawl
  --cpu-shares=512
  --url "$WEBSITE_LINK"
  --scopeType domain
  --depth "$DEPTH"
  --extraHops 1
  --collection "$COLLECTION_NAME"
  --limit 2000
  --workers 1
  --delay 3
  --timeLimit 28800
  --sizeLimit 5000000000
  --generateWACZ
  --text to-pages
  --behaviors autoscroll,autoplay
  --blockAds
  --profile profiles/profile.tar.gz
  --saveProfile profile.tar.gz
)

docker "${DOCKER_ARGS[@]}"

echo "Docker command finished. Uploading to server..."
HTTP_STATUS=$(curl -o /tmp/upload_response.json -w "%{http_code}" -X POST "http://192.168.0.42:3000/upload" \
    -H "Content-Type: application/octet-stream" \
    -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ1c2VyIjoiWmVub3MiLCJ1c2VySWQiOiJmZDM0ODA1NS03MjUyLTQzZDktOGI2YS1lMzFjYzg3MWMwNDciLCJrZXlJZCI6IjFlNGI1YzQ5LWY2ZWItNGIxMS1hYzM4LWQwMWM4YWVmOGQ2MCIsInBlcm1pc3Npb25zIjp7InJlYWQiOlsiV2ViLUFyY2hpdmUiXSwid3JpdGUiOlsiV2ViLUFyY2hpdmUiXX0sImFsbG93ZWRJUHMiOlsiMTkyLjE2OC4wLjE3NiJdLCJjcmVhdGVkQXQiOjE3ODUzNjkxNTE1NDEsImlhdCI6MTc4NTM2OTE1M30.CN66WCtSkOVWcv_YJao5LjzGUhxbZjU7aIt8-IYZGkg" \
    -H "X-Filename: ${COLLECTION_NAME}_$(date +%Y%m%d-%H%M%S).wacz" \
    -H "X-Bucket: Web-Archive" \
    -T "${TARGET_DIR}/collections/${COLLECTION_NAME}/${COLLECTION_NAME}.wacz")

if [[ "$HTTP_STATUS" -ge 200 && "$HTTP_STATUS" -lt 300 ]]; then
    echo "Upload succeeded (HTTP $HTTP_STATUS)."
    cat /tmp/upload_response.json
    rm -rf "${TARGET_DIR}/collections/${COLLECTION_NAME}/${COLLECTION_NAME}.wacz"
    rm -rf "${TARGET_DIR}/collections/${COLLECTION_NAME}/archive"
else
    echo "Upload failed (HTTP $HTTP_STATUS):"
    cat /tmp/upload_response.json 2>/dev/null
    rm -f /tmp/upload_response.json
    exit 1
fi
