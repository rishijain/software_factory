#!/bin/sh
# usage: claim-id.sh <slug>  -> creates jobs/<NNN>-<slug> and prints the job id
cd "$(dirname "$0")" || exit 1
mkdir -p ids jobs || exit 1
last=$(ls ids jobs | sed -n 's/^\([0-9][0-9]*\).*/\1/p' | sort -n | tail -1)
n=$(expr "${last:-0}" + 1)
while :; do
  num=$(printf '%03d' "$n")
  mkdir "ids/$num" 2>/dev/null && break   # atomic: only one session can win a number
  [ -d "ids/$num" ] || exit 1             # failed for another reason
  n=$((n + 1))
done
mkdir "jobs/$num-$1" && echo "$num-$1"
