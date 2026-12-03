import sys
from array import array
n, m, x = map(int, sys.stdin.read().split())
M = (1 << 64) - 1
eu = array('i', bytes(4 * m)); ev = array('i', bytes(4 * m)); off = array('i', bytes(4 * (n + 1)))
for i in range(m):                                   # A: CSR in typed arrays
    x = (x * 6364136223846793005 + 1442695040888963407) & M; u = (x >> 33) % n
    x = (x * 6364136223846793005 + 1442695040888963407) & M; eu[i] = u; ev[i] = (x >> 33) % n; off[u + 1] += 1
for i in range(n): off[i + 1] += off[i]
adj = array('i', bytes(4 * m)); pos = off[:n]
for i in range(m):
    u = eu[i]; adj[pos[u]] = ev[i]; pos[u] += 1
dist = array('i', [-1]) * n; dist[0] = 0; q = [0]; h = 0; s = 0; mx = 0
while h < len(q):
    u = q[h]; h += 1; du = dist[u]; s += du
    if du > mx: mx = du
    for k in range(off[u], off[u + 1]):
        v = adj[k]
        if dist[v] < 0: dist[v] = du + 1; q.append(v)
print(len(q), s, mx)
