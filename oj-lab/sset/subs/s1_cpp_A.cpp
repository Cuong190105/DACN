// s1 Aho-Corasick: count occurrences of P random patterns (length L, alphabet 4) in a random text of length N.
// Full goto table; the scan is a chain of dependent loads s = go[s][c]. t1: automaton ~16 KB (inside L1 of both cores),
// t2: ~230 KB (inside L2 of both). Text generated on the fly (xorshift64, 2 bits per character).
#include <cstdio>
#include <cstdint>
#include <vector>
int main() {
    long long P, L, N; unsigned long long x;
    if (scanf("%lld %lld %lld %llu", &P, &L, &N, &x) != 4) return 0;
    auto rnd = [&]() { x ^= x << 13; x ^= x >> 7; x ^= x << 17; return x; };
    std::vector<int> go(4, -1), fail(1, 0), cnt(1, 0);
    for (long long p = 0; p < P; p++) {
        int s = 0;
        for (long long i = 0; i < L; i++) {
            int c = (int)(rnd() & 3);
            if (go[s * 4 + c] < 0) {
                go[s * 4 + c] = (int)cnt.size();
                cnt.push_back(0); fail.push_back(0);
                for (int j = 0; j < 4; j++) go.push_back(-1);
            }
            s = go[s * 4 + c];
        }
        cnt[s]++;
    }
    std::vector<int> q; q.reserve(cnt.size());
    for (int c = 0; c < 4; c++) {
        if (go[c] < 0) go[c] = 0; else { fail[go[c]] = 0; q.push_back(go[c]); }
    }
    for (size_t h = 0; h < q.size(); h++) {
        int u = q[h];
        cnt[u] += cnt[fail[u]];
        for (int c = 0; c < 4; c++) {
            int v = go[u * 4 + c];
            if (v < 0) go[u * 4 + c] = go[fail[u] * 4 + c];
            else { fail[v] = go[fail[u] * 4 + c]; q.push_back(v); }
        }
    }
    long long total = 0; int s = 0;
    for (long long i = 0; i < N; i += 32) {
        uint64_t r = rnd();
        for (int j = 0; j < 32; j++) { s = go[s * 4 + (int)(r & 3)]; r >>= 2; total += cnt[s]; }
    }
    printf("%zu %lld\n", cnt.size(), total);
}
