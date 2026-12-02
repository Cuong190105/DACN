#include <cstdio>
#include <cstdlib>
int main() {
    const size_t N = 100u << 20;
    volatile char* p = (volatile char*)std::malloc(N);
    if (!p) return 1;
    for (size_t i = 0; i < N; i += 4096) p[i] = 1;
    size_t s = 0;
    for (size_t i = 0; i < N; i += 4096) s += p[i];
    std::printf("%zu\n", s);
}
