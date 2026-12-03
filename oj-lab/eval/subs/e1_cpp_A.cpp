// A: two rolling rows (cache-resident)
#include <cstdio>
#include <vector>
#include <cstdint>
int main(){ int n; unsigned long long x; if(scanf("%d %llu",&n,&x)!=2) return 1;
  auto nx=[&]{ x=x*6364136223846793005ULL+1442695040888963407ULL; return (int)((x>>33)%4); };
  std::vector<char> a(n),b(n); for(auto&c:a) c=nx(); for(auto&c:b) c=nx();
  std::vector<int> prev(n+1,0),cur(n+1,0);
  for(int i=0;i<n;i++){ cur[0]=0; for(int j=0;j<n;j++) cur[j+1]= a[i]==b[j]? prev[j]+1 : (prev[j+1]>cur[j]?prev[j+1]:cur[j]); std::swap(prev,cur); }
  printf("%d\n",prev[n]); }
