package app.jewdio.twa;

import android.content.ComponentName;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MediaMetadata;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.PlaybackParameters;
import androidx.media3.common.Player;
import androidx.media3.session.MediaController;
import androidx.media3.session.SessionToken;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.common.util.concurrent.ListenableFuture;
import com.google.common.util.concurrent.MoreExecutors;
import java.io.File;
import java.util.ArrayList;
import java.util.List;

/** Bridge between the website and the native player (PlaybackService). */
@CapacitorPlugin(name = "JewdioPlayer")
public class JewdioPlayerPlugin extends Plugin {
    private final Handler main = new Handler(Looper.getMainLooper());
    private MediaController controller;
    private ListenableFuture<MediaController> future;
    private final List<Runnable> waiting = new ArrayList<>();
    private String currentId = "";
    private boolean ended = false;
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            sendState();
            if (controller != null && controller.isPlaying()) main.postDelayed(this, 500);
        }
    };

    private void withController(Runnable r) {
        main.post(() -> {
            if (controller != null) { r.run(); return; }
            waiting.add(r);
            if (future != null) return;
            SessionToken token = new SessionToken(getContext(), new ComponentName(getContext(), PlaybackService.class));
            future = new MediaController.Builder(getContext(), token).buildAsync();
            future.addListener(() -> {
                try {
                    controller = future.get();
                    controller.addListener(new Player.Listener() {
                        @Override public void onIsPlayingChanged(boolean isPlaying) {
                            sendState();
                            main.removeCallbacks(tick);
                            if (isPlaying) main.postDelayed(tick, 500);
                        }
                        @Override public void onPlaybackStateChanged(int state) {
                            if (state == Player.STATE_ENDED) { ended = true; }
                            sendState();
                        }
                        @Override public void onPlayerError(PlaybackException error) {
                            JSObject o = stateObject();
                            o.put("error", error.getErrorCodeName());
                            notifyListeners("state", o);
                        }
                        @Override public void onPositionDiscontinuity(Player.PositionInfo a, Player.PositionInfo b, int reason) { sendState(); }
                        @Override public void onPlaybackParametersChanged(PlaybackParameters p) { sendState(); }
                    });
                    for (Runnable w : waiting) w.run();
                    waiting.clear();
                } catch (Exception e) {
                    future = null;
                }
            }, MoreExecutors.directExecutor());
        });
    }

    private JSObject stateObject() {
        JSObject o = new JSObject();
        o.put("id", currentId);
        if (controller == null) { o.put("playing", false); return o; }
        o.put("playing", controller.isPlaying());
        o.put("playWhenReady", controller.getPlayWhenReady());
        o.put("buffering", controller.getPlaybackState() == Player.STATE_BUFFERING);
        o.put("ended", controller.getPlaybackState() == Player.STATE_ENDED);
        o.put("position", Math.max(0, controller.getCurrentPosition()) / 1000.0);
        long d = controller.getDuration();
        o.put("duration", d > 0 ? d / 1000.0 : 0);
        o.put("rate", controller.getPlaybackParameters().speed);
        return o;
    }

    private void sendState() { notifyListeners("state", stateObject()); }

    private boolean guard(PluginCall call) {
        if (Guard.allowed(getBridge())) return true;
        call.reject("not allowed");
        return false;
    }

    @PluginMethod
    public void load(PluginCall call) {
        if (!guard(call)) return;
        String id = call.getString("id", "");
        String url = call.getString("url", "");
        String title = call.getString("title", "");
        String artist = call.getString("artist", "");
        String artwork = call.getString("artwork", "");
        double start = call.getDouble("position", 0.0);
        float rate = call.getFloat("rate", 1f);
        boolean autoplay = call.getBoolean("autoplay", true);
        File local = DownloadsPlugin.fileFor(getContext(), id);
        Uri uri = local.exists() && local.length() > 0 ? Uri.fromFile(local) : Uri.parse(url);
        withController(() -> {
            MediaMetadata.Builder md = new MediaMetadata.Builder().setTitle(title).setArtist(artist).setDisplayTitle(title);
            if (artwork != null && artwork.startsWith("https://")) md.setArtworkUri(Uri.parse(artwork));
            MediaItem item = new MediaItem.Builder().setMediaId(id).setUri(uri).setMediaMetadata(md.build()).build();
            currentId = id; ended = false;
            controller.setMediaItem(item, (long) (start * 1000));
            controller.setPlaybackParameters(new PlaybackParameters(rate));
            controller.prepare();
            controller.setPlayWhenReady(autoplay);
            JSObject r = new JSObject();
            r.put("local", uri.getScheme() != null && uri.getScheme().equals("file"));
            call.resolve(r);
        });
    }

    @PluginMethod public void play(PluginCall call) { if (!guard(call)) return; withController(() -> { if (controller.getPlaybackState() == Player.STATE_ENDED) controller.seekTo(0); if (controller.getPlaybackState() == Player.STATE_IDLE) controller.prepare(); controller.play(); call.resolve(); }); }
    @PluginMethod public void pause(PluginCall call) { if (!guard(call)) return; withController(() -> { controller.pause(); call.resolve(); }); }
    @PluginMethod public void seek(PluginCall call) { if (!guard(call)) return; double p = call.getDouble("position", 0.0); withController(() -> { controller.seekTo((long) (p * 1000)); call.resolve(); }); }
    @PluginMethod public void setRate(PluginCall call) { if (!guard(call)) return; float r = call.getFloat("rate", 1f); withController(() -> { controller.setPlaybackParameters(new PlaybackParameters(r)); call.resolve(); }); }
    @PluginMethod public void stop(PluginCall call) { if (!guard(call)) return; withController(() -> { controller.stop(); controller.clearMediaItems(); currentId = ""; call.resolve(); }); }
    @PluginMethod public void getState(PluginCall call) { if (!guard(call)) return; withController(() -> call.resolve(stateObject())); }

    @Override
    protected void handleOnDestroy() {
        main.removeCallbacks(tick);
        if (future != null) MediaController.releaseFuture(future);
        controller = null; future = null;
    }
}
