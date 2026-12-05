// c1 primes <= N. B: full sieve, one int per number (8x the memory traffic of A).
#include <cstdio>
#include <vector>
int main() {
    long long n;
    if (scanf("%lld", &n) != 1) return 0;
    std::vector<int> c(n + 1, 0);
    long long cnt = 0;
    for (long long i = 2; i <= n; i++)
        if (!c[i]) {
            cnt++;
            if (i * i <= n) for (long long j = i * i; j <= n; j += i) c[j] = 1;
        }
    printf("%lld\n", cnt);
}
