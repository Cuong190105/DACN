import java.io.*;
public class E3B { public static void main(String[] a) throws IOException {   // B: println with autoflush on every line
  BufferedReader br=new BufferedReader(new InputStreamReader(System.in)); int n=Integer.parseInt(br.readLine().trim());
  PrintStream out=new PrintStream(new FileOutputStream(FileDescriptor.out), true); long s=0;
  for(int i=0;i<n;i++){ s+=Long.parseLong(br.readLine().trim()); out.println(s); } } }
