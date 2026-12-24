package com.urlgrabber.mobile;

public interface BridgeCallback {
    void onLog(String message);
    void onProgress(int percent, String text);
    void onDone(String json);
    void onError(String message);
}
