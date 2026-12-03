n = int(input())                              # variant B: input() per line
a = [int(input()) for _ in range(n)]
a.sort()
M = 1000000007
s = 0
for i in range(n):
    s = (s + (i + 1) * a[i]) % M
print(s)
