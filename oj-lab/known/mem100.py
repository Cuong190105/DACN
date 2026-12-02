N = 100 * 1024 * 1024
b = bytearray(N)
for i in range(0, N, 4096):
    b[i] = 1
print(sum(b[i] for i in range(0, N, 4096)))
