import java.util.ArrayList;
public class AllocHeavy {
    public static void main(String[] a) {
        long s = 0;
        for (int r = 0; r < 200; r++) {
            ArrayList<long[]> l = new ArrayList<>();
            for (int i = 0; i < 20000; i++) l.add(new long[64]);
            for (long[] v : l) s += v.length;
        }
        System.out.println(s);
    }
}
