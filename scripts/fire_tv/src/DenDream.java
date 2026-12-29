package org.den.tv;

import android.service.dreams.DreamService;

// DOC: fire_tv#playback
public final class DenDream extends DreamService {
    private Screen screen;

    @Override public void onAttachedToWindow() {
        super.onAttachedToWindow();
        setInteractive(false);
        setFullscreen(true);
        screen = new Screen(this, false, () -> {});
        setContentView(screen);
    }

    @Override public void onDetachedFromWindow() {
        if (screen != null) screen.close();
        screen = null;
        super.onDetachedFromWindow();
    }
}
