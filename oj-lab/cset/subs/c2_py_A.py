# c2 most frequent value (smallest on ties) among N LCG values in [0, M). A: sort, then one scan.
import sys
n, m, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
a = [0] * n
for i in range(n):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    a[i] = (x >> 33) % m
a.sort()
best, bc, i = 0, 0, 0
while i < n:
    j = i
    v = a[i]
    while j < n and a[j] == v:
        j += 1
    if j - i > bc:
        bc, best = j - i, v
    i = j
print(best, bc)
