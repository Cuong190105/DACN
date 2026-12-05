// d2 distinct substrings of length L of an LCG string over ACGT. B: unordered_set<std::string> of the substrings.
#include <cstdio>
#include <string>
#include <unordered_set>
int main() {
    long long n; int L; unsigned long long x;
    if (scanf("%lld %d %llu", &n, &L, &x) != 3) return 0;
    std::string s(n, ' ');
    for (long long i = 0; i < n; i++) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        s[i] = "ACGT"[(x >> 33) & 3];
    }
    std::unordered_set<std::string> seen;
    for (long long i = 0; i + L <= n; i++) seen.insert(s.substr(i, L));
    printf("%zu\n", seen.size());
}
