public class CpuLoop {
    public static void main(String[] a) {
        long x = 1;
        for (long i = 0; i < 400_000_000L; i++)
            x = x * 6364136223846793005L + 1442695040888963407L;
        System.out.println(Long.toUnsignedString(x));
    }
}
