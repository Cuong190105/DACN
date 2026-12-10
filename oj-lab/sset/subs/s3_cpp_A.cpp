// s3 union-find in one array (par[v] < 0 means root of size -par[v]; recursive path compression, union by size),
// m random operations: unite(u, v) or same(u, v). t1: n = 4e5 (1.6 MB, between the two L2 sizes), t2: n = 4e6 (16 MB).
// Differs from d1 (two arrays, 3.2 MB, 8e5 unions) on purpose: the working set is placed in the L2 window.
#include <cstdio>
#include <vector>
static std::vector<int> par;
static int find(int v) { return par[v] < 0 ? v : par[v] = find(par[v]); }
int main() {
    long long n, m; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &m, &x) != 3) return 0;
    par.assign(n, -1);
    long long same = 0, comp = n;
    for (long long i = 0; i < m; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        int op = (int)(x >> 63);
        int u = (int)((x >> 20) % n);
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        int v = (int)((x >> 20) % n);
        u = find(u); v = find(v);
        if (op == 0) { same += u == v; continue; }
        if (u == v) continue;
        if (par[u] > par[v]) { int t = u; u = v; v = t; }
        par[u] += par[v]; par[v] = u; comp--;
    }
    printf("%lld %lld\n", same, comp);
}
