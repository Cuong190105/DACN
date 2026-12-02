#include <cstdio>
#include <cstdint>
int main() {
    uint64_t x = 1;
    for (uint64_t i = 0; i < 1600000000ULL; ++i)
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
    std::printf("%llu\n", (unsigned long long)x);
}
