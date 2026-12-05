# d1 components after M random unions on N nodes (LCG). A: parent/size lists, path halving, union by size.
import sys
n, m, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
p = list(range(n))
sz = [1] * n
comp = n
for _ in range(m):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    u = (x >> 33) % n
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    v = (x >> 33) % n
    while p[u] != u:
        p[u] = p[p[u]]
        u = p[u]
    while p[v] != v:
        p[v] = p[p[v]]
        v = p[v]
    if u == v:
        continue
    if sz[u] < sz[v]:
        u, v = v, u
    p[v] = u
    sz[u] += sz[v]
    comp -= 1
print(comp)
