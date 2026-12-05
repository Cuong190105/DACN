// c3 C = A*B mod 2^32 (N x N, LCG entries), print the sum of C mod 2^32. B: i-j-k loop order (column stride on B).
import java.io.*;
import java.util.*;
public class C3B {
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        int[] a = new int[n * n], b = new int[n * n], c = new int[n * n];
        for (int[] v : new int[][]{a, b})
            for (int i = 0; i < v.length; i++) { x = x * 6364136223846793005L + 1442695040888963407L; v[i] = (int) (x >>> 32); }
        for (int i = 0; i < n; i++)
            for (int j = 0; j < n; j++) {
                int acc = 0;
                for (int k = 0; k < n; k++) acc += a[i * n + k] * b[k * n + j];
                c[i * n + j] = acc;
            }
        int s = 0;
        for (int e : c) s += e;
        System.out.println(Integer.toUnsignedString(s));
    }
}
