// B: full (n+1)^2 table (streams through memory)
#include <cstdio>
#include <vector>
int main(){ int n; unsigned long long x; if(scanf("%d %llu",&n,&x)!=2) return 1;
  auto nx=[&]{ x=x*6364136223846793005ULL+1442695040888963407ULL; return (int)((x>>33)%4); };
  std::vector<char> a(n),b(n); for(auto&c:a) c=nx(); for(auto&c:b) c=nx();
  size_t W=n+1; std::vector<int> d(W*W,0);
  for(int i=1;i<=n;i++) for(int j=1;j<=n;j++) d[i*W+j]= a[i-1]==b[j-1]? d[(i-1)*W+j-1]+1 : (d[(i-1)*W+j]>d[i*W+j-1]?d[(i-1)*W+j]:d[i*W+j-1]);
  printf("%d\n",d[n*W+n]); }
