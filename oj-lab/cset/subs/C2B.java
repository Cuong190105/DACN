// c2 most frequent value (smallest on ties) among N LCG values in [0, M). B: HashMap<Integer, Integer> (boxing).
import java.io.*;
import java.util.*;
public class C2B {
    public static void main(String[] args) throws IOException {
        StringTokenizer st = new StringTokenizer(new BufferedReader(new InputStreamReader(System.in)).readLine());
        int n = Integer.parseInt(st.nextToken());
        long m = Long.parseLong(st.nextToken());
        long x = Long.parseUnsignedLong(st.nextToken());
        HashMap<Integer, Integer> cnt = new HashMap<>();
        for (int i = 0; i < n; i++) {
            x = x * 6364136223846793005L + 1442695040888963407L;
            cnt.merge((int) Long.remainderUnsigned(x >>> 33, m), 1, Integer::sum);
        }
        int best = 0, bc = 0;
        for (Map.Entry<Integer, Integer> e : cnt.entrySet()) {
            int k = e.getKey(), v = e.getValue();
            if (v > bc || (v == bc && k < best)) { bc = v; best = k; }
        }
        System.out.println(best + " " + bc);
    }
}
