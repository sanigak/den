package org.den.tv;

import android.content.Context;
import android.graphics.Color;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.Gravity;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import java.io.ByteArrayInputStream;
import java.util.Collections;

// DOC: fire_tv#playback
final class Screen extends FrameLayout {
    private static final String PAGE = Channel.ORIGIN + "/tv/";
    private final Handler timer = new Handler(Looper.getMainLooper());
    private final TextView notice;
    private final boolean enabling;
    private final Runnable ready;
    private WebView web;
    private String sample;
    private int misses;
    private boolean announced;

    Screen(Context context, boolean enabling, Runnable ready) {
        super(context);
        this.enabling = enabling;
        this.ready = ready;
        setBackgroundColor(Color.rgb(8, 20, 39));
        notice = new TextView(context);
        notice.setBackgroundColor(Color.rgb(8, 20, 39));
        notice.setGravity(Gravity.CENTER);
        notice.setTextSize(24);
        notice.setTextColor(Color.rgb(193, 211, 236));
        notice.setText("DEN TV    /    Tuning in");
        addView(notice);
        start();
    }

    private void start() {
        WebView view = new WebView(getContext());
        web = view;
        sample = null;
        misses = 0;
        view.setBackgroundColor(Color.rgb(8, 20, 39));
        view.setFocusable(false);
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccess(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setMediaPlaybackRequiresUserGesture(true);
        view.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return true;
            }

            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                String url = r.getUrl().toString();
                if ("GET".equals(r.getMethod()) && url.startsWith(Channel.ORIGIN + "/")
                        && (!r.isForMainFrame() || PAGE.equals(url))) return null;
                return new WebResourceResponse("text/plain", "UTF-8", 403, "Blocked",
                        Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
            }

            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail detail) {
                if (v == web) retry();
                return true;
            }
        });
        addView(view, 0);
        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptThirdPartyCookies(view, false);
        cookies.setCookie(PAGE, "__Host-DenTV=" + Channel.TOKEN + "; Path=/; Secure; HttpOnly; SameSite=Lax",
                ok -> { if (ok && web == view) view.loadUrl(PAGE); });
        timer.postDelayed(this::check, 1000);
    }

    private void check() {
        WebView view = web;
        if (++misses > 20) {
            retry();
            return;
        }
        timer.postDelayed(this::check, 1000);
        view.evaluateJavascript(Channel.PROBE, result -> {
            if (web != view || result == null || !result.startsWith("\"")) return;
            boolean live = result.startsWith("\"air/");
            if (!live && !result.startsWith("\"break/")) return;
            if (result.equals(sample)) return;
            boolean advancing = live && sample != null && sample.startsWith("\"air/");
            sample = result;
            misses = 0;
            notice.setVisibility(GONE);
            if (advancing && !announced) {
                announced = true;
                Log.i("DenScreen", enabling && Channel.TEMPORARY ? "preview" : "ready");
                ready.run();
            }
        });
    }

    private void retry() {
        close();
        notice.setText("DEN TV    /    Reconnecting");
        notice.setVisibility(VISIBLE);
        timer.postDelayed(this::start, 10000);
    }

    void close() {
        timer.removeCallbacksAndMessages(null);
        if (web == null) return;
        WebView old = web;
        web = null;
        removeView(old);
        old.destroy();
    }
}
