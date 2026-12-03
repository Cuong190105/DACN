import sys
from itertools import accumulate
d = sys.stdin.buffer.read().split()                   # A: read all, join output
sys.stdout.write("\n".join(map(str, accumulate(map(int, d[1:])))) + "\n")
