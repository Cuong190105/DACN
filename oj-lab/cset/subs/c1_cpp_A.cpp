// c1 primes <= N. A: odd-only sieve, 1 byte per odd number.
#include <cstdio>
#include <vector>
int main() {
    long long n;
    if (scanf("%lld", &n) != 1) return 0;
    if (n < 2) { puts("0"); return 0; }
    long long m = (n - 1) / 2, cnt = 1;          // index i <-> 2i+1; 2 counted
    std::vector<char> c(m + 1, 0);
    for (long long i = 1; i <= m; i++)
        if (!c[i]) {
            cnt++;
            long long p = 2 * i + 1;
            if (p * p <= n) for (long long j = (p * p - 1) / 2; j <= m; j += p) c[j] = 1;
        }
    printf("%lld\n", cnt);
}
