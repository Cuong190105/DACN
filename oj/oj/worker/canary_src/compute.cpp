// Canary 1: pure computation in registers (frequency-sensitive, elasticity ~1). ~0.2 s at 4 GHz.
#include <cstdio>
#include <cstdint>
int main() {
    uint64_t x = 88172645463325252ULL, s = 0;
    for (long i = 0; i < 120000000; i++) { x ^= x << 13; x ^= x >> 7; x ^= x << 17; s += x & 0xff; }
    std::printf("%llu\n", (unsigned long long)s);
}
