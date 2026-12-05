# c1 primes <= N. A: odd-only sieve in a bytearray, slice assignment.
import math, sys
n = int(sys.stdin.readline())
if n < 2:
    print(0)
    sys.exit()
m = (n - 1) // 2
c = bytearray(m + 1)
for i in range(1, (math.isqrt(n) - 1) // 2 + 1):
    if not c[i]:
        p = 2 * i + 1
        s = (p * p - 1) // 2
        c[s::p] = b"\x01" * len(range(s, m + 1, p))
print(1 + c.count(0, 1))
