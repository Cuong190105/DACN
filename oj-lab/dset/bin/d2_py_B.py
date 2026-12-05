# d2 distinct substrings of length L of an LCG string over ACGT. B: set of string slices.
import sys
n, L, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
out = []
for i in range(n):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    out.append("ACGT"[(x >> 33) & 3])
s = "".join(out)
print(len({s[i:i + L] for i in range(n - L + 1)}))
