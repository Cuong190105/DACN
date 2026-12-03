import sys
n = int(input())                                      # B: input()/print() per line, flushed
s = 0
for _ in range(n):
    s += int(input())
    print(s, flush=True)
