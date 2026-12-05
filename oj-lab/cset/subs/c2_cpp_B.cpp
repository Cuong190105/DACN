// c2 most frequent value (smallest on ties) among N LCG values in [0, M). B: hash map of counts.
#include <cstdint>
#include <cstdio>
#include <unordered_map>
int main() {
    long long n, m; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &m, &x) != 3) return 0;
    std::unordered_map<uint32_t, int> cnt;
    for (long long i = 0; i < n; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        cnt[(uint32_t)((x >> 33) % (unsigned long long)m)]++;
    }
    uint32_t best = 0; long long bc = 0;
    for (auto &kv : cnt)
        if (kv.second > bc || (kv.second == bc && kv.first < best)) { bc = kv.second; best = kv.first; }
    printf("%u %lld\n", best, bc);
}
