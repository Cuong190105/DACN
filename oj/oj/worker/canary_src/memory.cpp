// Canary 2: dependent random loads over 64 MB (> L3): latency-bound, little frequency sensitivity.
// A machine whose memory is slower (or shared with a noisy neighbour) shows here, not in the compute canary.
#include <cstdio>
#include <cstdint>
#include <vector>
int main() {
    const uint32_t n = 1u << 24;                     // 16 M x 4 B = 64 MB
    std::vector<uint32_t> next(n);
    for (uint32_t i = 0; i < n; i++) next[i] = i;
    uint64_t r = 0x9E3779B97F4A7C15ULL;
    for (uint32_t i = n - 1; i > 0; i--) {           // Sattolo: one cycle through every slot
        r ^= r << 13; r ^= r >> 7; r ^= r << 17;
        uint32_t j = (uint32_t)(r % i); uint32_t t = next[i]; next[i] = next[j]; next[j] = t;
    }
    uint32_t p = 0;
    for (long k = 0; k < 4000000; k++) p = next[p];
    std::printf("%u\n", p);
}
