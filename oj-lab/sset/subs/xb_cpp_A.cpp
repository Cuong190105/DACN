// xb unpredictable branches (microbenchmark, held out of r_min; oj_context.md 15.14 amendment). Input "mode N seed".
// mode 1: N branches on random bits, nothing else (registers only). mode 2: N branchy binary searches with random
// keys over a sorted 16 KB array (inside L1 of both cores). In both, one arm holds an empty volatile asm so the
// compiler keeps a real conditional branch instead of a cmov (checked with perf: about one miss per two branches).
#include <cstdio>
#include <cstdint>
#include <vector>
int main() {
    long long mode, N; unsigned long long x;
    if (scanf("%lld %lld %llu", &mode, &N, &x) != 3) return 0;
    auto rnd = [&]() { x ^= x << 13; x ^= x >> 7; x ^= x << 17; return x; };
    long long s = 0;
    if (mode == 1) {
        uint64_t r = 0;
        for (long long i = 0; i < N; i++) {
            if ((i & 63) == 0) r = rnd();
            if (r & 1) { asm volatile(""); s += i; } else { s ^= i; }
            r >>= 1;
        }
    } else {
        const int n = 4096;                      // 4096 x 4 B = 16 KB
        std::vector<uint32_t> a(n);
        for (int i = 0; i < n; i++) a[i] = (uint32_t)i * 8u;
        for (long long q = 0; q < N; q++) {
            uint32_t key = (uint32_t)(rnd() % (8u * n));
            int lo = 0, hi = n;
            while (lo < hi) {
                int mid = (lo + hi) >> 1;
                if (a[mid] < key) { asm volatile(""); lo = mid + 1; } else hi = mid;
            }
            s += lo;
        }
    }
    printf("%lld\n", s);
}
