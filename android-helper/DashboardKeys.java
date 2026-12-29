import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.Method;

// Transient ADB shell companion for Android versions with Java-based /system/bin/input.
// Only numeric key events on stdin. No network listener, files, or general commands.
public final class DashboardKeys {
    public static void main(String[] args) throws Exception {
        Method input = Class.forName("com.android.commands.input.Input")
            .getMethod("main", String[].class);
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, "US-ASCII"));
        System.out.println("READY");
        System.out.flush();
        String key;
        while ((key = reader.readLine()) != null) {
            if (!key.matches("[0-9]{1,3}") || Integer.parseInt(key) > 288) return;
            input.invoke(null, (Object) new String[]{"keyevent", key});
            System.out.println("SENT " + key);
            System.out.flush();
        }
    }
}
