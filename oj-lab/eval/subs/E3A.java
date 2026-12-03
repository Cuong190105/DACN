import java.io.*;
public class E3A { public static void main(String[] a) throws IOException {   // A: BufferedReader + StringBuilder
  BufferedReader br=new BufferedReader(new InputStreamReader(System.in)); int n=Integer.parseInt(br.readLine().trim());
  StringBuilder sb=new StringBuilder(); long s=0; for(int i=0;i<n;i++){ s+=Long.parseLong(br.readLine().trim()); sb.append(s).append('\n'); }
  System.out.print(sb); } }
