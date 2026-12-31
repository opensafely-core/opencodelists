#!/bin/bash

# This script copies the cron file from a directory in the application storage to the system cron location and
# replaces the dummy template values with real ones.
#
# Values for SLACK_WEBHOOK_URL and SLACK_TEAM_WEBHOOK_URL must be provided as
# environment variables and can be found in etc/cron.d/dokku-opencodelists
# This script must be run as root.

# If you update this script, or the cronfile, you should copy the updated file
# from the opencodelists container on dokku3 to the mounted storage directory:
# Enter the opencodelists container:
#   dokku enter opencodelists
# Copy the file and exit:
#   cp deploy/bin/copy_cronfile.sh /storage/deploy/bin/copy_cronfile.sh
#   exit
#
# You run this script using the following command:
# sudo SLACK_WEBHOOK_URL="<dummy-value>" SLACK_TEAM_WEBHOOK_URL="<dummy-value>" /var/lib/dokku/data/storage/opencodelists/deploy/bin/copy_cronfile.sh

set -euo pipefail

BIN_DIR="/var/lib/dokku/data/storage/opencodelists/deploy/bin"

CRONFILE="$BIN_DIR/cronfile"
DEST="/etc/cron.d/dokku-opencodelists"
sed "s|SLACK_WEBHOOK_URL\=dummy-url|SLACK_WEBHOOK_URL\=$SLACK_WEBHOOK_URL|g" "$CRONFILE" | \
    sed "s|SLACK_TEAM_WEBHOOK_URL\=dummy-url|SLACK_TEAM_WEBHOOK_URL\=$SLACK_TEAM_WEBHOOK_URL|g" > \
    "$DEST"
chown root:root "$DEST"
