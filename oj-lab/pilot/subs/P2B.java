import java.io.*; import java.util.*;
public class P2B { // variant B: BufferedReader.readLine + parseInt
  public static void main(String[] x) throws IOException {
    BufferedReader br=new BufferedReader(new InputStreamReader(System.in));
    int n=Integer.parseInt(br.readLine().trim()); int[] a=new int[n]; for(int i=0;i<n;i++) a[i]=Integer.parseInt(br.readLine().trim()); Arrays.sort(a);
    final long M=1000000007L; long s=0; for(int i=0;i<n;i++) s=(s+(i+1L)%M*a[i])%M; System.out.println(s); } }
