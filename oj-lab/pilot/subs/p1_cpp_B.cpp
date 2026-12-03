// variant B: sieves with every i (no primality check), more marking work
#include <cstdio>
#include <vector>
int main(){ long long n; if(scanf("%lld",&n)!=1) return 1;
  std::vector<char> c(n+1,1); c[0]=0; if(n>=1) c[1]=0;
  for(long long i=2;i*i<=n;i++) for(long long j=i*i;j<=n;j+=i) c[j]=0;
  const long long M=1000000007; long long cnt=0,s=0;
  for(long long i=2;i<=n;i++) if(c[i]){cnt++; s+=i; if(s>=M) s%=M;}
  printf("%lld %lld\n",cnt,s%M); }
