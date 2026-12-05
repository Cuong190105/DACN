// c2 most frequent value (smallest on ties) among N LCG values in [0, M). A: sort, then one scan.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <vector>
int main() {
    long long n, m; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &m, &x) != 3) return 0;
    std::vector<uint32_t> a(n);
    for (long long i = 0; i < n; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        a[i] = (uint32_t)((x >> 33) % (unsigned long long)m);
    }
    std::sort(a.begin(), a.end());
    uint32_t best = 0; long long bc = 0;
    for (long long i = 0; i < n;) {
        long long j = i;
        while (j < n && a[j] == a[i]) j++;
        if (j - i > bc) { bc = j - i; best = a[i]; }
        i = j;
    }
    printf("%u %lld\n", best, bc);
}
