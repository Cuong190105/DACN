import java.util.*;
public class E1B { public static void main(String[] s){ Scanner sc=new Scanner(System.in); int n=sc.nextInt(); long x=Long.parseUnsignedLong(sc.next());
  byte[] a=new byte[n],b=new byte[n];
  for(int i=0;i<n;i++){ x=x*6364136223846793005L+1442695040888963407L; a[i]=(byte)Long.remainderUnsigned(x>>>33,4); }
  for(int i=0;i<n;i++){ x=x*6364136223846793005L+1442695040888963407L; b[i]=(byte)Long.remainderUnsigned(x>>>33,4); }
  int W=n+1; int[] d=new int[W*W];
  for(int i=1;i<=n;i++) for(int j=1;j<=n;j++) d[i*W+j]= a[i-1]==b[j-1]? d[(i-1)*W+j-1]+1 : Math.max(d[(i-1)*W+j],d[i*W+j-1]);
  System.out.println(d[n*W+n]); } }
