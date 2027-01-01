package app.jewdio.twa;

import android.net.Uri;
import android.webkit.WebView;
import com.getcapacitor.Bridge;

/** Only pages on jewdio.app may use the app's phone features (player, downloads, transfer). */
final class Guard {
    private Guard() {}
    static boolean allowed(Bridge bridge) {
        try {
            WebView wv = bridge.getWebView();
            final String[] url = {null};
            // getUrl must be read on the UI thread.
            if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) url[0] = wv.getUrl();
            else {
                java.util.concurrent.CountDownLatch l = new java.util.concurrent.CountDownLatch(1);
                wv.post(() -> { url[0] = wv.getUrl(); l.countDown(); });
                l.await(2, java.util.concurrent.TimeUnit.SECONDS);
            }
            if (url[0] == null) return false;
            Uri u = Uri.parse(url[0]);
            return "https".equals(u.getScheme()) && BuildConfig.WEB_HOST.equals(u.getHost());
        } catch (Exception e) {
            return false;
        }
    }
}
