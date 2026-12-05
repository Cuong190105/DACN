# d2 distinct substrings of length L of an LCG string over ACGT. A: 2-bit rolling codes (ints), sort, count runs.
import sys
n, L, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
mask = (1 << (2 * L)) - 1
h = 0
codes = []
for i in range(n):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    h = ((h << 2) | ((x >> 33) & 3)) & mask
    if i >= L - 1:
        codes.append(h)
codes.sort()
d = 1 if codes else 0
for i in range(1, len(codes)):
    if codes[i] != codes[i - 1]:
        d += 1
print(d)
