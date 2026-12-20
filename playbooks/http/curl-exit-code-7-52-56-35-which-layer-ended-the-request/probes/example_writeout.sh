#!/usr/bin/env bash
# Keep the exit code and the message as data in one line of stdout.
curl -sS -o /dev/null -w '%{exitcode}|%{errormsg}|%{http_code}\n' "$1"
code=$?
printf 'exit=%d\n' "$code"
