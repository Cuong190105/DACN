// d1 components after M random unions on N nodes (LCG). A: parent/size arrays, path halving, union by size.
import java.io.*;
import java.util.*;
public class D1A {
    static int[] p;
    static int find(int v) { while (p[v] != v) { p[v] = p[p[v]]; v = p[v]; } return v; }
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken()); long m = Long.parseLong(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        p = new int[n]; int[] sz = new int[n];
        for (int i = 0; i < n; i++) { p[i] = i; sz[i] = 1; }
        long comp = n;
        for (long i = 0; i < m; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L; int u = (int) Long.remainderUnsigned(x >>> 33, n);
            x = x * 6364136223846793005L + 1442695040888963407L; int v = (int) Long.remainderUnsigned(x >>> 33, n);
            u = find(u); v = find(v);
            if (u == v) continue;
            if (sz[u] < sz[v]) { int t = u; u = v; v = t; }
            p[v] = u; sz[u] += sz[v]; comp--;
        }
        System.out.println(comp);
    }
}
