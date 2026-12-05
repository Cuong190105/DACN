// d1 components after M random unions on N nodes (LCG). B: parent in a HashMap<Integer,Integer> (absent = root).
import java.io.*;
import java.util.*;
public class D1B {
    static HashMap<Integer, Integer> p = new HashMap<>(), sz = new HashMap<>();
    static int par(int v) { return p.getOrDefault(v, v); }
    static int find(int v) { while (par(v) != v) { int g = par(par(v)); p.put(v, g); v = g; } return v; }
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken()); long m = Long.parseLong(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        long comp = n;
        for (long i = 0; i < m; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L; int u = (int) Long.remainderUnsigned(x >>> 33, n);
            x = x * 6364136223846793005L + 1442695040888963407L; int v = (int) Long.remainderUnsigned(x >>> 33, n);
            u = find(u); v = find(v);
            if (u == v) continue;
            int su = sz.getOrDefault(u, 1), sv = sz.getOrDefault(v, 1);
            if (su < sv) { int t = u; u = v; v = t; }
            p.put(v, u); sz.put(u, su + sv); comp--;
        }
        System.out.println(comp);
    }
}
