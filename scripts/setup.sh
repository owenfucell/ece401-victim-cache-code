#!/usr/bin/env bash
# Fetch the two external code bases at pinned versions and apply our gem5 patch.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd); cd "$root"
if [ ! -d gem5 ]; then
  git clone https://github.com/gem5/gem5 gem5
  git -C gem5 checkout -b victim-cache v26.0.0.0
  git -C gem5 apply --index "$root/gem5-patch/0001-mem-cache-add-VictimTags.patch"
fi
if [ ! -d third_party/embench-iot ]; then
  mkdir -p third_party
  git clone https://github.com/embench/embench-iot third_party/embench-iot
  git -C third_party/embench-iot checkout 09c2ed8c3b7008c95d08b038de4a3f6dc103ed70
fi
echo "next: scripts/build_gem5.sh && workloads/build.sh"
