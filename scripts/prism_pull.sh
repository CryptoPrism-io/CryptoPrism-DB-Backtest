#!/usr/bin/env bash
# Read-only pulls from dbcp / cp_backtest (via ssh vm-crypto) into data/prism/*.parquet.
# The RDS link is slow per connection (~70 KB/s), so jobs run in parallel (JOBS, default 6).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv-prism/bin/python
RAW=data/prism/raw
mkdir -p "$RAW"
# Expected counts first, so every pull is checked against what the database says it holds.
[ -s "$RAW/expected_ohlcv.csv" ] || scripts/prism_dump.sh dbcp "SELECT extract(year from timestamp AT TIME ZONE 'UTC')::int y, count(*) n FROM \"1K_coins_ohlcv\" GROUP BY 1 ORDER BY 1" | tail -n +2 | tr -d "\r" > "$RAW/expected_ohlcv.csv"
[ -s "$RAW/expected_pit.csv" ] || scripts/prism_dump.sh cp_backtest "SELECT extract(year from date)::int y, count(*) n FROM pit_dmv_cp011_v2_20260812_1315.dmv_rows GROUP BY 1 ORDER BY 1" | tail -n +2 | tr -d "\r" > "$RAW/expected_pit.csv"
[ -s "$RAW/expected_small.csv" ] || scripts/prism_dump.sh dbcp "SELECT 'onchain' k, count(*) n FROM onchain_scores UNION ALL SELECT 'news', count(*) FROM \"FE_NEWS_SIGNALS\"" | tail -n +2 | tr -d "\r" > "$RAW/expected_small.csv"

expected() {  # name -> row count the database reports (cheap GROUP BY count taken first)
  case $1 in
    ohlcv_*)   awk -F, -v y="${1#ohlcv_}" '$1==y{print $2}' "$RAW/expected_ohlcv.csv" ;;
    pit_dmv_*) awk -F, -v y="${1#pit_dmv_}" '$1==y{print $2}' "$RAW/expected_pit.csv" ;;
    *)         awk -F, -v k="$1" '$1==k{print $2}' "$RAW/expected_small.csv" ;;
  esac
}

count_ok() {  # name rows -> 0 if rows matches the DB count. No DB row = 0. The current year may have grown, so >=.
  local exp; exp=$(expected "$1"); exp=${exp:-0}
  case $1 in *_"$(date +%Y)") [ "$2" -ge "$exp" ] ;; *) [ "$2" -eq "$exp" ] ;; esac
}

pull() {  # name database kind arg keycols...   skips finished jobs, retries failed ones
  local name=$1 db=$2 kind=$3 arg=$4; shift 4
  [ -f "$RAW/$name.done" ] && { cat "$RAW/$name.done"; return 0; }
  local sql try rows dropped; sql=$($PY -m prism.pull "$kind" $arg)
  for try in 1 2 3; do
    if scripts/prism_dump.sh "$db" "$sql" > "$RAW/$name.csv" 2> "$RAW/$name.err" \
       && rows=$(($(wc -l < "$RAW/$name.csv") - 1)) && count_ok "$name" "$rows" \
       && dropped=$($PY -m prism.pull load "$RAW/$name.csv" "data/prism/$name.parquet" "$@" 2>> "$RAW/$name.err"); then
      echo "$name rows=$rows dupes_dropped=$dropped" | tee "$RAW/$name.done"; return 0
    fi
    echo "$name attempt $try failed" >&2
  done
  return 1
}
export -f pull expected count_ok; export PY RAW

{
  for y in ${YEARS:-$(seq 2013 2026)}; do
    echo "ohlcv_$y dbcp ohlcv $y slug date"
    echo "pit_dmv_$y cp_backtest pit_dmv $y slug date"
  done
  echo 'news dbcp news "" slug date'
  echo 'onchain dbcp onchain "" token_id score_date'
} | xargs -P "${JOBS:-6}" -L 1 bash -c 'pull "$@"' _
