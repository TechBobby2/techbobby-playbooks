#!/usr/bin/env bash
# Retry the exits another attempt can change; stop at once on a permanent one.
# curl's own --retry ignores 7, 18, 35, 52 and 56, and --retry-all-errors would
# retry 22, 58 and 60 as well. So the loop makes one curl attempt per pass and
# decides from the exit code whether a second attempt can change the outcome.
set -u
url="${1:?usage: retry.sh URL}"
max="${2:-3}"
delay=1
rc=0
for ((attempt = 1; attempt <= max; attempt++)); do
  curl -sS --connect-timeout 5 --max-time 30 -o /dev/null "$url"
  rc=$?
  case "$rc" in
    0) echo "ok"; exit 0 ;;
    22|58|60) echo "curl exit $rc: permanent failure, not retried" >&2; break ;;
    7|18|28|35|52|56) echo "curl exit $rc: attempt $attempt of $max" >&2 ;;
    *) echo "curl exit $rc" >&2; break ;;
  esac
  [ "$attempt" -lt "$max" ] || break
  sleep "$delay"
  delay=$((delay * 2))
done
exit "$rc"
