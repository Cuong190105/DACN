import sys
d = sys.stdin.buffer.read().split()
a = sorted(map(int, d[1:]))
M = 1000000007
print(sum(i * x for i, x in enumerate(a, 1)) % M)
