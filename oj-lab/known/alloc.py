s = 0
for r in range(200):
    l = [[0]*64 for _ in range(20000)]
    for v in l:
        s += len(v)
print(s)
