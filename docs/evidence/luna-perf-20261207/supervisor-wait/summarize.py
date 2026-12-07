import json, statistics, sys

def series(path):
    d = json.load(open(path))
    rows = []
    for r in d["runs"]:
        i = r.get("idle")
        if not i:
            continue
        py = [p for p in i["per_process"] if p["comm"].startswith("python")]
        rows.append({
            "sup_wake": sum(p["wakeups_per_s"] for p in py),
            "sup_cpu": sum(p["cpu_percent_of_one_core"] for p in py),
            "sup_pss": sum(p["pss_kib_median"] for p in py) / 1024,
            "sup_anon": sum(p["pss_anon_kib_median"] for p in py) / 1024,
            "tot_wake": i["wakeups_per_s_total"],
            "tot_cpu": i["cpu_percent_of_one_core_schedstat"],
            "tot_pss": i["pss_total_kib_median"] / 1024,
            "tot_anon": i["pss_anon_total_kib_median"] / 1024,
            "frame": r["first_frame_s"],
            "clean": r["clean_teardown"],
            "load": r["host_at_start"].get("loadavg1") if isinstance(r["host_at_start"], dict) else None,
        })
    return rows

def fmt(rows, key, nd=3):
    v = [r[key] for r in rows]
    return f"{statistics.median(v):.{nd}f} ({min(v):.{nd}f} to {max(v):.{nd}f}) n={len(v)}"

for path in sys.argv[1:]:
    rows = series(path)
    print("==", path.split("/")[-1], "clean:", all(r["clean"] for r in rows))
    for key, nd in (("sup_wake", 2), ("sup_cpu", 3), ("sup_pss", 1), ("sup_anon", 1),
                    ("tot_wake", 2), ("tot_cpu", 3), ("tot_pss", 1), ("tot_anon", 1), ("frame", 3)):
        print(f"  {key:9s} {fmt(rows, key, nd)}")
    print("  per-run sup_wake:", [r["sup_wake"] for r in rows])
    print("  per-run sup_cpu :", [r["sup_cpu"] for r in rows])
    print("  per-run tot_cpu :", [r["tot_cpu"] for r in rows])
