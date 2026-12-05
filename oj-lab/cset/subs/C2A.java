// c2 most frequent value (smallest on ties) among N LCG values in [0, M). A: sort an int[], then one scan.
import java.io.*;
import java.util.*;
public class C2A {
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken());
        long m = Long.parseLong(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        int[] a = new int[n];
        for (int i = 0; i < n; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L;
            a[i] = (int) Long.remainderUnsigned(x >>> 33, m);
        }
        Arrays.sort(a);
        int best = 0, bc = 0;
        for (int i = 0; i < n;) {
            int j = i;
            while (j < n && a[j] == a[i]) j++;
            if (j - i > bc) { bc = j - i; best = a[i]; }
            i = j;
        }
        System.out.println(best + " " + bc);
    }
}
