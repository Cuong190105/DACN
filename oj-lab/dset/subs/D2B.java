// d2 distinct substrings of length L of an LCG string over ACGT. B: HashSet<String> of the substrings.
import java.io.*;
import java.util.*;
public class D2B {
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken()), L = Integer.parseInt(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        char[] s = new char[n];
        for (int i = 0; i < n; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L;
            s[i] = "ACGT".charAt((int) ((x >>> 33) & 3));
        }
        String str = new String(s);
        HashSet<String> seen = new HashSet<>();
        for (int i = 0; i + L <= n; i++) seen.add(str.substring(i, i + L));
        System.out.println(seen.size());
    }
}
