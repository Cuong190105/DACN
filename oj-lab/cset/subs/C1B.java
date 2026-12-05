// c1 primes <= N. B: full sieve, int per number.
import java.io.*;
public class C1B {
    public static void main(String[] args) throws IOException {
        int n = Integer.parseInt(new BufferedReader(new InputStreamReader(System.in)).readLine().trim());
        int[] c = new int[n + 1];
        long cnt = 0;
        for (int i = 2; i <= n; i++)
            if (c[i] == 0) {
                cnt++;
                if ((long) i * i <= n) for (int j = i * i; j <= n; j += i) c[j] = 1;
            }
        System.out.println(cnt);
    }
}
