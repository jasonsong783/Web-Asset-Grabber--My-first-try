package com.urlgrabber.mobile;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.view.View;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

public class LoginActivity extends Activity {
    private WebView webView;
    private String targetUrl;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        setContentView(R.layout.dialog_login);
        applySafeAreaInsets();
        targetUrl = getIntent().getStringExtra("url");
        if (targetUrl == null || targetUrl.trim().isEmpty()) {
            targetUrl = "https://www.douyin.com/";
        }
        webView = findViewById(R.id.loginWebView);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadsImagesAutomatically(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient());
        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(webView, true);
        webView.loadUrl(targetUrl);

        ((TextView) findViewById(R.id.loginCancel)).setOnClickListener(v -> {
            setResult(RESULT_CANCELED);
            finish();
        });
        ((TextView) findViewById(R.id.loginDone)).setOnClickListener(v -> finishWithCookies());
    }

    private void applySafeAreaInsets() {
        View root = findViewById(R.id.loginRoot);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, windowInsets) -> {
            Insets bars = windowInsets.getInsets(
                    WindowInsetsCompat.Type.systemBars()
                            | WindowInsetsCompat.Type.displayCutout());
            Insets ime = windowInsets.getInsets(WindowInsetsCompat.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right,
                    Math.max(bars.bottom, ime.bottom));
            return windowInsets;
        });
        WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(
                getWindow(), getWindow().getDecorView());
        controller.setAppearanceLightStatusBars(true);
        controller.setAppearanceLightNavigationBars(true);
        ViewCompat.requestApplyInsets(root);
    }

    private void finishWithCookies() {
        CookieManager cookies = CookieManager.getInstance();
        cookies.flush();
        String value = cookies.getCookie(targetUrl);
        try {
            Uri uri = Uri.parse(targetUrl);
            String root = uri.getScheme() + "://" + uri.getHost() + "/";
            String rootCookie = cookies.getCookie(root);
            if (rootCookie != null && !rootCookie.isEmpty()) {
                value = value == null || value.isEmpty() ? rootCookie : value + "; " + rootCookie;
            }
        } catch (Exception ignored) {
        }
        Intent data = new Intent();
        data.putExtra("cookie", value == null ? "" : value);
        data.putExtra("url", targetUrl);
        setResult(RESULT_OK, data);
        if (value == null || value.isEmpty()) {
            Toast.makeText(this, "还没拿到登录信息，请确认已登录成功后再点完成", Toast.LENGTH_LONG).show();
        }
        finish();
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            setResult(RESULT_CANCELED);
            super.onBackPressed();
        }
    }
}
