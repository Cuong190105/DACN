import java.io.*; import java.util.*;
public class P3B { // variant B: HashMap<Integer,Integer> (boxing, GC)
  static DataInputStream in = new DataInputStream(new BufferedInputStream(System.in, 1<<16));
  static int nextInt() throws IOException { int r=0,b=in.read(); while(b<'0') b=in.read(); while(b>='0'){ r=r*10+(b-'0'); b=in.read(); } return r; }
  public static void main(String[] x) throws IOException {
    int n=nextInt(); HashMap<Integer,Integer> f=new HashMap<>(); for(int i=0;i<n;i++) f.merge(nextInt(),1,Integer::sum);
    int best=0,bv=0; for(Map.Entry<Integer,Integer> e:f.entrySet()){ int k=e.getKey(),v=e.getValue(); if(v>best||(v==best&&k<bv)){best=v;bv=k;} }
    System.out.println(f.size()+" "+best+" "+bv); } }
