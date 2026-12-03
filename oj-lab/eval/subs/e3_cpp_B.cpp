// B: std::endl after every line (flush = one write() per line)
#include <iostream>
int main(){ std::ios::sync_with_stdio(false); std::cin.tie(nullptr); int n; std::cin>>n; long long s=0;
  for(int i=0;i<n;i++){ long long v; std::cin>>v; s+=v; std::cout<<s<<std::endl; } }
