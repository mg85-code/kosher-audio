package app.jewdio.twa;

import android.content.Context;
import android.util.Base64;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Episode downloads saved inside the app, so they play with no internet. */
@CapacitorPlugin(name = "JewdioDownloads")
public class DownloadsPlugin extends Plugin {
    private final ExecutorService pool = Executors.newFixedThreadPool(2);

    static File dir(Context c) { File d = new File(c.getFilesDir(), "downloads"); if (!d.exists()) d.mkdirs(); return d; }
    static String name(String id) { return Base64.encodeToString(id.getBytes(StandardCharsets.UTF_8), Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING) + ".audio"; }
    static File fileFor(Context c, String id) { return new File(dir(c), name(id == null ? "" : id)); }
    static String idOf(String fileName) {
        try { return new String(Base64.decode(fileName.replace(".audio", ""), Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING), StandardCharsets.UTF_8); }
        catch (Exception e) { return null; }
    }

    private boolean guard(PluginCall call) {
        if (Guard.allowed(getBridge())) return true;
        call.reject("not allowed");
        return false;
    }

    @PluginMethod
    public void download(PluginCall call) {
        if (!guard(call)) return;
        final String id = call.getString("id", "");
        final String url = call.getString("url", "");
        if (id.isEmpty() || !(url.startsWith("https://") || url.startsWith("http://"))) { call.reject("bad input"); return; }
        call.setKeepAlive(false);
        pool.execute(() -> {
            File out = fileFor(getContext(), id), part = new File(out.getPath() + ".part");
            try {
                String u = url; HttpURLConnection con = null;
                for (int hop = 0; hop < 8; hop++) {
                    con = (HttpURLConnection) new URL(u).openConnection();
                    con.setInstanceFollowRedirects(false);
                    con.setConnectTimeout(20000); con.setReadTimeout(30000);
                    con.setRequestProperty("User-Agent", "Jewdio/10 (Android)");
                    int code = con.getResponseCode();
                    if (code >= 300 && code < 400 && con.getHeaderField("Location") != null) {
                        u = new URL(new URL(u), con.getHeaderField("Location")).toString(); con.disconnect(); continue;
                    }
                    if (code != 200) throw new RuntimeException("http " + code);
                    break;
                }
                long total = con.getContentLengthLong(), got = 0, lastSent = 0;
                try (InputStream in = con.getInputStream(); FileOutputStream fo = new FileOutputStream(part)) {
                    byte[] buf = new byte[64 * 1024]; int n;
                    while ((n = in.read(buf)) > 0) {
                        fo.write(buf, 0, n); got += n;
                        if (got - lastSent > 512 * 1024) { lastSent = got; JSObject p = new JSObject(); p.put("id", id); p.put("loaded", got); p.put("total", total); notifyListeners("progress", p); }
                    }
                }
                if (got < 1024) throw new RuntimeException("empty");
                if (total > 0 && got < total) throw new RuntimeException("incomplete");
                if (!part.renameTo(out)) throw new RuntimeException("rename");
                JSObject r = new JSObject(); r.put("id", id); r.put("size", got); call.resolve(r);
            } catch (Exception e) {
                part.delete();
                call.reject("download failed: " + e.getMessage());
            }
        });
    }

    @PluginMethod
    public void has(PluginCall call) {
        if (!guard(call)) return;
        File f = fileFor(getContext(), call.getString("id", ""));
        JSObject r = new JSObject(); r.put("exists", f.exists() && f.length() > 0); r.put("size", f.exists() ? f.length() : 0); call.resolve(r);
    }

    @PluginMethod
    public void remove(PluginCall call) {
        if (!guard(call)) return;
        File f = fileFor(getContext(), call.getString("id", ""));
        boolean ok = !f.exists() || f.delete();
        JSObject r = new JSObject(); r.put("removed", ok); call.resolve(r);
    }

    @PluginMethod
    public void list(PluginCall call) {
        if (!guard(call)) return;
        JSArray a = new JSArray(); long total = 0;
        File[] fs = dir(getContext()).listFiles();
        if (fs != null) for (File f : fs) {
            if (!f.getName().endsWith(".audio")) continue;
            String id = idOf(f.getName()); if (id == null) continue;
            JSObject o = new JSObject(); o.put("id", id); o.put("size", f.length()); a.put(o); total += f.length();
        }
        JSObject r = new JSObject(); r.put("items", a); r.put("bytes", total); call.resolve(r);
    }
}
