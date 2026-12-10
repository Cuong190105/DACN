// s4 k-th successor in a random permutation, answered naively (walk k steps per query): the brute force a
// contestant submits when k is small. Pure chain of dependent loads over the permutation array.
// t1: n = 4e5 (1.6 MB, between the two L2 sizes), t2: n = 4e6 (16 MB).
#include <cstdio>
#include <vector>
int main() {
    long long n, q, k; unsigned long long x;
    if (scanf("%lld %lld %lld %llu", &n, &q, &k, &x) != 4) return 0;
    auto rnd = [&]() { x = x * 6364136223846793005ULL + 1442695040888963407ULL; return x >> 20; };
    std::vector<int> p(n);
    for (long long i = 0; i < n; i++) p[i] = (int)i;
    for (long long i = n - 1; i > 0; i--) { long long j = (long long)(rnd() % (unsigned long long)(i + 1)); int t = p[i]; p[i] = p[j]; p[j] = t; }
    unsigned long long acc = 0;
    for (long long i = 0; i < q; i++) {
        int v = (int)(rnd() % (unsigned long long)n);
        for (long long s = 0; s < k; s++) v = p[v];
        acc = acc * 1000003ULL + (unsigned long long)v;
    }
    printf("%llu\n", acc);
}
