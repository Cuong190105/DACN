import java.io.*; import java.util.*;
public class P3A { // variant A: sort + scan
  static DataInputStream in = new DataInputStream(new BufferedInputStream(System.in, 1<<16));
  static int nextInt() throws IOException { int r=0,b=in.read(); while(b<'0') b=in.read(); while(b>='0'){ r=r*10+(b-'0'); b=in.read(); } return r; }
  public static void main(String[] x) throws IOException {
    int n=nextInt(); int[] a=new int[n]; for(int i=0;i<n;i++) a[i]=nextInt(); Arrays.sort(a);
    long d=0; int best=0,bv=0; for(int i=0;i<n;){ int j=i; while(j<n&&a[j]==a[i]) j++; d++; if(j-i>best){best=j-i;bv=a[i];} i=j; }
    System.out.println(d+" "+best+" "+bv); } }
