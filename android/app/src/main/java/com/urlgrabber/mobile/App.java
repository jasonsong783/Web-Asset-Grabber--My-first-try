package com.urlgrabber.mobile;

import android.app.Application;
import android.util.Log;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

public class App extends Application {
    private static final String TAG = "MG-App";
    public static String initError = "";

    @Override
    public void onCreate() {
        super.onCreate();
        try {
            if (!Python.isStarted()) {
                Python.start(new AndroidPlatform(this));
            }
            FfmpegInstaller.Result ff = FfmpegInstaller.ensure(this);
            Python.getInstance().getModule("mobile_bridge").callAttr(
                    "configure",
                    ff.ffmpeg == null ? "" : ff.ffmpeg.getAbsolutePath(),
                    ff.libDir == null ? "" : ff.libDir.getAbsolutePath(),
                    getCacheDir().getAbsolutePath(),
                    getFilesDir().getAbsolutePath(),
                    ff.binDir == null ? "" : ff.binDir.getAbsolutePath(),
                    ff.nativeDir == null ? "" : ff.nativeDir.getAbsolutePath()
            );
            if (!ff.error.isEmpty()) {
                initError = "转换引擎初始化失败：" + ff.error;
            }
        } catch (Throwable exc) {
            initError = "程序初始化失败：" + exc;
            Log.e(TAG, "Python init failed", exc);
        }
    }
}
