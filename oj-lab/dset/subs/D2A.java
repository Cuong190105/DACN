// d2 distinct substrings of length L (<= 32) of an LCG string over ACGT. A: 2-bit codes in a long[], sort, count.
import java.io.*;
import java.util.*;
public class D2A {
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken()), L = Integer.parseInt(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        long mask = L == 32 ? -1L : (1L << (2 * L)) - 1, h = 0;
        long[] codes = new long[Math.max(0, n - L + 1)];
        int c = 0;
        for (int i = 0; i < n; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L;
            h = ((h << 2) | ((x >>> 33) & 3)) & mask;
            if (i >= L - 1) codes[c++] = h;
        }
        Arrays.sort(codes);    // codes fit in 2L <= 62 bits for L <= 31: signed order is fine for counting runs
        long d = codes.length == 0 ? 0 : 1;
        for (int i = 1; i < codes.length; i++) if (codes[i] != codes[i - 1]) d++;
        System.out.println(d);
    }
}
