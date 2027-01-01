package app.jewdio.twa;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import androidx.browser.customtabs.CustomTabsClient;
import androidx.browser.customtabs.CustomTabsIntent;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.security.SecureRandom;
import java.util.List;

/**
 * App info for the website, and the one-time move from the old app (Chrome) to this app.
 * The move never puts personal information in a link: Chrome uploads the data under a
 * random one-time code that only this app knows, and this app downloads and deletes it.
 */
@CapacitorPlugin(name = "JewdioApp")
public class JewdioAppPlugin extends Plugin {
    private SharedPreferences prefs() { return getContext().getSharedPreferences("jewdio", Context.MODE_PRIVATE); }

    private boolean guard(PluginCall call) {
        if (Guard.allowed(getBridge())) return true;
        call.reject("not allowed");
        return false;
    }

    @PluginMethod
    public void info(PluginCall call) {
        if (!guard(call)) return;
        JSObject r = new JSObject();
        r.put("version", BuildConfig.VERSION_NAME);
        r.put("versionCode", BuildConfig.VERSION_CODE);
        r.put("transferState", prefs().getString("transferState", "new"));
        r.put("hasBrowser", CustomTabsClient.getPackageName(getContext(), null) != null);
        // Updated from the old app (version 9 or earlier) vs. a brand-new install.
        boolean upgraded = false;
        try {
            android.content.pm.PackageInfo pi = getContext().getPackageManager().getPackageInfo(getContext().getPackageName(), 0);
            upgraded = pi.lastUpdateTime - pi.firstInstallTime > 1000;
        } catch (Exception ignored) {}
        r.put("upgraded", upgraded);
        call.resolve(r);
    }

    /** Opens jewdio.app in Chrome (where the old app kept its data) with a fresh random code. */
    @PluginMethod
    public void openTransfer(PluginCall call) {
        if (!guard(call)) return;
        String pkg = CustomTabsClient.getPackageName(getContext(), null);
        if (pkg == null) { call.reject("no browser"); return; }
        byte[] b = new byte[24]; new SecureRandom().nextBytes(b);
        StringBuilder code = new StringBuilder(); for (byte x : b) code.append(String.format("%02x", x));
        prefs().edit().putString("transferCode", code.toString()).apply();
        Uri uri = Uri.parse("https://" + BuildConfig.WEB_HOST + "/?kaMove=" + code);
        CustomTabsIntent tab = new CustomTabsIntent.Builder().setShowTitle(false).build();
        tab.intent.setPackage(pkg);
        getActivity().runOnUiThread(() -> tab.launchUrl(getActivity(), uri));
        JSObject r = new JSObject(); r.put("code", code.toString()); call.resolve(r);
    }

    @PluginMethod
    public void transferCode(PluginCall call) {
        if (!guard(call)) return;
        JSObject r = new JSObject(); r.put("code", prefs().getString("transferCode", "")); call.resolve(r);
    }

    /** "done" (moved), "fresh" (chose to start fresh), or "new". */
    @PluginMethod
    public void setTransferState(PluginCall call) {
        if (!guard(call)) return;
        String s = call.getString("state", "new");
        prefs().edit().putString("transferState", s).apply();
        if ("done".equals(s) || "fresh".equals(s)) prefs().edit().remove("transferCode").apply();
        call.resolve();
    }
}
