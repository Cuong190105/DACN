// d2 distinct substrings of length L (<= 32) of an LCG string over ACGT. A: 2-bit codes, sort, count runs.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <vector>
int main() {
    long long n; int L; unsigned long long x;
    if (scanf("%lld %d %llu", &n, &L, &x) != 3) return 0;
    std::vector<uint64_t> codes; codes.reserve(n);
    uint64_t mask = L == 32 ? ~0ULL : ((1ULL << (2 * L)) - 1), h = 0;
    for (long long i = 0; i < n; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        h = ((h << 2) | ((x >> 33) & 3)) & mask;
        if (i >= L - 1) codes.push_back(h);
    }
    std::sort(codes.begin(), codes.end());
    long long d = codes.empty() ? 0 : 1;
    for (size_t i = 1; i < codes.size(); i++) d += codes[i] != codes[i - 1];
    printf("%lld\n", d);
}
