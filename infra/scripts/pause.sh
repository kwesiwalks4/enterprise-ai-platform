#!/usr/bin/env bash
# Stop paying for compute: every service to 0 tasks, the load balancer removed,
# the database stopped (and re-stopped daily so AWS can't restart it).
# Only storage is billed while paused: about $3 a month.
set -euo pipefail
cd "$(dirname "$0")/../terraform"
terraform apply -var paused=true "$@"
echo "Paused. Resume with infra/scripts/resume.sh"
