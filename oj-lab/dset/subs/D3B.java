// d3 0/1 knapsack, n items (LCG weights 1..W/20, values 1..1000), capacity W. B: full (n+1) x (W+1) table.
import java.io.*;
import java.util.*;
public class D3B {
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken()), W = Integer.parseInt(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        int[] w = new int[n], v = new int[n];
        for (int i = 0; i < n; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L; w[i] = 1 + (int) Long.remainderUnsigned(x >>> 33, W / 20);
            x = x * 6364136223846793005L + 1442695040888963407L; v[i] = 1 + (int) Long.remainderUnsigned(x >>> 33, 1000);
        }
        int[][] dp = new int[n + 1][W + 1];
        for (int i = 1; i <= n; i++)
            for (int c = 0; c <= W; c++) {
                dp[i][c] = dp[i - 1][c];
                if (c >= w[i - 1]) dp[i][c] = Math.max(dp[i][c], dp[i - 1][c - w[i - 1]] + v[i - 1]);
            }
        System.out.println(dp[n][W]);
    }
}
