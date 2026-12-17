"""measure_rpc_latency.py — Đo độ trễ điều khiển quạt cho báo cáo."""
from __future__ import annotations

import argparse
import statistics
import time

import requests


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--gap", type=float, default=3)
    a = ap.parse_args()

    rtts = []
    for i in range(a.n):
        on = i % 2 == 0
        t0 = time.perf_counter()
        r = requests.get(f"{a.url}/api/fan", params={"on": int(on)}, timeout=5)
        rtt = (time.perf_counter() - t0) * 1000
        print(f"{i + 1:2d}. on={int(on)}  HTTP {r.status_code}  {rtt:.0f} ms")
        if r.ok:
            rtts.append(rtt)
        time.sleep(a.gap)

    if not rtts:
        raise SystemExit("khong co lan do nao thanh cong")
    # p95 theo cách "nearest-rank" đơn giản: phần tử ở vị trí 95% của dãy đã sắp xếp.
    p95 = sorted(rtts)[int(0.95 * (len(rtts) - 1))]
    print(f"\nmin {min(rtts):.0f} ms | tb {statistics.mean(rtts):.0f} ms | "
          f"trung vi {statistics.median(rtts):.0f} ms | p95 {p95:.0f} ms | n={len(rtts)}")


if __name__ == "__main__":
    main()
