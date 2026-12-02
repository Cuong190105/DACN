#!/bin/bash
# Apply / revert the system tuning recommended by isolate-check-environment.
# Changes are NOT persistent: a reboot restores the defaults.
#
#   sudo ./isolate-tune.sh on      # tune for consistent timing
#   sudo ./isolate-tune.sh off     # restore the values saved by "on"
#   ./isolate-tune.sh status       # show current values

set -u
SAVE=/run/isolate-tune.saved

FILES=(
  /sys/devices/system/cpu/smt/control
  /sys/devices/system/cpu/intel_pstate/no_turbo
  /proc/sys/kernel/randomize_va_space
  /sys/kernel/mm/transparent_hugepage/enabled
  /sys/kernel/mm/transparent_hugepage/defrag
  /sys/kernel/mm/transparent_hugepage/khugepaged/defrag
  /proc/sys/kernel/core_pattern
)

# For multi-choice sysfs files like "always [madvise] never", extract the selected word.
current() { sed -E 's/.*\[([^]]+)\].*/\1/' "$1"; }

need_root() { [ "$(id -u)" -eq 0 ] || { echo "Run with sudo." >&2; exit 1; }; }

case "${1:-status}" in
on)
  need_root
  if [ ! -f "$SAVE" ]; then
    : > "$SAVE"
    for f in "${FILES[@]}"; do printf '%s\t%s\n' "$f" "$(current "$f")" >> "$SAVE"; done
    for g in /sys/devices/system/cpu/cpufreq/policy*/scaling_governor; do
      printf '%s\t%s\n' "$g" "$(cat "$g")" >> "$SAVE"
    done
  fi
  echo off         > /sys/devices/system/cpu/smt/control
  echo 1           > /sys/devices/system/cpu/intel_pstate/no_turbo
  echo 0           > /proc/sys/kernel/randomize_va_space
  echo never       > /sys/kernel/mm/transparent_hugepage/enabled
  echo never       > /sys/kernel/mm/transparent_hugepage/defrag
  echo 0           > /sys/kernel/mm/transparent_hugepage/khugepaged/defrag
  echo core        > /proc/sys/kernel/core_pattern
  # Governors must be set after SMT is turned off (offlined CPUs disappear).
  for g in /sys/devices/system/cpu/cpufreq/policy*/scaling_governor; do
    echo performance > "$g" 2>/dev/null
  done
  echo "Tuning applied. Original values saved in $SAVE."
  ;;
off)
  need_root
  [ -f "$SAVE" ] || { echo "Nothing saved in $SAVE (already off, or rebooted)." >&2; exit 1; }
  # Restore SMT first so the sibling CPUs' governor files exist again.
  while IFS=$'\t' read -r f v; do
    [ "$f" = /sys/devices/system/cpu/smt/control ] && echo "$v" > "$f"
  done < "$SAVE"
  while IFS=$'\t' read -r f v; do
    [ "$f" = /sys/devices/system/cpu/smt/control ] && continue
    echo "$v" > "$f" 2>/dev/null || echo "warning: could not restore $f" >&2
  done < "$SAVE"
  rm -f "$SAVE"
  echo "Original settings restored."
  ;;
status)
  for f in "${FILES[@]}"; do printf '%-55s %s\n' "$f" "$(current "$f")"; done
  printf '%-55s %s\n' "cpufreq governors" "$(cat /sys/devices/system/cpu/cpufreq/policy*/scaling_governor | sort | uniq -c | xargs)"
  ;;
*)
  echo "usage: $0 on|off|status" >&2; exit 1 ;;
esac
