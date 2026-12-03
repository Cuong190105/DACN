import java.util.*;
public class E2A { public static void main(String[] s){ Scanner sc=new Scanner(System.in); int n=sc.nextInt(); int m=(int)sc.nextLong(); long x=Long.parseUnsignedLong(sc.next());
  int[] eu=new int[m],ev=new int[m],off=new int[n+1];
  for(int i=0;i<m;i++){ x=x*6364136223846793005L+1442695040888963407L; eu[i]=(int)Long.remainderUnsigned(x>>>33,n);
                        x=x*6364136223846793005L+1442695040888963407L; ev[i]=(int)Long.remainderUnsigned(x>>>33,n); off[eu[i]+1]++; }
  for(int i=0;i<n;i++) off[i+1]+=off[i];
  int[] adj=new int[m],pos=Arrays.copyOf(off,n); for(int i=0;i<m;i++) adj[pos[eu[i]]++]=ev[i];
  int[] dist=new int[n],q=new int[n]; Arrays.fill(dist,-1); int h=0,t=0; dist[0]=0; q[t++]=0; long sum=0; int mx=0;
  while(h<t){ int u=q[h++]; sum+=dist[u]; mx=Math.max(mx,dist[u]); for(int k=off[u];k<off[u+1];k++){ int v=adj[k]; if(dist[v]<0){ dist[v]=dist[u]+1; q[t++]=v; } } }
  System.out.println(t+" "+sum+" "+mx); } }
