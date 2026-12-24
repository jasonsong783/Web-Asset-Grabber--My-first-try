package com.urlgrabber.mobile;

import android.content.Context;
import android.system.Os;
import android.util.Log;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** 解压随 APK 携带的 Android 版 FFmpeg 运行库，并准备可在 PATH 中找到的入口。 */
public final class FfmpegInstaller {
    private static final String TAG = "MG-Ffmpeg";

    public static class Result {
        public File ffmpeg;
        public File libDir;
        public File binDir;
        public File nativeDir;
        public String error = "";
    }

    private FfmpegInstaller() {}

    public static Result ensure(Context context) {
        Result result = new Result();
        try {
            File nativeDir = new File(context.getApplicationInfo().nativeLibraryDir);
            File binary = new File(nativeDir, "libffmpeg.so");
            File probe = new File(nativeDir, "libffprobe.so");
            File zip = new File(nativeDir, "libffmpeg.zip.so");
            result.ffmpeg = binary;
            result.nativeDir = nativeDir;
            if (!binary.exists() || !zip.exists()) {
                throw new RuntimeException("APK 中缺少内置转换引擎");
            }

            File root = new File(context.getFilesDir(), "ffmpeg");
            File libDir = new File(root, "usr/lib");
            result.libDir = libDir;
            File marker = new File(root, ".version");
            String version = "v3-" + zip.length() + "-" + binary.length();
            boolean ready = marker.isFile()
                    && version.equals(readSmall(marker))
                    && new File(libDir, "libavcodec.so.61.19.101").exists();
            if (!ready) {
                extract(zip, root);
                writeSmall(marker, version);
            }
            copyAssetLibs(context, libDir);

            File binDir = new File(context.getFilesDir(), "bin");
            if (!binDir.exists() && !binDir.mkdirs()) {
                throw new RuntimeException("无法创建引擎入口目录");
            }
            result.binDir = binDir;
            linkOrCopy(binary, new File(binDir, "ffmpeg"));
            if (probe.exists()) {
                linkOrCopy(probe, new File(binDir, "ffprobe"));
            }
            Log.i(TAG, "FFmpeg ready: " + binary + " libs=" + libDir);
        } catch (Throwable exc) {
            result.error = exc.toString();
            Log.e(TAG, "FFmpeg setup failed", exc);
        }
        return result;
    }

    /** 把 Termux 侧动态库（libc++_shared.so 等）复制进 FFmpeg 的库目录。 */
    private static void copyAssetLibs(Context context, File libDir) throws Exception {
        String[] names = context.getAssets().list("androidlibs");
        if (names == null) {
            return;
        }
        for (String name : names) {
            if (name.contains("/") || name.contains("..")) {
                continue;
            }
            File target = new File(libDir, name);
            if (target.isFile() && target.length() > 0) {
                continue;
            }
            File parent = target.getParentFile();
            if (parent != null) {
                parent.mkdirs();
            }
            try (InputStream in = context.getAssets().open("androidlibs/" + name);
                 OutputStream out = new FileOutputStream(target)) {
                byte[] buffer = new byte[65536];
                int read;
                while ((read = in.read(buffer)) > 0) {
                    out.write(buffer, 0, read);
                }
            }
        }
    }

    private static void extract(File zip, File root) throws Exception {
        if (root.exists()) {
            deleteTree(root);
        }
        if (!root.mkdirs()) {
            throw new RuntimeException("无法创建解压目录");
        }
        Map<String, String> links = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(
                new BufferedInputStream(new FileInputStream(zip)))) {
            ZipEntry entry;
            byte[] buffer = new byte[65536];
            while ((entry = zis.getNextEntry()) != null) {
                String name = entry.getName();
                if (name.contains("..") || name.startsWith("/")) {
                    continue;
                }
                File target = new File(root, name);
                if (entry.isDirectory()) {
                    target.mkdirs();
                    continue;
                }
                ByteArrayOutputStream baos = new ByteArrayOutputStream();
                int read;
                while ((read = zis.read(buffer)) > 0) {
                    baos.write(buffer, 0, read);
                }
                byte[] data = baos.toByteArray();
                if (isLink(data)) {
                    String linkTarget = new String(data, StandardCharsets.UTF_8).trim();
                    links.put(name, linkTarget);
                } else {
                    File parent = target.getParentFile();
                    if (parent != null) {
                        parent.mkdirs();
                    }
                    try (FileOutputStream out = new FileOutputStream(target)) {
                        out.write(data);
                    }
                }
            }
        }
        for (Map.Entry<String, String> item : links.entrySet()) {
            File link = new File(root, item.getKey());
            File parent = link.getParentFile();
            if (parent != null) {
                parent.mkdirs();
            }
            link.delete();
            try {
                Os.symlink(item.getValue(), link.getAbsolutePath());
            } catch (Throwable error) {
                File target = new File(parent, item.getValue());
                if (!target.exists()) {
                    target = new File(root, item.getValue().replaceFirst("^/", ""));
                }
                if (target.exists()) {
                    copy(target, link);
                }
            }
        }
    }

    private static boolean isLink(byte[] data) {
        if (data.length == 0 || data.length > 256) {
            return false;
        }
        if (data.length >= 4 && data[0] == 0x7f && data[1] == 'E' && data[2] == 'L' && data[3] == 'F') {
            return false;
        }
        for (byte b : data) {
            int c = b & 0xff;
            if (!(c >= 0x20 && c < 0x7f)) {
                return false;
            }
        }
        return true;
    }

    private static void linkOrCopy(File target, File link) {
        try {
            link.delete();
            Os.symlink(target.getAbsolutePath(), link.getAbsolutePath());
        } catch (Throwable error) {
            try {
                copy(target, link);
                link.setExecutable(true, false);
            } catch (Throwable copyError) {
                Log.w(TAG, "link/copy failed: " + link, copyError);
            }
        }
    }

    private static void copy(File source, File target) throws Exception {
        File parent = target.getParentFile();
        if (parent != null) {
            parent.mkdirs();
        }
        try (InputStream in = new FileInputStream(source);
             OutputStream out = new FileOutputStream(target)) {
            byte[] buffer = new byte[65536];
            int read;
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
            }
        }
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

    private static String readSmall(File file) {
        byte[] buffer = new byte[128];
        try (InputStream in = new FileInputStream(file)) {
            int read = in.read(buffer);
            return read <= 0 ? "" : new String(buffer, 0, read, StandardCharsets.UTF_8).trim();
        } catch (Exception exc) {
            return "";
        }
    }

    private static void writeSmall(File file, String text) throws Exception {
        try (FileOutputStream out = new FileOutputStream(file)) {
            out.write(text.getBytes(StandardCharsets.UTF_8));
        }
    }
}
