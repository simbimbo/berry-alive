"""One processor core's worth of honest work, for the check-up. Started once per core; it appears in the berry like any other program.

It prints how many rounds it managed each second, and always stops by itself, even if nobody is left to stop it.
"""
import hashlib
import sys
import time

seconds = min(120.0, float(sys.argv[1]))
block, start = bytes(16384), time.monotonic()
tick, rounds = start + 1, 0
while time.monotonic() - start < seconds:
    for _ in range(4): block = hashlib.sha256(block).digest() * 512
    x = 1
    for i in range(600): x = (x * 48271 + i) % 2147483647
    rounds += 1
    if time.monotonic() >= tick:
        try: print(rounds, flush=True)
        except OSError: break
        tick, rounds = tick + 1, 0
