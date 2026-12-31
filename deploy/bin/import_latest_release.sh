#!/bin/bash

set -euo pipefail

# NOTE: this script is run by cron (as the dokku user) weekly
# For dm+d, it is run every Monday night, to coincide with weekly
# dm+d releases
# https://isd.digital.nhs.uk/trud/users/authenticated/filters/0/categories/6/items/24/releases

# For snomedct, it is run every Tuesday. This is arbitrary; snomed releases
# are not made on a very regular schedule, and typically happen about every
# 2 months.  We run it weekly, expecting it to "fail" because it already has the
# latest release.

# For BNF, it is run every Thursday. New BNF data is released monthly,
# so most weekly runs are expected to find no new release to import.

# Updates to coding systems require restarting the dokku app, so this job is
# not dokku-managed

# This script should be copied from the opencodelists container on dokku3 to the mounted storage directory:
# Enter the opencodelists container:
#   dokku enter opencodelists
# Copy the file and exit:
#   cp deploy/bin/import_latest_release.sh /storage/deploy/bin/import_latest_release.sh
#   exit

# The script is run on a schedule using the cronfile in opencodelists/deploy/bin/.
# It can also be run manually as follows:
#   PATH=/usr/local/bin:/usr/bin:/bin SHELL=/bin/bash SLACK_WEBHOOK_URL=<dummy-value> SLACK_TEAM_WEBHOOK_URL=<dummy-value> /var/lib/dokku/data/storage/opencodelists/deploy/bin/import_latest_release.sh <coding-system>
# The script output is minimal: "ok" on starting, then "ok" on completion.

# SLACK_WEBHOOK_URL and SLACK_TEAM_WEBHOOK_URL are environment variables
# set in /etc/cron.d/dokku-opencodelists on dokku3.
# Information on their configuration is documented in DEPLOY.md.

# General notification messages (import start, complete etc) are posted to the
# SLACK_WEBHOOK_URL channel (#tech-noise).  Failures are posted to the
# SLACK_TEAM_WEBHOOK_URL. This should be set to the channel for the team responsible
# for OpenCodelists.

# import sentry functions (must be in same dir as this script)
SCRIPT_DIR=$(dirname "$0")
source "$SCRIPT_DIR/sentry_cron_functions.sh"

SCRIPT_NAME=$(basename "$0")
CODING_SYSTEM=$1

SENTRY_MONITOR_NAME="${SCRIPT_NAME}_${CODING_SYSTEM}"
SENTRY_DSN=$(dokku config:get opencodelists SENTRY_DSN)
CRONTAB=$(extract_crontab "$CODING_SYSTEM" "$SCRIPT_DIR/cronfile")
SENTRY_CRON_URL=$(sentry_cron_url "$SENTRY_DSN" "$SENTRY_MONITOR_NAME")

REPO_ROOT="/app"
DOWNLOAD_DIR="/coding_system_data_block_storage/data/${CODING_SYSTEM}"
# make the log dir if necessary
LOG_DIR=/var/lib/dokku/data/storage/opencodelists/coding_systems/error_logs
mkdir -p "${LOG_DIR}"

current_timestamp=$(date "+%Y.%m.%d-%H.%M.%S")
LOG_FILE="${LOG_DIR}/${CODING_SYSTEM}_import_${current_timestamp}.txt"


function post_to_slack() {
  message_text=$1
  webhook_url=$2
  message_json='{"text": "'"$message_text"'"}'
  curl -X POST -H 'Content-type: application/json' \
  --data "${message_json}" \
  "${webhook_url}"
}

function run_dokku_import_command () {
  # pipe the output via sed to remove ansi escape sequences
  /usr/bin/dokku run opencodelists \
      python "$REPO_ROOT"/manage.py \
      import_latest_data "${CODING_SYSTEM}" "${DOWNLOAD_DIR}" |& sed 's/\x1b\[[0-9;]*[mGKHF]//g' > "${LOG_FILE}"
}


function post_starting_message() {
  starting_message_text="Starting OpenCodelists import of latest ${CODING_SYSTEM}"
  post_to_slack "${starting_message_text}" "${SLACK_WEBHOOK_URL}"
  sentry_cron_start "$SENTRY_CRON_URL" "$CRONTAB"
}


function post_success_message_and_cleanup() {
  # restart app
  /usr/bin/dokku ps:restart opencodelists
  #  Post success message to slack
  success_message_text="Latest ${CODING_SYSTEM} release successfully imported to OpenCodelists"
  post_to_slack "${success_message_text}" "${SLACK_WEBHOOK_URL}"
  # remove log file; only persist log files for errors
  rm "${LOG_FILE}"
  # log success with sentry
  sentry_cron_ok "$SENTRY_CRON_URL"
}


function post_failure_message_and_cleanup() {
  # restart app
  /usr/bin/dokku ps:restart opencodelists
  # Report and notify team in slack
  failure_message_text="\
Latest ${CODING_SYSTEM} release failed to import to OpenCodelists.\n \
Check logs on dokku3 at ${LOG_FILE}\n \
If you need to rerun the import, find the release name and valid from date (check the start of the log file) and run: \
 \`\`\`dokku run opencodelists \
python $REPO_ROOT/manage.py \
import_coding_system_data ${CODING_SYSTEM} ${DOWNLOAD_DIR} \
--release <release name> \
--valid-from <YYYY-MM-DD> \
--force && dokku ps:restart opencodelists\`\`\`"
  post_to_slack "${failure_message_text}" "${SLACK_TEAM_WEBHOOK_URL}"
  # report failure to sentry
  sentry_cron_error "$SENTRY_CRON_URL"
}


function post_no_new_release_message_and_cleanup() {
  message_text="No new ${CODING_SYSTEM} release to import."
  post_to_slack "${message_text}" "${SLACK_WEBHOOK_URL}"
  # remove the log file, this wasn't an actual error.
  rm "$LOG_FILE"
  sentry_cron_ok "$SENTRY_CRON_URL"
}


#  Post starting import message to slack
post_starting_message

# run the command
RESULT=0
run_dokku_import_command || RESULT=$?

if [ $RESULT == 0 ] ; then
  post_success_message_and_cleanup
else
  # Check last log line to see if the command failed because no new release was found
  last_log_line=$(tail -1 "${LOG_FILE}")
  if [[ "${last_log_line}" == *"already exists for the latest release"* ]];
  then
    post_no_new_release_message_and_cleanup
  else
    post_failure_message_and_cleanup
  fi
fi
