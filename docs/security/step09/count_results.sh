#!/bin/sh
# pytest -qq 진행 표시(. 통과, s 건너뜀, F 실패, E 오류, x/X)를 세어 그룹별 개수를 냅니다.
cd "$(dirname "$0")/${OUT:-backend}" || exit 1
for f in *.log; do
  grep -E '^[.sFExX]+ +\[ *[0-9]+%\]$' "$f" | sed 's/ *\[.*//' | tr -d '\n' | awk -v n="${f%.log}" '{p=gsub(/\./,"");s=gsub(/s/,"");F=gsub(/F/,"");E=gsub(/E/,"");printf "%-22s passed=%d skipped=%d failed=%d error=%d\n",n,p,s,F,E}'
done
