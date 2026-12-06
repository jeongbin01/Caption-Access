"""pip-audit 대체: 설치된 Python 패키지(pip freeze)를 OSV(api.osv.dev, PyPI 생태계)에 조회합니다.

pip-audit이 설치되어 있지 않고 새 도구 설치는 승인 범위 밖이라, 같은 취약점 DB를 표준 라이브러리로 직접 조회합니다.
보내는 것은 패키지 이름과 버전뿐입니다.
    python docs/security/step09/osv_pip_audit.py docs/security/step09/pip-freeze-worker.txt
"""

import json
import sys
import urllib.request

API = "https://api.osv.dev/v1"


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        f"{API}/{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def get(path: str) -> dict:
    with urllib.request.urlopen(f"{API}/{path}", timeout=60) as r:
        return json.load(r)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    pkgs = []
    for line in open(sys.argv[1], encoding="utf-8"):
        line = line.strip()
        if "==" in line:
            name, ver = line.split("==", 1)
            pkgs.append((name, ver))
    res = post(
        "querybatch",
        {"queries": [{"package": {"name": n, "ecosystem": "PyPI"}, "version": v} for n, v in pkgs]},
    )
    found = 0
    for (name, ver), r in zip(pkgs, res["results"], strict=True):
        for v in r.get("vulns", []):
            found += 1
            d = get(f"vulns/{v['id']}")
            sev = (d.get("database_specific") or {}).get("severity") or ",".join(
                s.get("score", "") for s in d.get("severity", [])
            )
            fixed = sorted(
                {
                    e["fixed"]
                    for a in d.get("affected", [])
                    if a.get("package", {}).get("name", "").lower() == name.lower()
                    for rg in a.get("ranges", [])
                    for e in rg.get("events", [])
                    if "fixed" in e
                }
            )
            print(f"{name}=={ver} | {v['id']} | aliases={','.join(d.get('aliases', []))} | severity={sev or '-'}")
            print(f"    fixed={','.join(fixed) or '-'} | {d.get('summary', '')[:150]}")
    print(f"# 조회 {len(pkgs)}개 패키지, 취약점 {found}건")


if __name__ == "__main__":
    main()
