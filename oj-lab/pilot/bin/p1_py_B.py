import sys
from itertools import compress
from math import isqrt
n = int(sys.stdin.readline())
s = bytearray([1]) * (n + 1); s[0] = 0
if n >= 1: s[1] = 0
for i in range(2, isqrt(n) + 1):          # variant B: no primality check
    s[i*i::i] = bytes(len(range(i*i, n + 1, i)))
print(s.count(1), sum(compress(range(n + 1), s)) % 1000000007)
