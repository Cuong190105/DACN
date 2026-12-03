import java.io.*;
public class P1A { public static void main(String[] a) throws IOException {
  int n = Integer.parseInt(new BufferedReader(new InputStreamReader(System.in)).readLine().trim());
  boolean[] comp = new boolean[n+1];
  for (long i=2;i*i<=n;i++) if(!comp[(int)i]) for(long j=i*i;j<=n;j+=i) comp[(int)j]=true;
  final long M=1000000007L; long cnt=0,s=0;
  for (int i=2;i<=n;i++) if(!comp[i]){cnt++; s+=i; if(s>=M) s%=M;}
  System.out.println(cnt+" "+(s%M)); } }
