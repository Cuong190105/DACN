// d1 components after M random unions on N nodes (LCG). A: parent/size arrays, path halving, union by size.
#include <cstdio>
#include <vector>
int main() {
    long long n, m; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &m, &x) != 3) return 0;
    std::vector<int> p(n), sz(n, 1);
    for (int i = 0; i < n; i++) p[i] = i;
    auto find = [&](int v) { while (p[v] != v) { p[v] = p[p[v]]; v = p[v]; } return v; };
    long long comp = n;
    for (long long i = 0; i < m; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL; int u = (int)((x >> 33) % n);
        x = x * 6364136223846793005ULL + 1442695040888963407ULL; int v = (int)((x >> 33) % n);
        u = find(u); v = find(v);
        if (u == v) continue;
        if (sz[u] < sz[v]) std::swap(u, v);
        p[v] = u; sz[u] += sz[v]; comp--;
    }
    printf("%lld\n", comp);
}
