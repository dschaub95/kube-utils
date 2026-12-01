#!/bin/bash
# Update T3 Code in every running workspace without restarting the pods: ./kube/update-t3.sh [version]
# Each pod's t3-update swaps the server to the version (default: latest release), records it in $T3_STATE_DIR/t3-version
# so restarts keep it, and rolls back if the new server isn't healthy.
set -uo pipefail
version="${1:-latest}"
workspaces=(imsb/statefulset-darius-cpu-0 imsb/statefulset-darius-small-0 imsb-a100/statefulset-darius-a100-0)
declare -A log_start

for workspace in "${workspaces[@]}"; do
  # Print the log's length before starting, so the result below only reads this run's lines.
  if log_start[$workspace]=$(kubectl -n "${workspace%/*}" exec "${workspace#*/}" -- bash -c '
      log="$T3_STATE_DIR/update.log"; touch "$log"; wc -l < "$log"
      setsid nohup t3-update "$1" >> "$log" 2>&1 < /dev/null &' _ "$version"); then
    echo "$workspace: update to $version started"
  else
    echo "$workspace: could not start the update" >&2
    unset "log_start[$workspace]"
  fi
done

# t3-update takes up to ~5 minutes to confirm health or roll back; show each pod's result.
for workspace in "${!log_start[@]}"; do
  kubectl -n "${workspace%/*}" exec "${workspace#*/}" -- bash -c '
    log="$T3_STATE_DIR/update.log"
    for _ in $(seq 72); do
      result=$(tail -n +"$(($1 + 1))" "$log" | grep -E "already on|healthy after|rolled back,|ROLLBACK FAILED|download of|could not look up" | tail -1)
      [ -n "$result" ] && { echo "$result"; exit; }
      sleep 5
    done
    echo "no result after 6 minutes; see $log"' _ "${log_start[$workspace]}" | sed "s|^|$workspace: |"
done
