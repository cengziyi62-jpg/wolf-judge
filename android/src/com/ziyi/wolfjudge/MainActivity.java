package com.ziyi.wolfjudge;

import android.app.Activity;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {

    private static final String PREFS = "wolfjudge";
    private WebView web;
    private boolean jsReady = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setFlags(WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED,
                WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED);

        web = new WebView(this);
        web.setBackgroundColor(0xFFFFFFFF);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        applyThemeChrome(getSharedPreferences(PREFS, MODE_PRIVATE).getString("wj_theme", null));

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setTextZoom(100);
        s.setUseWideViewPort(false);
        s.setLoadWithOverviewMode(false);

        web.addJavascriptInterface(new Store(), "AndroidStore");
        web.setWebViewClient(new WebViewClient());
        web.loadUrl("file:///android_asset/index.html");

        setContentView(web);
    }

    /** 跟随页面主题（设置里选浅色/深色/跟随系统后，页面会把结果写进 wj_theme） */
    private void applyThemeChrome(String theme) {
        if (web == null) {
            return;
        }
        boolean dark = "dark".equals(theme);
        int bg = dark ? 0xFF131313 : 0xFFFFFFFF;
        int bar = dark ? 0xFF131313 : 0xFF111111;
        web.setBackgroundColor(bg);
        getWindow().setStatusBarColor(bar);
        getWindow().setNavigationBarColor(bar);
    }

    /** 持久化存储 + 返回键通信 */
    public class Store {

        private SharedPreferences sp() {
            return getSharedPreferences(PREFS, MODE_PRIVATE);
        }

        @JavascriptInterface
        public String get(String key) {
            try {
                return sp().getString(key, null);
            } catch (Throwable t) {
                return null;
            }
        }

        @JavascriptInterface
        public void set(String key, String value) {
            try {
                if (value == null || value.length() == 0) {
                    sp().edit().remove(key).apply();
                } else {
                    sp().edit().putString(key, value).apply();
                }
            } catch (Throwable ignored) {
            }
            if ("wj_theme".equals(key)) {
                final String th = value;
                runOnUiThread(new Runnable() {
                    public void run() {
                        applyThemeChrome(th);
                    }
                });
            }
        }

        /** 页面初始化完成 */
        @JavascriptInterface
        public void ready() {
            jsReady = true;
        }

        /** 页面已无处可退，直接结束应用 */
        @JavascriptInterface
        public void exitApp() {
            runOnUiThread(new Finisher());
        }
    }

    /** 具名内部类（避免匿名类在 d8 下的兼容问题） */
    public class Finisher implements Runnable {
        public void run() {
            finish();
        }
    }

    @Override
    public void onBackPressed() {
        if (web == null || !jsReady) {
            finish();
            return;
        }
        web.evaluateJavascript(
                "(function(){try{return window.appBack?window.appBack():false}catch(e){return false}})()",
                null);
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
