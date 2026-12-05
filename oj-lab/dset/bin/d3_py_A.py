# d3 0/1 knapsack, n items (LCG weights 1..W/20, values 1..1000), capacity W. A: one row, built per item by slices.
import sys
n, W, x = map(int, sys.stdin.readline().split())
M64 = (1 << 64) - 1
dp = [0] * (W + 1)
for _ in range(n):
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    w = 1 + (x >> 33) % (W // 20)
    x = (x * 6364136223846793005 + 1442695040888963407) & M64
    v = 1 + (x >> 33) % 1000
    dp = dp[:w] + [a if a > b + v else b + v for a, b in zip(dp[w:], dp)]
print(dp[W])
