// variant A: sort + scan
#include <cstdio>
#include <vector>
#include <algorithm>
int main(){ int n; if(scanf("%d",&n)!=1) return 1; std::vector<int> a(n); for(auto&x:a) if(scanf("%d",&x)!=1) return 1;
  std::sort(a.begin(),a.end()); long long d=0; int best=0,bv=0;
  for(int i=0;i<n;){ int j=i; while(j<n&&a[j]==a[i]) j++; d++; if(j-i>best){best=j-i;bv=a[i];} i=j; }
  printf("%lld %d %d\n",d,best,bv); }
