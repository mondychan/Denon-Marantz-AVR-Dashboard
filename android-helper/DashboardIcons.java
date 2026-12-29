import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.os.Looper;
import android.util.Base64;
import java.io.ByteArrayOutputStream;

// Use Android's own resource resolver for vector, adaptive and split APK icons.
public final class DashboardIcons {
    public static void main(String[] args) throws Exception {
        if (args.length > 32) return;
        Looper.prepareMainLooper();
        Class<?> thread = Class.forName("android.app.ActivityThread");
        Object app = thread.getMethod("systemMain").invoke(null);
        Context context = (Context)thread.getMethod("getSystemContext").invoke(app);
        PackageManager pm = context.getPackageManager();
        for (String name : args) {
            if (!name.matches("[a-zA-Z0-9_]+(\\.[a-zA-Z0-9_]+)+")) continue;
            try {
                Drawable icon = pm.getApplicationIcon(name);
                Bitmap image = Bitmap.createBitmap(96, 96, Bitmap.Config.ARGB_8888);
                icon.setBounds(0, 0, 96, 96);
                icon.draw(new Canvas(image));
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                image.compress(Bitmap.CompressFormat.PNG, 100, out);
                image.recycle();
                System.out.println(name + " " + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP));
            } catch (PackageManager.NameNotFoundException | RuntimeException ignored) {
                // App disabled, removed or without accessible drawable.
            }
        }
        System.out.flush();
    }
}
