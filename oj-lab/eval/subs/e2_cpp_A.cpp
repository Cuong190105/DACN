// A: CSR arrays
#include <cstdio>
#include <vector>
int main(){ int n; long long m; unsigned long long x; if(scanf("%d %lld %llu",&n,&m,&x)!=3) return 1;
  auto nx=[&]{ x=x*6364136223846793005ULL+1442695040888963407ULL; return (int)((x>>33)%n); };
  std::vector<int> eu(m),ev(m),off(n+1,0); for(long long i=0;i<m;i++){ eu[i]=nx(); ev[i]=nx(); off[eu[i]+1]++; }
  for(int i=0;i<n;i++) off[i+1]+=off[i];
  std::vector<int> adj(m),pos(off.begin(),off.end()-1); for(long long i=0;i<m;i++) adj[pos[eu[i]]++]=ev[i];
  std::vector<int> dist(n,-1),q(n); int h=0,t=0; dist[0]=0; q[t++]=0; long long sum=0; int mx=0;
  while(h<t){ int u=q[h++]; sum+=dist[u]; if(dist[u]>mx) mx=dist[u]; for(int k=off[u];k<off[u+1];k++){ int v=adj[k]; if(dist[v]<0){ dist[v]=dist[u]+1; q[t++]=v; } } }
  printf("%d %lld %d\n",t,sum,mx); }
