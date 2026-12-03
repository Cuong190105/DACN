import java.util.*;
public class E1A { public static void main(String[] s){ Scanner sc=new Scanner(System.in); int n=sc.nextInt(); long x=Long.parseUnsignedLong(sc.next());
  byte[] a=new byte[n],b=new byte[n];
  for(int i=0;i<n;i++){ x=x*6364136223846793005L+1442695040888963407L; a[i]=(byte)Long.remainderUnsigned(x>>>33,4); }
  for(int i=0;i<n;i++){ x=x*6364136223846793005L+1442695040888963407L; b[i]=(byte)Long.remainderUnsigned(x>>>33,4); }
  int[] prev=new int[n+1],cur=new int[n+1];
  for(int i=0;i<n;i++){ cur[0]=0; for(int j=0;j<n;j++) cur[j+1]= a[i]==b[j]? prev[j]+1 : Math.max(prev[j+1],cur[j]); int[] t=prev; prev=cur; cur=t; }
  System.out.println(prev[n]); } }
