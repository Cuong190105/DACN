# d3 0/1 knapsack, n items (LCG weights 1..W/20, values 1..1000), capacity W. B: full table, cell by cell.
import sys
n, W, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
items = []
for _ in range(n):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    w = 1 + (x >> 33) % (W // 20)
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    items.append((w, 1 + (x >> 33) % 1000))
dp = [[0] * (W + 1)]
for w, v in items:
    prev = dp[-1]
    row = prev[:]
    for c in range(w, W + 1):
        if prev[c - w] + v > row[c]:
            row[c] = prev[c - w] + v
    dp.append(row)
print(dp[n][W])
