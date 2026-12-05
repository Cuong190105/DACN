# c3 C = A*B mod 2^32 (N x N, LCG entries), print the sum of C mod 2^32. B: i-j-k, element by element.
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
    ai = a[i]
    for j in range(n):
        acc = 0
        for k in range(n):
            acc += ai[k] * b[k][j]
        s += acc
print(s & 0xFFFFFFFF)
