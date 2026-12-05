// c1 primes <= N. A: odd-only sieve, boolean per odd number.
import java.io.*;
public class C1A {
    public static void main(String[] args) throws IOException {
        long n = Long.parseLong(new BufferedReader(new InputStreamReader(System.in)).readLine().trim());
        if (n < 2) { System.out.println(0); return; }
        int m = (int) ((n - 1) / 2);
        boolean[] c = new boolean[m + 1];
        long cnt = 1;
        for (int i = 1; i <= m; i++)
            if (!c[i]) {
                cnt++;
                long p = 2L * i + 1;
                if (p * p <= n) for (long j = (p * p - 1) / 2; j <= m; j += p) c[(int) j] = true;
            }
        System.out.println(cnt);
    }
}
