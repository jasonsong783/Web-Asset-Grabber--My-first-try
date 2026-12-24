package com.urlgrabber.mobile;

import java.util.concurrent.atomic.AtomicBoolean;

public class CancelSignal {
    private final AtomicBoolean cancelled = new AtomicBoolean(false);

    public void cancel() {
        cancelled.set(true);
    }

    public boolean isCancelled() {
        return cancelled.get();
    }
}
