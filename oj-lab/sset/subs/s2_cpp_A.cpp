// s2 binary trie, maximum XOR: insert n random 30-bit numbers, answer q random queries max(x xor a_i).
// Each query walks 30 levels, each step depending on the previous load. t1: n = 1e4 (trie ~1.4 MB, between the
// P-core L2 of 1.25 MB and the E-core L2 of 2 MB), t2: n = 6e4 (~7 MB, in L3).
#include <cstdio>
#include <vector>
int main() {
    long long n, q; unsigned long long x;
    if (scanf("%lld %lld %llu", &n, &q, &x) != 3) return 0;
    auto rnd = [&]() { x = x * 6364136223846793005ULL + 1442695040888963407ULL; return (int)((x >> 34) & ((1 << 30) - 1)); };
    std::vector<int> ch(2 * (n * 31 + 1), 0);
    int nodes = 1;
    for (long long i = 0; i < n; i++) {
        int a = rnd(), u = 0;
        for (int b = 29; b >= 0; b--) {
            int c = (a >> b) & 1;
            if (!ch[2 * u + c]) ch[2 * u + c] = nodes++;
            u = ch[2 * u + c];
        }
    }
    long long sum = 0;
    for (long long i = 0; i < q; i++) {
        int y = rnd(), u = 0, res = 0;
        for (int b = 29; b >= 0; b--) {
            int c = (y >> b) & 1, w = ch[2 * u + (c ^ 1)];
            if (w) { res |= 1 << b; u = w; } else u = ch[2 * u + c];
        }
        sum += res;
    }
    printf("%d %lld\n", nodes, sum);
}
