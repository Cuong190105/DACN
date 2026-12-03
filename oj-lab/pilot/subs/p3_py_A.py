import sys
from collections import Counter
d = sys.stdin.buffer.read().split()
c = Counter(map(int, d[1:]))
best = max(c.values())
print(len(c), best, min(k for k, v in c.items() if v == best))
