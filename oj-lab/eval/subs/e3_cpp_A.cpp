// A: buffered output
#include <cstdio>
#include <vector>
int main(){ int n; if(scanf("%d",&n)!=1) return 1; static char buf[1<<16]; setvbuf(stdout,buf,_IOFBF,sizeof buf);
  long long s=0; for(int i=0;i<n;i++){ long long v; if(scanf("%lld",&v)!=1) return 1; s+=v; printf("%lld\n",s); } }
