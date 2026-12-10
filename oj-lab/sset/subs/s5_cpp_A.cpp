// s5 order statistics with a Fenwick tree over a multiset of values 1..n (each initially once): q operations
// "take the k-th smallest (k random), remove it, insert a random value". The k-th descent is a chain of loads with a
// data-dependent branch per level. t1: n = 4e5 (1.6 MB, between the two L2 sizes), t2: n = 4e6 (16 MB).
#include <cstdio>
#include <vector>
int main() {
    long long n, q; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &q, &x) != 3) return 0;
    auto rnd = [&]() { x = x * 6364136223846793005ULL + 1442695040888963407ULL; return x >> 20; };
    std::vector<int> bit(n + 1, 0);
    for (long long i = 1; i <= n; i++) { bit[i] += 1; long long j = i + (i & -i); if (j <= n) bit[j] += bit[i]; }
    auto add = [&](long long i, int d) { for (; i <= n; i += i & -i) bit[i] += d; };
    long long LOG = 1; while (LOG * 2 <= n) LOG *= 2;
    unsigned long long acc = 0;
    for (long long t = 0; t < q; t++) {
        long long k = (long long)(rnd() % (unsigned long long)n) + 1, pos = 0;
        for (long long step = LOG; step; step >>= 1)
            if (pos + step <= n && bit[pos + step] < k) { pos += step; k -= bit[pos]; }
        acc = acc * 1000003ULL + (unsigned long long)(pos + 1);
        add(pos + 1, -1);
        add((long long)(rnd() % (unsigned long long)n) + 1, 1);
    }
    printf("%llu\n", acc);
}
