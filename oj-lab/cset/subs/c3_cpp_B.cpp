// c3 C = A*B mod 2^32 (N x N, LCG entries), print the sum of C mod 2^32. B: i-j-k loop order (column stride on B).
#include <cstdint>
#include <cstdio>
#include <vector>
int main() {
    int n; unsigned long long x;
    if (scanf("%d %llu", &n, &x) != 2) return 0;
    std::vector<uint32_t> a((size_t)n * n), b((size_t)n * n), c((size_t)n * n, 0);
    for (auto *v : {&a, &b})
        for (auto &e : *v) { x = x * 6364136223846793005ULL + 1442695040888963407ULL; e = (uint32_t)(x >> 32); }
    for (int i = 0; i < n; i++)
        for (int j = 0; j < n; j++) {
            uint32_t acc = 0;
            for (int k = 0; k < n; k++) acc += a[(size_t)i * n + k] * b[(size_t)k * n + j];
            c[(size_t)i * n + j] = acc;
        }
    uint32_t s = 0;
    for (auto e : c) s += e;
    printf("%u\n", s);
}
