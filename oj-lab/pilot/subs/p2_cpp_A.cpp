// variant A: whole-input fread parser
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <algorithm>
int main(){ std::vector<char> buf; size_t cap=1<<20,len=0; buf.resize(cap);
  for(size_t r; (r=fread(buf.data()+len,1,cap-len,stdin))>0;){ len+=r; if(len==cap){cap*=2; buf.resize(cap);} }
  size_t p=0; auto next=[&]()->long long{ while(p<len&&(buf[p]<'0'||buf[p]>'9')) p++; long long v=0; while(p<len&&buf[p]>='0'&&buf[p]<='9') v=v*10+(buf[p++]-'0'); return v; };
  long long n=next(); std::vector<int> a(n); for(auto&x:a) x=(int)next();
  std::sort(a.begin(),a.end()); const unsigned long long M=1000000007ULL; unsigned long long s=0;
  for(long long i=0;i<n;i++) s=(s+(unsigned long long)(i+1)%M*(unsigned long long)a[i])%M;
  printf("%llu\n",s); }
