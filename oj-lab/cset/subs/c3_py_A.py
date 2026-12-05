# c3 C = A*B mod 2^32 (N x N, LCG entries), print the sum of C mod 2^32. A: i-k-j, a row update per (i, k).
import sys
n, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
def mat():
    global x
    out = []
    for _ in range(n):
        row = []
        for _ in range(n):
            x = (x * 6364136223846793005 + 1442695040888963407) & M64
            row.append(x >> 32)
        out.append(row)
    return out
a, b = mat(), mat()
s = 0
for i in range(n):
    ci = [0] * n
    for aik, bk in zip(a[i], b):
        ci = [c + aik * v for c, v in zip(ci, bk)]
    s += sum(ci)
print(s & 0xFFFFFFFF)
