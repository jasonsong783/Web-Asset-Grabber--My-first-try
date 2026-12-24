package com.urlgrabber.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.DocumentsContract;
import android.provider.MediaStore;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.chaquo.python.Python;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final int REQ_STORAGE = 1001;
    private static final int REQ_LOGIN = 1002;
    private static final String PREFS = "settings";
    private static final String DOWNLOAD_FOLDER = "网址媒体下载器";

    private EditText urlInput;
    private TextView scanButton;
    private TextView settingsButton;
    private ProgressBar scanProgress;
    private TextView statusText;
    private TextView logButton;
    private LinearLayout resultHeader;
    private TextView resultCount;
    private LinearLayout filterBar;
    private TextView filterAll;
    private TextView filterImage;
    private TextView filterAudio;
    private TextView filterVideo;
    private CheckBox selectAll;
    private ListView mediaList;
    private LinearLayout emptyState;
    private TextView summaryText;
    private TextView downloadButton;

    private final List<MediaItem> items = new ArrayList<>();
    private final List<MediaItem> visibleItems = new ArrayList<>();
    private final List<String> scanLogs = new ArrayList<>();
    private String currentFilter = "all";
    private MediaAdapter adapter;
    private ExecutorService executor;
    private Handler mainHandler;
    private SharedPreferences prefs;
    private CancelSignal activeCancel;
    private String sessionId = "";
    private boolean busy = false;
    private boolean scanRunning = false;
    private boolean suppressSelectAll = false;
    private Dialog settingsDialog;
    private EditText settingsCookieInput;
    private EditText settingsLoginUrlInput;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        setContentView(R.layout.activity_main);
        applySafeAreaInsets();
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        executor = Executors.newSingleThreadExecutor();
        mainHandler = new Handler(Looper.getMainLooper());

        urlInput = findViewById(R.id.urlInput);
        scanButton = findViewById(R.id.scanButton);
        settingsButton = findViewById(R.id.settingsButton);
        scanProgress = findViewById(R.id.scanProgress);
        statusText = findViewById(R.id.statusText);
        logButton = findViewById(R.id.logButton);
        resultHeader = findViewById(R.id.resultHeader);
        resultCount = findViewById(R.id.resultCount);
        filterBar = findViewById(R.id.filterBar);
        filterAll = findViewById(R.id.filterAll);
        filterImage = findViewById(R.id.filterImage);
        filterAudio = findViewById(R.id.filterAudio);
        filterVideo = findViewById(R.id.filterVideo);
        selectAll = findViewById(R.id.selectAll);
        mediaList = findViewById(R.id.mediaList);
        emptyState = findViewById(R.id.emptyState);
        summaryText = findViewById(R.id.summaryText);
        downloadButton = findViewById(R.id.downloadButton);

        adapter = new MediaAdapter(this, visibleItems, new MediaAdapter.Listener() {
            @Override
            public void onToggle(MediaItem item) {
                syncSelectAll();
                updateBottomBar();
            }

            @Override
            public void onOpen(MediaItem item) {
                openPreview(item.index);
            }
        });
        mediaList.setAdapter(adapter);
        mediaList.setOnItemClickListener((parent, view, position, id) ->
                openPreview(visibleItems.get(position).index));

        scanButton.setOnClickListener(v -> {
            if (scanRunning) {
                if (activeCancel != null) {
                    activeCancel.cancel();
                }
                statusText.setText("正在停止…");
            } else {
                startScan();
            }
        });
        urlInput.setOnEditorActionListener((v, actionId, event) -> {
            startScan();
            return true;
        });
        downloadButton.setOnClickListener(v -> startDownloadFlow());
        settingsButton.setOnClickListener(v -> showSettings());
        selectAll.setOnCheckedChangeListener((buttonView, isChecked) -> {
            if (suppressSelectAll) {
                return;
            }
            for (MediaItem item : visibleItems) {
                item.selected = isChecked;
            }
            adapter.notifyDataSetChanged();
            updateBottomBar();
        });
        filterAll.setOnClickListener(v -> applyFilter("all"));
        filterImage.setOnClickListener(v -> applyFilter("image"));
        filterAudio.setOnClickListener(v -> applyFilter("audio"));
        filterVideo.setOnClickListener(v -> applyFilter("video"));
        logButton.setOnClickListener(v -> showLogs());

        if (App.initError != null && !App.initError.isEmpty()) {
            Toast.makeText(this, App.initError, Toast.LENGTH_LONG).show();
            statusText.setText(App.initError);
        }
        updateBottomBar();
    }

    private void startScan() {
        if (busy) {
            Toast.makeText(this, "请等待当前任务结束", Toast.LENGTH_SHORT).show();
            return;
        }
        String url = normalizeUrl(urlInput.getText().toString());
        if (url.isEmpty()) {
            Toast.makeText(this, "没有识别到网址，请粘贴包含 http(s) 的完整链接", Toast.LENGTH_LONG).show();
            return;
        }
        urlInput.setText(url);
        hideKeyboard();
        items.clear();
        visibleItems.clear();
        adapter.notifyDataSetChanged();
        sessionId = "";
        resultHeader.setVisibility(View.GONE);
        filterBar.setVisibility(View.GONE);
        emptyState.setVisibility(View.VISIBLE);
        scanProgress.setVisibility(View.VISIBLE);
        scanProgress.setProgress(5);
        statusText.setText("正在识别…");
        scanLogs.clear();
        logButton.setVisibility(View.GONE);
        scanRunning = true;
        setBusy(true);

        final CancelSignal signal = new CancelSignal();
        activeCancel = signal;
        JSONObject options = new JSONObject();
        try {
            options.put("scan_css", prefs.getBoolean("scan_css", true));
            options.put("probe_size", prefs.getBoolean("probe_size", true));
            options.put("cookie", prefs.getString("cookie", ""));
        } catch (Exception ignored) {
        }
        BridgeCallback callback = new BridgeCallback() {
            @Override
            public void onLog(String message) {
                mainHandler.post(() -> {
                    if (scanLogs.size() < 300) {
                        scanLogs.add(message);
                    }
                    logButton.setVisibility(View.VISIBLE);
                });
            }

            @Override
            public void onProgress(int percent, String text) {
                mainHandler.post(() -> {
                    scanProgress.setProgress(Math.max(0, Math.min(100, percent)));
                    statusText.setText(text);
                });
            }

            @Override
            public void onDone(String json) {
                mainHandler.post(() -> handleScanDone(json));
            }

            @Override
            public void onError(String message) {
                mainHandler.post(() -> handleScanError(message));
            }
        };
        executor.execute(() -> {
            try {
                Python.getInstance().getModule("mobile_bridge").callAttr(
                        "scan", url, options.toString(), signal, callback);
            } catch (Throwable exc) {
                mainHandler.post(() -> handleScanError(exc.toString()));
            }
        });
    }

    private void handleScanDone(String json) {
        scanProgress.setVisibility(View.GONE);
        scanRunning = false;
        setBusy(false);
        if (!scanLogs.isEmpty()) {
            logButton.setVisibility(View.VISIBLE);
        }
        try {
            JSONObject root = new JSONObject(json);
            if (root.optBoolean("cancelled", false)) {
                statusText.setText("已取消");
                emptyState.setVisibility(View.VISIBLE);
                return;
            }
            if (!root.optBoolean("ok", false)) {
                handleScanError(root.optString("error", "识别失败"));
                return;
            }
            sessionId = root.optString("session", "");
            items.clear();
            JSONArray array = root.optJSONArray("items");
            if (array != null) {
                for (int i = 0; i < array.length(); i++) {
                    items.add(MediaItem.fromJson(array.getJSONObject(i)));
                }
            }
            currentFilter = "all";
            applyFilter("all");
            if (items.isEmpty()) {
                resultHeader.setVisibility(View.GONE);
                filterBar.setVisibility(View.GONE);
                emptyState.setVisibility(View.VISIBLE);
                statusText.setText("没有找到可下载的资源，可看设置里的登录状态或换个链接");
                updateBottomBar();
                return;
            }
            JSONObject counts = root.optJSONObject("counts");
            int image = counts == null ? 0 : counts.optInt("image", 0);
            int audio = counts == null ? 0 : counts.optInt("audio", 0);
            int video = counts == null ? 0 : counts.optInt("video", 0);
            resultCount.setText("找到 " + items.size() + " 个：图片 " + image
                    + " · 音频 " + audio + " · 视频 " + video);
            resultHeader.setVisibility(View.VISIBLE);
            filterBar.setVisibility(View.VISIBLE);
            emptyState.setVisibility(View.GONE);
            statusText.setText("点一行可预览，勾选后下载");
            updateBottomBar();
        } catch (Exception exc) {
            handleScanError("解析结果失败：" + exc);
        }
    }

    private void handleScanError(String message) {
        scanProgress.setVisibility(View.GONE);
        scanRunning = false;
        setBusy(false);
        if (!scanLogs.isEmpty()) {
            logButton.setVisibility(View.VISIBLE);
        }
        String shortMessage = message == null ? "识别失败" : message.replace("\n", " ");
        if (shortMessage.length() > 140) {
            shortMessage = shortMessage.substring(0, 139) + "…";
        }
        statusText.setText("识别失败：" + shortMessage);
        if (items.isEmpty()) {
            emptyState.setVisibility(View.VISIBLE);
        }
        Toast.makeText(this, shortMessage, Toast.LENGTH_LONG).show();
        updateBottomBar();
    }

    private void setBusy(boolean value) {
        busy = value;
        scanButton.setText(scanRunning ? "停止" : "识别");
        scanButton.setEnabled(!value || scanRunning);
        scanButton.setAlpha(value && !scanRunning ? 0.45f : 1f);
        selectAll.setEnabled(!value);
        if (value) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
        updateBottomBar();
    }

    private void updateBottomBar() {
        int selected = 0;
        for (MediaItem item : items) {
            if (item.selected) {
                selected++;
            }
        }
        summaryText.setText(selected == 0 ? "未选择文件" : "已选 " + selected + " 项");
        boolean canDownload = selected > 0 && !busy;
        downloadButton.setEnabled(canDownload);
        downloadButton.setAlpha(canDownload ? 1f : 0.35f);
    }

    private void syncSelectAll() {
        boolean all = !visibleItems.isEmpty();
        for (MediaItem item : visibleItems) {
            if (!item.selected) {
                all = false;
                break;
            }
        }
        suppressSelectAll = true;
        selectAll.setChecked(all);
        suppressSelectAll = false;
    }

    private void applyFilter(String filter) {
        currentFilter = filter;
        visibleItems.clear();
        for (MediaItem item : items) {
            if ("all".equals(filter) || filter.equals(item.kind)) {
                visibleItems.add(item);
            }
        }
        adapter.notifyDataSetChanged();
        syncSelectAll();
        updateFilterChips();
        updateBottomBar();
    }

    private void updateFilterChips() {
        TextView[] chips = new TextView[]{filterAll, filterImage, filterAudio, filterVideo};
        String[] keys = new String[]{"all", "image", "audio", "video"};
        for (int i = 0; i < chips.length; i++) {
            boolean active = keys[i].equals(currentFilter);
            chips[i].setBackgroundResource(active ? R.drawable.bg_primary : R.drawable.bg_switch);
            chips[i].setTextColor(active ? Color.WHITE : Color.parseColor("#111827"));
        }
    }

    private void openPreview(int index) {
        MediaItem item = findItem(index);
        if (item == null) {
            return;
        }
        Dialog dialog = new Dialog(this);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setContentView(R.layout.dialog_preview);
        Window window = dialog.getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        }
        dialog.show();
        if (window != null) {
            int width = (int) (getResources().getDisplayMetrics().widthPixels * 0.92f);
            window.setLayout(width, ViewGroup.LayoutParams.WRAP_CONTENT);
        }

        ImageView imageView = dialog.findViewById(R.id.previewImage);
        ProgressBar loading = dialog.findViewById(R.id.previewLoading);
        TextView hint = dialog.findViewById(R.id.previewHint);
        TextView textView = dialog.findViewById(R.id.previewText);
        TextView toggle = dialog.findViewById(R.id.previewToggle);
        TextView clip = dialog.findViewById(R.id.previewClip);
        TextView close = dialog.findViewById(R.id.previewClose);

        imageView.setVisibility(View.GONE);
        loading.setVisibility(View.VISIBLE);
        hint.setVisibility(View.VISIBLE);
        hint.setText("正在生成预览…");
        textView.setText(item.name + (item.note.isEmpty() ? "" : "\n" + item.note));
        updateToggleText(toggle, item);

        CancelSignal signal = new CancelSignal();
        dialog.setOnDismissListener(d -> signal.cancel());
        close.setOnClickListener(v -> dialog.dismiss());
        toggle.setOnClickListener(v -> {
            item.selected = !item.selected;
            adapter.notifyDataSetChanged();
            syncSelectAll();
            updateBottomBar();
            updateToggleText(toggle, item);
        });
        clip.setOnClickListener(v -> {
            clip.setEnabled(false);
            clip.setAlpha(0.5f);
            clip.setText("准备中…");
            BridgeCallback clipCallback = new BridgeCallback() {
                @Override
                public void onLog(String message) {
                }

                @Override
                public void onProgress(int percent, String text) {
                    mainHandler.post(() -> clip.setText("准备中…"));
                }

                @Override
                public void onDone(String json) {
                    mainHandler.post(() -> {
                        clip.setEnabled(true);
                        clip.setAlpha(1f);
                        clip.setText("试看 / 试听");
                        try {
                            JSONObject obj = new JSONObject(json);
                            if (obj.optBoolean("ok", false)) {
                                openExternally(obj.optString("path"), obj.optString("mime"));
                            }
                        } catch (Exception exc) {
                            Toast.makeText(MainActivity.this, "试看失败：" + exc,
                                    Toast.LENGTH_LONG).show();
                        }
                    });
                }

                @Override
                public void onError(String message) {
                    mainHandler.post(() -> {
                        clip.setEnabled(true);
                        clip.setAlpha(1f);
                        clip.setText("试看 / 试听");
                        Toast.makeText(MainActivity.this, message, Toast.LENGTH_LONG).show();
                    });
                }
            };
            executor.execute(() -> {
                try {
                    Python.getInstance().getModule("mobile_bridge").callAttr(
                            "preview_clip", sessionId, item.index, signal, clipCallback);
                } catch (Throwable exc) {
                    mainHandler.post(() -> {
                        clip.setEnabled(true);
                        clip.setAlpha(1f);
                        clip.setText("试看 / 试听");
                        Toast.makeText(MainActivity.this, "试看失败：" + exc,
                                Toast.LENGTH_LONG).show();
                    });
                }
            });
        });

        String pngPath = new File(getCacheDir(),
                "preview_" + item.index + "_" + System.currentTimeMillis() + ".png").getAbsolutePath();
        BridgeCallback callback = new BridgeCallback() {
            @Override
            public void onLog(String message) {
                mainHandler.post(() -> {
                    if (scanLogs.size() < 300) {
                        scanLogs.add(message);
                    }
                    logButton.setVisibility(View.VISIBLE);
                });
            }

            @Override
            public void onProgress(int percent, String text) {
            }

            @Override
            public void onDone(String json) {
                mainHandler.post(() -> {
                    loading.setVisibility(View.GONE);
                    hint.setVisibility(View.GONE);
                    try {
                        JSONObject obj = new JSONObject(json);
                        String imagePath = obj.optString("image", "");
                        textView.setText(obj.optString("text", item.name));
                        if (!imagePath.isEmpty()) {
                            Bitmap bitmap = BitmapFactory.decodeFile(imagePath);
                            if (bitmap != null) {
                                imageView.setImageBitmap(bitmap);
                                imageView.setVisibility(View.VISIBLE);
                            }
                        }
                    } catch (Exception exc) {
                        textView.setText("预览失败：" + exc);
                    }
                });
            }

            @Override
            public void onError(String message) {
                mainHandler.post(() -> {
                    loading.setVisibility(View.GONE);
                    hint.setVisibility(View.GONE);
                    textView.setText(message);
                });
            }
        };
        executor.execute(() -> {
            try {
                Python.getInstance().getModule("mobile_bridge").callAttr(
                        "preview", sessionId, item.index, pngPath, signal, callback);
            } catch (Throwable exc) {
                mainHandler.post(() -> {
                    loading.setVisibility(View.GONE);
                    hint.setVisibility(View.GONE);
                    textView.setText("预览失败：" + exc);
                });
            }
        });
    }

    private void updateToggleText(TextView toggle, MediaItem item) {
        toggle.setText(item.selected ? "已勾选（点此取消）" : "勾选此项并下载");
    }

    private MediaItem findItem(int index) {
        for (MediaItem item : items) {
            if (item.index == index) {
                return item;
            }
        }
        return null;
    }

    private void openExternally(String path, String mime) {
        try {
            File file = new File(path);
            Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", file);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(uri, mime.isEmpty() ? "*/*" : mime);
            intent.setClipData(ClipData.newRawUri("preview", uri));
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
        } catch (Exception exc) {
            Toast.makeText(this, "找不到能打开它的应用，正式下载后可在文件管理里打开", Toast.LENGTH_LONG).show();
        }
    }

    private void startDownloadFlow() {
        if (busy) {
            Toast.makeText(this, "请等待当前任务结束", Toast.LENGTH_SHORT).show();
            return;
        }
        final List<Integer> indices = new ArrayList<>();
        for (MediaItem item : items) {
            if (item.selected) {
                indices.add(item.index);
            }
        }
        if (indices.isEmpty()) {
            Toast.makeText(this, "请先勾选要下载的文件", Toast.LENGTH_SHORT).show();
            return;
        }
        if (sessionId.isEmpty()) {
            Toast.makeText(this, "请先识别链接", Toast.LENGTH_SHORT).show();
            return;
        }
        if (Build.VERSION.SDK_INT < 29
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE},
                    REQ_STORAGE);
            return;
        }
        performDownload(indices);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions,
                                           int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_STORAGE) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                startDownloadFlow();
            } else {
                Toast.makeText(this, "没有存储权限，无法保存到“下载”文件夹", Toast.LENGTH_LONG).show();
            }
        }
    }

    private void performDownload(List<Integer> indices) {
        setBusy(true);
        final CancelSignal signal = new CancelSignal();
        activeCancel = signal;
        final int[] percent = {0};
        final String[] text = {"准备下载…"};
        ProgressBar bar = new ProgressBar(this, null,
                android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        bar.setProgress(0);
        TextView label = new TextView(this);
        label.setText("准备下载…");
        label.setTextColor(Color.parseColor("#6B7280"));
        label.setTextSize(13);
        int pad = dp(22);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, dp(8), pad, dp(4));
        box.addView(bar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(6)));
        LinearLayout.LayoutParams labelParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        labelParams.topMargin = dp(12);
        box.addView(label, labelParams);

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("正在下载")
                .setView(box)
                .setNegativeButton("停止", (d, which) -> {
                    signal.cancel();
                    label.setText("正在停止…");
                })
                .setCancelable(false)
                .create();
        dialog.show();

        File base = getExternalCacheDir() != null ? getExternalCacheDir() : getCacheDir();
        final File stageDir = new File(base, "stage_" + System.currentTimeMillis());
        final String indicesJson = new JSONArray(indices).toString();
        BridgeCallback callback = new BridgeCallback() {
            @Override
            public void onLog(String message) {
                mainHandler.post(() -> {
                    if (scanLogs.size() < 300) {
                        scanLogs.add(message);
                    }
                    logButton.setVisibility(View.VISIBLE);
                });
            }

            @Override
            public void onProgress(int value, String message) {
                percent[0] = value;
                text[0] = message;
                mainHandler.post(() -> {
                    bar.setProgress(Math.max(0, Math.min(100, value)));
                    label.setText(message);
                });
            }

            @Override
            public void onDone(String json) {
                mainHandler.post(() -> {
                    if (dialog.isShowing()) {
                        dialog.dismiss();
                    }
                    handleDownloadDone(json, stageDir);
                });
            }

            @Override
            public void onError(String message) {
                mainHandler.post(() -> {
                    if (dialog.isShowing()) {
                        dialog.dismiss();
                    }
                    setBusy(false);
                    deleteTree(stageDir);
                    statusText.setText("下载失败");
                    new AlertDialog.Builder(MainActivity.this)
                            .setTitle("下载失败")
                            .setMessage(message)
                            .setPositiveButton("知道了", null)
                            .show();
                });
            }
        };
        executor.execute(() -> {
            try {
                Python.getInstance().getModule("mobile_bridge").callAttr(
                        "download", sessionId, indicesJson, stageDir.getAbsolutePath(),
                        signal, callback,
                        prefs.getBoolean("preserve_original", false));
            } catch (Throwable exc) {
                mainHandler.post(() -> {
                    if (dialog.isShowing()) {
                        dialog.dismiss();
                    }
                    setBusy(false);
                    deleteTree(stageDir);
                    Toast.makeText(MainActivity.this, "下载失败：" + exc,
                            Toast.LENGTH_LONG).show();
                });
            }
        });
    }

    private void handleDownloadDone(String json, File stageDir) {
        setBusy(false);
        try {
            JSONObject root = new JSONObject(json);
            JSONArray files = root.optJSONArray("files");
            JSONArray failed = root.optJSONArray("failed");
            boolean cancelled = root.optBoolean("cancelled", false);
            int ok = 0;
            int imageCount = 0;
            int videoCount = 0;
            int audioCount = 0;
            List<String> errors = new ArrayList<>();
            if (files != null) {
                for (int i = 0; i < files.length(); i++) {
                    try {
                        JSONObject f = files.getJSONObject(i);
                        String mediaKind = mediaKind(f.optString("mime", ""));
                        exportToDownloads(f);
                        ok++;
                        if ("image".equals(mediaKind)) {
                            imageCount++;
                        } else if ("video".equals(mediaKind)) {
                            videoCount++;
                        } else {
                            audioCount++;
                        }
                    } catch (Exception exc) {
                        errors.add("保存失败：" + exc.getMessage());
                    }
                }
            }
            if (failed != null) {
                for (int i = 0; i < failed.length(); i++) {
                    JSONObject f = failed.getJSONObject(i);
                    errors.add(f.optString("name") + "：" + f.optString("error"));
                }
            }
            StringBuilder message = new StringBuilder();
            if (cancelled) {
                message.append("已停止下载。\n");
            }
            message.append("成功保存 ").append(ok).append(" 个文件");
            if (ok > 0) {
                message.append("（图片 ").append(imageCount)
                        .append(" · 视频 ").append(videoCount)
                        .append(" · 音频 ").append(audioCount).append("）");
            }
            message.append("\n");
            if (imageCount + videoCount > 0) {
                message.append("图片、视频已直接保存到系统相册\n");
                if (imageCount > 0) {
                    message.append("图片相册：").append(DOWNLOAD_FOLDER).append("\n");
                }
                if (videoCount > 0) {
                    message.append("视频相册：").append(DOWNLOAD_FOLDER).append("\n");
                }
            }
            if (audioCount > 0) {
                message.append("音频位置：手机存储 / Download / ")
                        .append(DOWNLOAD_FOLDER).append("\n");
            }
            if (!errors.isEmpty()) {
                message.append("\n\n未完成 ").append(errors.size()).append(" 项：\n");
                for (int i = 0; i < Math.min(errors.size(), 4); i++) {
                    message.append("· ").append(errors.get(i)).append("\n");
                }
            }
            statusText.setText((cancelled ? "已停止" : "下载完成") + "：成功 " + ok + " 个"
                    + (errors.isEmpty() ? "" : "，失败 " + errors.size() + " 个"));
            AlertDialog.Builder builder = new AlertDialog.Builder(this)
                    .setTitle(ok > 0 ? "下载完成" : (cancelled ? "已停止" : "没有下载成功"))
                    .setMessage(message.toString())
                    .setNegativeButton("完成", null);
            if (imageCount + videoCount > 0) {
                builder.setPositiveButton("查看相册", (d, w) -> openGallery());
                if (audioCount > 0) {
                    builder.setNeutralButton("音频文件夹", (d, w) -> openDownloadFolder());
                }
            } else if (audioCount > 0) {
                builder.setPositiveButton("打开文件夹", (d, w) -> openDownloadFolder());
            }
            builder.show();
        } catch (Exception exc) {
            statusText.setText("保存失败：" + exc);
            Toast.makeText(this, "保存失败：" + exc, Toast.LENGTH_LONG).show();
        } finally {
            deleteTree(stageDir);
        }
    }

    private void exportToDownloads(JSONObject file) throws Exception {
        String name = file.optString("name", "download.bin");
        String path = file.optString("path", "");
        String mime = file.optString("mime", "application/octet-stream");
        File source = new File(path);
        if (!source.isFile()) {
            throw new RuntimeException("临时文件不存在");
        }
        String kind = mediaKind(mime);
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            Uri collection;
            String relativePath;
            if ("image".equals(kind)) {
                collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
                relativePath = Environment.DIRECTORY_PICTURES + "/" + DOWNLOAD_FOLDER;
            } else if ("video".equals(kind)) {
                collection = MediaStore.Video.Media.EXTERNAL_CONTENT_URI;
                relativePath = Environment.DIRECTORY_MOVIES + "/" + DOWNLOAD_FOLDER;
            } else {
                collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI;
                relativePath = Environment.DIRECTORY_DOWNLOADS + "/" + DOWNLOAD_FOLDER;
            }
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, relativePath);
            values.put(MediaStore.MediaColumns.IS_PENDING, 1);
            Uri uri = getContentResolver().insert(collection, values);
            if (uri == null) {
                throw new RuntimeException("无法在保存目录创建文件");
            }
            try (InputStream in = new FileInputStream(source);
                 OutputStream out = getContentResolver().openOutputStream(uri)) {
                if (out == null) {
                    throw new RuntimeException("无法写入保存目录");
                }
                copy(in, out);
            }
            values.clear();
            values.put(MediaStore.MediaColumns.IS_PENDING, 0);
            getContentResolver().update(uri, values, null, null);
        } else {
            String baseDir;
            if ("image".equals(kind)) {
                baseDir = Environment.DIRECTORY_PICTURES;
            } else if ("video".equals(kind)) {
                baseDir = Environment.DIRECTORY_MOVIES;
            } else {
                baseDir = Environment.DIRECTORY_DOWNLOADS;
            }
            File dir = new File(Environment.getExternalStoragePublicDirectory(baseDir),
                    DOWNLOAD_FOLDER);
            if (!dir.exists() && !dir.mkdirs()) {
                throw new RuntimeException("无法创建下载目录");
            }
            File target = uniqueFile(dir, name);
            try (InputStream in = new FileInputStream(source);
                 OutputStream out = new FileOutputStream(target)) {
                copy(in, out);
            }
            MediaScannerConnection.scanFile(this,
                    new String[]{target.getAbsolutePath()}, new String[]{mime}, null);
        }
    }

    private static String mediaKind(String mime) {
        if (mime != null && mime.startsWith("image/")) {
            return "image";
        }
        if (mime != null && mime.startsWith("video/")) {
            return "video";
        }
        return "audio";
    }

    private void openGallery() {
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW,
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI);
            startActivity(intent);
        } catch (Exception first) {
            try {
                Intent intent = new Intent(Intent.ACTION_MAIN);
                intent.addCategory("android.intent.category.APP_GALLERY");
                startActivity(intent);
            } catch (Exception second) {
                Toast.makeText(this, "文件已保存到相册，请打开手机“相册”查看",
                        Toast.LENGTH_LONG).show();
            }
        }
    }

    private void openDownloadFolder() {
        try {
            Uri uri = DocumentsContract.buildDocumentUri(
                    "com.android.externalstorage.documents",
                    "primary:Download/" + DOWNLOAD_FOLDER);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(uri, DocumentsContract.Document.MIME_TYPE_DIR);
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
        } catch (Exception exc) {
            Toast.makeText(this, "请打开 文件管理 > Download > " + DOWNLOAD_FOLDER,
                    Toast.LENGTH_LONG).show();
        }
    }

    private void showSettings() {
        Dialog dialog = new Dialog(this);
        settingsDialog = dialog;
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setContentView(R.layout.dialog_settings);
        Window window = dialog.getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        }
        dialog.show();
        if (window != null) {
            int width = (int) (getResources().getDisplayMetrics().widthPixels * 0.92f);
            int height = (int) (getResources().getDisplayMetrics().heightPixels * 0.86f);
            window.setLayout(width, height);
        }
        CheckBox scanCss = dialog.findViewById(R.id.scanCssCheck);
        CheckBox probeSize = dialog.findViewById(R.id.probeSizeCheck);
        CheckBox preserveOriginal = dialog.findViewById(R.id.preserveOriginalCheck);
        settingsLoginUrlInput = dialog.findViewById(R.id.loginUrlInput);
        settingsCookieInput = dialog.findViewById(R.id.cookieInput);
        TextView openLogin = dialog.findViewById(R.id.openLoginButton);
        TextView save = dialog.findViewById(R.id.settingsSave);
        TextView cancel = dialog.findViewById(R.id.settingsCancel);

        scanCss.setChecked(prefs.getBoolean("scan_css", true));
        probeSize.setChecked(prefs.getBoolean("probe_size", true));
        preserveOriginal.setChecked(prefs.getBoolean("preserve_original", false));
        settingsLoginUrlInput.setText(prefs.getString("login_url", "https://www.douyin.com/"));
        settingsCookieInput.setText(prefs.getString("cookie", ""));
        openLogin.setOnClickListener(v -> {
            String loginUrl = normalizeUrl(settingsLoginUrlInput.getText().toString());
            if (loginUrl.isEmpty()) {
                loginUrl = "https://www.douyin.com/";
            }
            settingsLoginUrlInput.setText(loginUrl);
            Intent intent = new Intent(this, LoginActivity.class);
            intent.putExtra("url", loginUrl);
            startActivityForResult(intent, REQ_LOGIN);
        });
        save.setOnClickListener(v -> {
            prefs.edit()
                    .putBoolean("scan_css", scanCss.isChecked())
                    .putBoolean("probe_size", probeSize.isChecked())
                    .putBoolean("preserve_original", preserveOriginal.isChecked())
                    .putString("login_url", settingsLoginUrlInput.getText().toString().trim())
                    .putString("cookie", settingsCookieInput.getText().toString().trim())
                    .apply();
            dialog.dismiss();
            Toast.makeText(this, "设置已保存", Toast.LENGTH_SHORT).show();
        });
        cancel.setOnClickListener(v -> dialog.dismiss());
        dialog.setOnDismissListener(d -> {
            if (settingsDialog == dialog) {
                settingsDialog = null;
                settingsCookieInput = null;
                settingsLoginUrlInput = null;
            }
        });
    }

    private void showLogs() {
        StringBuilder text = new StringBuilder();
        if (scanLogs.isEmpty()) {
            text.append("暂无日志");
        } else {
            for (String line : scanLogs) {
                text.append(line).append("\n");
            }
        }
        new AlertDialog.Builder(this)
                .setTitle("识别 / 下载日志")
                .setMessage(text.toString().trim())
                .setPositiveButton("知道了", null)
                .show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_LOGIN && resultCode == RESULT_OK && data != null) {
            String cookie = data.getStringExtra("cookie");
            String url = data.getStringExtra("url");
            if (cookie == null) {
                cookie = "";
            }
            prefs.edit().putString("cookie", cookie).apply();
            if (url != null && !url.isEmpty()) {
                prefs.edit().putString("login_url", url).apply();
            }
            if (settingsCookieInput != null) {
                settingsCookieInput.setText(cookie);
            }
            Toast.makeText(this, cookie.isEmpty()
                            ? "没有拿到登录信息，请确认登录成功后再试"
                            : "已获取登录信息，点“保存设置”后重新识别",
                    Toast.LENGTH_LONG).show();
        }
    }

    private static String normalizeUrl(String raw) {
        String value = raw == null ? "" : raw.trim();
        if (value.isEmpty()) {
            return "";
        }
        Pattern withScheme = Pattern.compile(
                "https?://[A-Za-z0-9._~:/?#\\[\\]@!$&'()*+,;=%-]+");
        Matcher matcher = withScheme.matcher(value);
        while (matcher.find()) {
            String candidate = cleanUrl(matcher.group());
            String rest = candidate.substring(candidate.indexOf("://") + 3);
            if (rest.matches(".*[A-Za-z0-9].*")
                    && (rest.contains(".") || rest.startsWith("localhost"))) {
                return candidate;
            }
        }
        Pattern withoutScheme = Pattern.compile(
                "(?i)(?:www\\.)?[a-z0-9-]+(?:\\.[a-z0-9-]+)+(?::\\d+)?"
                        + "(?:/[A-Za-z0-9._~:/?#\\[\\]@!$&'()*+,;=%-]*)?");
        matcher = withoutScheme.matcher(value);
        while (matcher.find()) {
            String candidate = cleanUrl(matcher.group());
            if (candidate.contains(".")) {
                return "https://" + candidate;
            }
        }
        if (!value.contains(" ") && value.contains(".")
                && value.matches("[A-Za-z0-9._~:/?#\\[\\]@!$&'()*+,;=%-]+")) {
            return "https://" + value;
        }
        return "";
    }

    private static String cleanUrl(String value) {
        String text = value == null ? "" : value.trim();
        String trailing = ".,;:!?)]}'\"";
        while (!text.isEmpty()
                && trailing.indexOf(text.charAt(text.length() - 1)) >= 0) {
            text = text.substring(0, text.length() - 1);
        }
        return text;
    }

    private void applySafeAreaInsets() {
        View root = findViewById(R.id.rootContainer);
        final int baseLeft = root.getPaddingLeft();
        final int baseTop = root.getPaddingTop();
        final int baseRight = root.getPaddingRight();
        final int baseBottom = root.getPaddingBottom();
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, windowInsets) -> {
            Insets bars = windowInsets.getInsets(
                    WindowInsetsCompat.Type.systemBars()
                            | WindowInsetsCompat.Type.displayCutout());
            Insets ime = windowInsets.getInsets(WindowInsetsCompat.Type.ime());
            view.setPadding(
                    baseLeft + bars.left,
                    baseTop + bars.top,
                    baseRight + bars.right,
                    baseBottom + Math.max(bars.bottom, ime.bottom)
            );
            return windowInsets;
        });
        WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(
                getWindow(), getWindow().getDecorView());
        controller.setAppearanceLightStatusBars(true);
        controller.setAppearanceLightNavigationBars(true);
        ViewCompat.requestApplyInsets(root);
    }

    private void hideKeyboard() {
        try {
            InputMethodManager imm = (InputMethodManager) getSystemService(
                    Context.INPUT_METHOD_SERVICE);
            if (imm != null) {
                imm.hideSoftInputFromWindow(urlInput.getWindowToken(), 0);
            }
            urlInput.clearFocus();
        } catch (Exception ignored) {
        }
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }

    private static File uniqueFile(File dir, String name) {
        File file = new File(dir, name);
        if (!file.exists()) {
            return file;
        }
        String stem = name;
        String ext = "";
        int dot = name.lastIndexOf('.');
        if (dot > 0) {
            stem = name.substring(0, dot);
            ext = name.substring(dot);
        }
        int index = 1;
        while (file.exists()) {
            file = new File(dir, stem + "(" + index + ")" + ext);
            index++;
        }
        return file;
    }

    private static void copy(InputStream in, OutputStream out) throws Exception {
        byte[] buffer = new byte[65536];
        int read;
        while ((read = in.read(buffer)) > 0) {
            out.write(buffer, 0, read);
        }
        out.flush();
    }

    private static void deleteTree(File file) {
        if (file == null || !file.exists()) {
            return;
        }
        File[] children = file.listFiles();
        if (children != null) {
            for (File child : children) {
                deleteTree(child);
            }
        }
        file.delete();
    }

    @Override
    public void onBackPressed() {
        if (busy) {
            Toast.makeText(this, "正在处理，请先等待完成或点“停止”", Toast.LENGTH_SHORT).show();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (activeCancel != null) {
            activeCancel.cancel();
        }
        if (executor != null) {
            executor.shutdownNow();
        }
        if (Python.isStarted() && !sessionId.isEmpty()) {
            try {
                Python.getInstance().getModule("mobile_bridge").callAttr("cleanup", sessionId);
            } catch (Throwable ignored) {
            }
        }
    }
}
