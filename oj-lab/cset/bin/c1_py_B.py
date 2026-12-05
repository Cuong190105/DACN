# c1 primes <= N. B: full sieve in a list of bools (8-byte pointers), slice assignment.
import math, sys
n = int(sys.stdin.readline())
s = [True] * (n + 1)
s[0] = False
if n >= 1:
    s[1] = False
for i in range(2, math.isqrt(n) + 1):
    if s[i]:
        s[i * i::i] = [False] * len(range(i * i, n + 1, i))
print(sum(s))
