#!/usr/bin/env bash
# Print the limits that decide whether the next thread can start on this host.
set -u
uid="$(id -u)"
owned=0
for status in /proc/[0-9]*/status; do
  real_uid="$(awk '/^Uid:/ {print $2}' "$status" 2>/dev/null)"
  threads="$(awk '/^Threads:/ {print $2}' "$status" 2>/dev/null)"
  if [ "$real_uid" = "$uid" ]; then owned=$((owned + ${threads:-0})); fi
done
grep -E 'Max (processes|address space|stack size)' /proc/self/limits
grep -E '^(Threads|VmSize):' /proc/self/status
printf 'threads-max %s\n' "$(cat /proc/sys/kernel/threads-max)"
printf 'uid %s owns %s threads\n' "$uid" "$owned"
