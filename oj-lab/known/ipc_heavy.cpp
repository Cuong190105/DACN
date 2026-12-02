#include <cstdio>
#include <cstdint>
int main() {
    uint64_t a=1,b=2,c=3,d=4,e=5,f=6,g=7,h=8;
    for (uint64_t i = 0; i < 1000000000ULL; ++i) {
        a=a*6364136223846793005ULL+1; b=b*6364136223846793005ULL+3;
        c=c*6364136223846793005ULL+5; d=d*6364136223846793005ULL+7;
        e=e*6364136223846793005ULL+9; f=f*6364136223846793005ULL+11;
        g=g*6364136223846793005ULL+13; h=h*6364136223846793005ULL+15;
    }
    std::printf("%llu\n",(unsigned long long)(a^b^c^d^e^f^g^h));
}
