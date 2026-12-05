// d1 components after M random unions on N nodes (LCG). B: parent in a std::unordered_map (absent = root), path halving.
#include <cstdio>
#include <unordered_map>
int main() {
    long long n, m; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &m, &x) != 3) return 0;
    std::unordered_map<int, int> p, sz;
    auto par = [&](int v) { auto it = p.find(v); return it == p.end() ? v : it->second; };
    auto find = [&](int v) {
        while (par(v) != v) { int g = par(par(v)); p[v] = g; v = g; }
        return v;
    };
    auto size = [&](int v) { auto it = sz.find(v); return it == sz.end() ? 1 : it->second; };
    long long comp = n;
    for (long long i = 0; i < m; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL; int u = (int)((x >> 33) % n);
        x = x * 6364136223846793005ULL + 1442695040888963407ULL; int v = (int)((x >> 33) % n);
        u = find(u); v = find(v);
        if (u == v) continue;
        if (size(u) < size(v)) { int t = u; u = v; v = t; }
        p[v] = u; sz[u] = size(u) + size(v); comp--;
    }
    printf("%lld\n", comp);
}
