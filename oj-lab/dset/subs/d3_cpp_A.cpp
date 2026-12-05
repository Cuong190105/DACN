// d3 0/1 knapsack, n items (LCG weights 1..W/20, values 1..1000), capacity W. A: one row, reverse loop.
#include <algorithm>
#include <cstdio>
#include <vector>
int main() {
    int n, W; unsigned long long x;
    if (scanf("%d %d %llu", &n, &W, &x) != 3) return 0;
    std::vector<int> w(n), v(n);
    for (int i = 0; i < n; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL; w[i] = 1 + (int)((x >> 33) % (W / 20));
        x = x * 6364136223846793005ULL + 1442695040888963407ULL; v[i] = 1 + (int)((x >> 33) % 1000);
    }
    std::vector<int> dp(W + 1, 0);
    for (int i = 0; i < n; i++)
        for (int c = W; c >= w[i]; c--) dp[c] = std::max(dp[c], dp[c - w[i]] + v[i]);
    printf("%d\n", dp[W]);
}
