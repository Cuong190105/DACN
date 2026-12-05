# c2 most frequent value (smallest on ties) among N LCG values in [0, M). B: dict of counts.
import sys
n, m, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
cnt = {}
for _ in range(n):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    k = (x >> 33) % m
    cnt[k] = cnt.get(k, 0) + 1
best, bc = 0, 0
for k, v in cnt.items():
    if v > bc or (v == bc and k < best):
        bc, best = v, k
print(best, bc)
