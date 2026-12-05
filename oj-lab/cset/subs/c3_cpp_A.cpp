// c3 C = A*B mod 2^32 (N x N, LCG entries), print the sum of C mod 2^32. A: i-k-j loop order (row streams).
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
        for (int k = 0; k < n; k++) {
            uint32_t aik = a[(size_t)i * n + k];
            const uint32_t *bk = &b[(size_t)k * n];
            uint32_t *ci = &c[(size_t)i * n];
            for (int j = 0; j < n; j++) ci[j] += aik * bk[j];
        }
    uint32_t s = 0;
    for (auto e : c) s += e;
    printf("%u\n", s);
}
