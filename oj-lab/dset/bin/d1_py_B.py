# d1 components after M random unions on N nodes (LCG). B: parent and size in dicts (absent = root), path halving.
import sys
n, m, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
p, sz = {}, {}
def find(v):
    while p.get(v, v) != v:
        g = p.get(p.get(v, v), p.get(v, v))
        p[v] = g
        v = g
    return v
comp = n
for _ in range(m):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    u = (x >> 33) % n
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    v = (x >> 33) % n
    u, v = find(u), find(v)
    if u == v:
        continue
    su, sv = sz.get(u, 1), sz.get(v, 1)
    if su < sv:
        u, v = v, u
    p[v] = u
    sz[u] = su + sv
    comp -= 1
print(comp)
