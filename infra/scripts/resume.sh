#!/usr/bin/env bash
# Start everything again (about 10 minutes, mostly the database starting and
# the load balancer being created). The app URL changes; it is printed at the end.
set -euo pipefail
cd "$(dirname "$0")/../terraform"
terraform apply -var paused=false "$@"
echo "App URL: $(terraform output -raw app_url)"
