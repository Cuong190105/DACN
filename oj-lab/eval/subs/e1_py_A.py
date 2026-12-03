import sys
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
prev = [0] * (n + 1)
for ai in a:
    cur = [0] * (n + 1)
    for j in range(n):
        if ai == b[j]: cur[j + 1] = prev[j] + 1
        else:
            u = prev[j + 1]; v = cur[j]
            cur[j + 1] = u if u > v else v
    prev = cur
print(prev[n])
