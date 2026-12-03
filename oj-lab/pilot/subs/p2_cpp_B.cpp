// variant B: iostream with sync off
#include <iostream>
#include <vector>
#include <algorithm>
int main(){ std::ios::sync_with_stdio(false); std::cin.tie(nullptr);
  long long n; std::cin>>n; std::vector<int> a(n); for(auto&x:a) std::cin>>x;
  std::sort(a.begin(),a.end()); const unsigned long long M=1000000007ULL; unsigned long long s=0;
  for(long long i=0;i<n;i++) s=(s+(unsigned long long)(i+1)%M*(unsigned long long)a[i])%M;
  std::cout<<s<<"\n"; }
