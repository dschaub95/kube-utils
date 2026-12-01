#!/bin/bash
# Update T3 Code in every running workspace without restarting the pods: ./kube/update-t3.sh [version]
# Each pod's t3-update swaps the server to the version (default: latest release), records it in $T3_STATE_DIR/t3-version
# so restarts keep it, and rolls back if the new server isn't healthy.
set -uo pipefail
version="${1:-latest}"
workspaces=(imsb/statefulset-darius-cpu-0 imsb/statefulset-darius-small-0 imsb-a100/statefulset-darius-a100-0)
declare -A log_start
status=0

for workspace in "${workspaces[@]}"; do
  # Print the log's length before starting, so the result below only reads this run's lines.
  if log_start[$workspace]=$(kubectl -n "${workspace%/*}" exec "${workspace#*/}" -- bash -c '
      set -e; : "${T3_STATE_DIR:?is not set; the pod does not run workspace-start}"; command -v t3-update > /dev/null
      log="$T3_STATE_DIR/update.log"; touch "$log"; wc -l < "$log"
      setsid nohup t3-update "$1" >> "$log" 2>&1 < /dev/null &' _ "$version"); then
    echo "$workspace: update to $version started"
  else
    echo "$workspace: could not start the update" >&2
    status=1
    unset "log_start[$workspace]"
  fi
done

# t3-update can take several minutes to confirm health or roll back; wait for it and show each pod's result.
for workspace in "${!log_start[@]}"; do
  kubectl -n "${workspace%/*}" exec "${workspace#*/}" -- bash -c '
    sleep 5
    while pgrep -f "[b]in/t3-update" > /dev/null; do sleep 5; done
    tail -n +"$(($1 + 1))" "$T3_STATE_DIR/update.log" | tail -1' _ "${log_start[$workspace]}" | sed "s|^|$workspace: |" || status=1
done
exit "$status"
