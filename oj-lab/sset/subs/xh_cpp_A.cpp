// xh = the same code as xc (hold-out sizes, NOT used for r_min; oj_context.md 15.14 amendment). xc: dependent-load chain: one Sattolo cycle over
// W bytes of uint32, then S steps p = next[p]. Tests sweep W across the cache levels of both core types:
// hold-out tests: 24 KB (L1 of both), 1.0 MB (L2 of both), 1.9 MB (L2 of E only, near its capacity).
#include <cstdio>
#include <cstdint>
#include <vector>
int main() {
    long long W, S; unsigned long long r;
    if (scanf("%lld %lld %llu", &W, &S, &r) != 3) return 0;
    uint32_t n = (uint32_t)(W / 4);
    std::vector<uint32_t> next(n);
    for (uint32_t i = 0; i < n; i++) next[i] = i;
    for (uint32_t i = n - 1; i > 0; i--) {
        r ^= r << 13; r ^= r >> 7; r ^= r << 17;
        uint32_t j = (uint32_t)(r % i), t = next[i]; next[i] = next[j]; next[j] = t;
    }
    uint32_t p = 0;
    for (long long k = 0; k < S; k++) p = next[p];
    printf("%u\n", p);
}
