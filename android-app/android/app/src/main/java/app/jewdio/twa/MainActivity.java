package app.jewdio.twa;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(JewdioPlayerPlugin.class);
        registerPlugin(DownloadsPlugin.class);
        registerPlugin(JewdioAppPlugin.class);
        super.onCreate(savedInstanceState);
        openLink(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        openLink(intent);
    }

    /** A shared jewdio.app link (podcast or episode) opens inside the app at that page. */
    private void openLink(Intent intent) {
        if (intent == null || intent.getData() == null || bridge == null) return;
        Uri u = intent.getData();
        if ("https".equals(u.getScheme()) && BuildConfig.WEB_HOST.equals(u.getHost())
                && (u.getEncodedFragment() != null || (u.getPath() != null && u.getPath().length() > 1) || u.getQuery() != null)) {
            bridge.getWebView().post(() -> bridge.getWebView().loadUrl(u.toString()));
        }
        // jewdio://move (coming back from the one-time move in Chrome): just return to the app; the page finishes the move.
    }
}
