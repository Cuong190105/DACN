import java.util.*;
public class E2B { public static void main(String[] s){ Scanner sc=new Scanner(System.in); int n=sc.nextInt(); int m=(int)sc.nextLong(); long x=Long.parseUnsignedLong(sc.next());
  ArrayList<Integer>[] g=new ArrayList[n]; for(int i=0;i<n;i++) g[i]=new ArrayList<>();   // B: boxed adjacency lists
  for(int i=0;i<m;i++){ x=x*6364136223846793005L+1442695040888963407L; int u=(int)Long.remainderUnsigned(x>>>33,n);
                        x=x*6364136223846793005L+1442695040888963407L; int v=(int)Long.remainderUnsigned(x>>>33,n); g[u].add(v); }
  int[] dist=new int[n],q=new int[n]; Arrays.fill(dist,-1); int h=0,t=0; dist[0]=0; q[t++]=0; long sum=0; int mx=0;
  while(h<t){ int u=q[h++]; sum+=dist[u]; mx=Math.max(mx,dist[u]); for(int v:g[u]) if(dist[v]<0){ dist[v]=dist[u]+1; q[t++]=v; } }
  System.out.println(t+" "+sum+" "+mx); } }
