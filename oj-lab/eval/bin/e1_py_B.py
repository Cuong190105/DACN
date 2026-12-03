import sys
from array import array
n, x = map(int, sys.stdin.read().split())
M = (1 << 64) - 1
def gen(k):
    global x
    out = []
    for _ in range(k):
        x = (x * 6364136223846793005 + 1442695040888963407) & M
        out.append((x >> 33) % 4)
    return out
a = gen(n); b = gen(n)
d = [array('i', bytes(4 * (n + 1))) for _ in range(n + 1)]   # B: full table
for i in range(1, n + 1):
    ai = a[i - 1]; p = d[i - 1]; c = d[i]
    for j in range(1, n + 1):
        if ai == b[j - 1]: c[j] = p[j - 1] + 1
        else:
            u = p[j]; v = c[j - 1]
            c[j] = u if u > v else v
print(d[n][n])
