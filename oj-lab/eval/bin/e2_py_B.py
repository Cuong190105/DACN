import sys
from collections import deque
n, m, x = map(int, sys.stdin.read().split())
M = (1 << 64) - 1
g = [[] for _ in range(n)]                           # B: list of lists + deque
for _ in range(m):
    x = (x * 6364136223846793005 + 1442695040888963407) & M; u = (x >> 33) % n
    x = (x * 6364136223846793005 + 1442695040888963407) & M; g[u].append((x >> 33) % n)
dist = [-1] * n; dist[0] = 0; q = deque([0]); cnt = 0; s = 0; mx = 0
while q:
    u = q.popleft(); cnt += 1; du = dist[u]; s += du
    if du > mx: mx = du
    for v in g[u]:
        if dist[v] < 0: dist[v] = du + 1; q.append(v)
print(cnt, s, mx)
