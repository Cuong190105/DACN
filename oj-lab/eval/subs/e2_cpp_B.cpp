// B: vector<vector<int>> adjacency lists
#include <cstdio>
#include <vector>
int main(){ int n; long long m; unsigned long long x; if(scanf("%d %lld %llu",&n,&m,&x)!=3) return 1;
  auto nx=[&]{ x=x*6364136223846793005ULL+1442695040888963407ULL; return (int)((x>>33)%n); };
  std::vector<std::vector<int>> g(n); for(long long i=0;i<m;i++){ int u=nx(); int v=nx(); g[u].push_back(v); }
  std::vector<int> dist(n,-1),q(n); int h=0,t=0; dist[0]=0; q[t++]=0; long long sum=0; int mx=0;
  while(h<t){ int u=q[h++]; sum+=dist[u]; if(dist[u]>mx) mx=dist[u]; for(int v:g[u]) if(dist[v]<0){ dist[v]=dist[u]+1; q[t++]=v; } }
  printf("%d %lld %d\n",t,sum,mx); }
