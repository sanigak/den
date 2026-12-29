package org.den.tv;

import android.app.Activity;
import android.os.Bundle;
import android.view.KeyEvent;

public final class Preview extends Activity {
    private Screen screen;

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        boolean exit = getIntent().getBooleanExtra("exitWhenReady", false);
        screen = new Screen(this, exit, () -> { if (exit) finish(); });
        setContentView(screen);
    }

    @Override public boolean onKeyDown(int code, KeyEvent event) {
        if (code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_BACK) {
            finish();
            return true;
        }
        return super.onKeyDown(code, event);
    }

    @Override protected void onStop() {
        screen.close();
        finish();
        super.onStop();
    }
}
