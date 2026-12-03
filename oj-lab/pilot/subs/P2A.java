import java.io.*; import java.util.*;
public class P2A { // variant A: DataInputStream byte parser
  static DataInputStream in = new DataInputStream(new BufferedInputStream(System.in, 1<<16));
  static int nextInt() throws IOException { int r=0,b=in.read(); while(b<'0') b=in.read(); while(b>='0'){ r=r*10+(b-'0'); b=in.read(); } return r; }
  public static void main(String[] x) throws IOException {
    int n=nextInt(); int[] a=new int[n]; for(int i=0;i<n;i++) a[i]=nextInt(); Arrays.sort(a);
    final long M=1000000007L; long s=0; for(int i=0;i<n;i++) s=(s+(i+1L)%M*a[i])%M; System.out.println(s); } }
