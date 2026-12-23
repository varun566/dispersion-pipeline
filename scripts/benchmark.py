"""Time the same simulator in pure Python, Numba on one thread, and Numba on all threads.

  python scripts/benchmark.py --cases 10000 --python-sample 40
"""
import argparse
import time

import numba
import numpy as np

import common
from dispersion.cases import sample_cases
from dispersion.sim import simulate_batch, simulate_batch_python


def best_of(repeats: int, fn) -> float:
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        times.append(time.perf_counter() - start)
    return min(times)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=10_000)
    ap.add_argument("--python-sample", type=int, default=40)
    a = ap.parse_args()
    params = sample_cases(7, np.arange(a.cases))
    simulate_batch(params[:2])                              # compile before timing
    threads = numba.get_num_threads()
    sample = params[:a.python_sample]
    python_s = best_of(3, lambda: simulate_batch_python(sample)) * a.cases / len(sample)
    one_s = best_of(3, lambda: simulate_batch(params, 1))
    all_s = best_of(3, lambda: simulate_batch(params))
    common.write_result("benchmark", {
        "cases": a.cases, "python_sample": len(sample), "python_s_extrapolated": python_s,
        "numba_1_thread_s": one_s, "numba_all_threads_s": all_s, "threads": threads,
        "speedup_1_thread": python_s / one_s, "speedup_all_threads": python_s / all_s})
    print(f"python (extrapolated from {len(sample)} cases): {python_s:.1f} s")
    print(f"numba, 1 thread: {one_s:.2f} s ({python_s / one_s:.0f}x)")
    print(f"numba, {threads} threads: {all_s:.2f} s ({python_s / all_s:.0f}x)")


if __name__ == "__main__":
    main()
