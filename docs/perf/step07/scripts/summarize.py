import json, statistics as st, sys
rows = json.load(open(sys.argv[1], encoding="utf-8"))
keys = ["extract","transcription","diarization","tagging","captions","save","total","rtf","rss_peak_mib","rss_avg_mib","cg_peak_mib","cpu_cores_avg","poll_ms_median","poll_ms_max"]
by = {}
for r in rows:
    by.setdefault(r["file"], []).append(r)
print("file n " + " ".join(keys))
for f in sorted(by):
    rs = by[f]
    out = []
    for k in keys:
        v = [r[k] for r in rs if r.get(k) is not None]
        out.append(f"{st.median(v):.2f}[{min(v):.2f}-{max(v):.2f}]" if v else "-")
    print(f, len(rs), " ".join(f"{k}={o}" for k, o in zip(keys, out)))
print("captions:", {f: [r["captions"] for r in rs] for f, rs in by.items()})
