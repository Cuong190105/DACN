n = int(input())                              # variant B: input() + manual dict
f = {}
for _ in range(n):
    x = int(input())
    f[x] = f.get(x, 0) + 1
best = 0; bv = 0
for k, v in f.items():
    if v > best or (v == best and k < bv):
        best, bv = v, k
print(len(f), best, bv)
