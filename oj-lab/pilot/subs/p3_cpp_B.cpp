// variant B: unordered_map
#include <cstdio>
#include <unordered_map>
int main(){ int n; if(scanf("%d",&n)!=1) return 1; std::unordered_map<int,int> f;
  for(int i=0;i<n;i++){ int x; if(scanf("%d",&x)!=1) return 1; f[x]++; }
  int best=0,bv=0; for(auto&[k,v]:f) if(v>best||(v==best&&k<bv)){best=v;bv=k;}
  printf("%zu %d %d\n",f.size(),best,bv); }
