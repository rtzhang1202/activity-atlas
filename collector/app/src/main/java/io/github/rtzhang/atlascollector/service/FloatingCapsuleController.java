package io.github.rtzhang.atlascollector.service;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.DisplayMetrics;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import io.github.rtzhang.atlascollector.model.ForegroundSnapshot;
import io.github.rtzhang.atlascollector.ui.AtlasTheme;

/**
 * Draggable M3 floating pill capsule (28dp radius) displaying the live foreground
 * Activity short name (e.g. "mm:BaseScanUI"). Tap expands the capture sheet;
 * flashes emerald accent briefly after saving an entry.
 */
public final class FloatingCapsuleController {

    private static final String PREFS = "atlas_capsule_prefs";
    private static final String KEY_Y_RATIO = "capsule_y_ratio";
    private static final String KEY_ALIGN_RIGHT = "capsule_align_right";

    public interface OnTapListener {
        void onCapsuleTapped();
    }

    private final Context ctx;
    private final WindowManager wm;
    private final OnTapListener tapListener;
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final int touchSlop;

    private LinearLayout rootView;
    private View dotView;
    private TextView labelView;
    private TextView badgeView;
    private WindowManager.LayoutParams layoutParams;

    private boolean attached = false;
    private boolean flashing = false;
    private String currentLabel = "等待前台活动…";
    private boolean hasSnapshot = false;

    private final Runnable restoreFlashRunnable = new Runnable() {
        @Override
        public void run() {
            flashing = false;
            applyNormalVisuals();
        }
    };

    public FloatingCapsuleController(Context ctx, OnTapListener tapListener) {
        this.ctx = ctx;
        this.wm = (WindowManager) ctx.getSystemService(Context.WINDOW_SERVICE);
        this.tapListener = tapListener;
        this.touchSlop = ViewConfiguration.get(ctx).getScaledTouchSlop();
    }

    public boolean isAttached() {
        return attached;
    }

    public boolean attach() {
        if (attached) {
            return true;
        }
        if (!PermissionHelper.canDrawOverlays(ctx) || wm == null) {
            return false;
        }
        try {
            buildView();
            wm.addView(rootView, layoutParams);
            attached = true;
            applyNormalVisuals();
            return true;
        } catch (Throwable t) {
            attached = false;
            rootView = null;
            return false;
        }
    }

    public void detach() {
        mainHandler.removeCallbacks(restoreFlashRunnable);
        flashing = false;
        if (attached && rootView != null && wm != null) {
            try {
                wm.removeViewImmediate(rootView);
            } catch (Throwable ignored) {
            }
        }
        attached = false;
        rootView = null;
    }

    public void setVisible(boolean visible) {
        if (!attached || rootView == null) {
            return;
        }
        rootView.setVisibility(visible ? View.VISIBLE : View.GONE);
    }

    public void updateSnapshot(ForegroundSnapshot snapshot) {
        if (snapshot != null && snapshot.isValid()) {
            currentLabel = snapshot.shortCapsuleLabel();
            hasSnapshot = true;
        } else {
            currentLabel = "等待前台活动…";
            hasSnapshot = false;
        }
        if (attached && !flashing) {
            applyNormalVisuals();
        }
    }

    public void flashSaved(String savedLabel) {
        if (!attached || rootView == null) {
            return;
        }
        mainHandler.removeCallbacks(restoreFlashRunnable);
        flashing = true;

        AtlasTheme.Palette p = AtlasTheme.colors(ctx);
        int bg = p.isDark ? 0xFF1F5134 : 0xFF1B6E3D;
        int fg = 0xFFFFFFFF;
        int dot = 0xFF7CF2A7;

        rootView.setBackground(AtlasTheme.roundedShape(ctx, bg, 0, 0, AtlasTheme.RADIUS_PILL));
        dotView.setBackground(AtlasTheme.roundedShape(ctx, dot, 0, 0, AtlasTheme.RADIUS_PILL));
        String shortTitle = (savedLabel != null && savedLabel.length() > 10)
                ? savedLabel.substring(0, 10) + "…"
                : (savedLabel == null ? "" : savedLabel);
        labelView.setText("已保存 · " + shortTitle);
        labelView.setTextColor(fg);
        badgeView.setText("✓");
        badgeView.setTextColor(bg);
        badgeView.setBackground(AtlasTheme.roundedShape(ctx, dot, 0, 0, AtlasTheme.RADIUS_PILL));

        rootView.animate().cancel();
        rootView.animate()
                .scaleX(1.07f)
                .scaleY(1.07f)
                .setDuration(140)
                .withEndAction(new Runnable() {
                    @Override
                    public void run() {
                        if (rootView != null) {
                            rootView.animate().scaleX(1f).scaleY(1f).setDuration(180).start();
                        }
                    }
                })
                .start();

        mainHandler.postDelayed(restoreFlashRunnable, 1500);
    }

    private void applyNormalVisuals() {
        if (rootView == null) {
            return;
        }
        AtlasTheme.Palette p = AtlasTheme.colors(ctx);
        int fill = AtlasTheme.withAlpha(p.surfaceContainerHigh, 0.96f);
        int stroke = AtlasTheme.withAlpha(p.primary, 0.55f);
        rootView.setBackground(AtlasTheme.roundedShape(ctx, fill, stroke, 1, AtlasTheme.RADIUS_PILL));

        int dotColor = hasSnapshot ? p.primary : p.outline;
        dotView.setBackground(AtlasTheme.roundedShape(ctx, dotColor, 0, 0, AtlasTheme.RADIUS_PILL));

        labelView.setText(currentLabel);
        labelView.setTextColor(p.onSurface);

        badgeView.setText("+");
        badgeView.setTextColor(p.onPrimary);
        badgeView.setBackground(AtlasTheme.roundedShape(ctx, p.primary, 0, 0, AtlasTheme.RADIUS_PILL));
    }

    private void buildView() {
        rootView = new LinearLayout(ctx);
        rootView.setOrientation(LinearLayout.HORIZONTAL);
        rootView.setGravity(Gravity.CENTER_VERTICAL);
        rootView.setElevation(AtlasTheme.dp(ctx, 8));
        rootView.setPadding(
                AtlasTheme.dp(ctx, 12),
                AtlasTheme.dp(ctx, 8),
                AtlasTheme.dp(ctx, 8),
                AtlasTheme.dp(ctx, 8));
        rootView.setContentDescription("图谱采集悬浮胶囊");

        // Live status dot
        dotView = new View(ctx);
        LinearLayout.LayoutParams dotLp = new LinearLayout.LayoutParams(
                AtlasTheme.dp(ctx, 8), AtlasTheme.dp(ctx, 8));
        dotLp.rightMargin = AtlasTheme.dp(ctx, 8);
        rootView.addView(dotView, dotLp);

        // Current short activity label (e.g. mm:BaseScanUI)
        labelView = new TextView(ctx);
        labelView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
        labelView.setTypeface(AtlasTheme.fontMedium());
        labelView.setSingleLine(true);
        labelView.setEllipsize(TextUtils.TruncateAt.END);
        labelView.setMaxWidth(AtlasTheme.dp(ctx, 188));
        labelView.setText(currentLabel);
        rootView.addView(labelView);

        // Trailing capture pill icon "+"
        badgeView = new TextView(ctx);
        badgeView.setText("+");
        badgeView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f);
        badgeView.setTypeface(AtlasTheme.fontMedium());
        badgeView.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams bLp = new LinearLayout.LayoutParams(
                AtlasTheme.dp(ctx, 22), AtlasTheme.dp(ctx, 22));
        bLp.leftMargin = AtlasTheme.dp(ctx, 8);
        rootView.addView(badgeView, bLp);

        DisplayMetrics dm = ctx.getResources().getDisplayMetrics();
        SharedPreferences prefs = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        float yRatio = prefs.getFloat(KEY_Y_RATIO, 0.28f);
        boolean alignRight = prefs.getBoolean(KEY_ALIGN_RIGHT, true);

        int marginPx = AtlasTheme.dp(ctx, 10);
        int initY = Math.max(AtlasTheme.dp(ctx, 72),
                Math.min((int) (dm.heightPixels * yRatio), dm.heightPixels - AtlasTheme.dp(ctx, 140)));

        int windowType = (ctx instanceof android.accessibilityservice.AccessibilityService)
                ? WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY
                : WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY;

        layoutParams = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                windowType,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
                PixelFormat.TRANSLUCENT);
        layoutParams.gravity = Gravity.TOP | Gravity.START;
        layoutParams.x = alignRight ? Math.max(marginPx, dm.widthPixels - AtlasTheme.dp(ctx, 200)) : marginPx;
        layoutParams.y = initY;

        rootView.addOnLayoutChangeListener(new View.OnLayoutChangeListener() {
            @Override
            public void onLayoutChange(View v, int left, int top, int right, int bottom,
                                       int oldLeft, int oldTop, int oldRight, int oldBottom) {
                if (!attached || wm == null) return;
                int w = right - left;
                if (w <= 0) return;
                boolean wantRight = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                        .getBoolean(KEY_ALIGN_RIGHT, true);
                int maxX = Math.max(marginPx, dm.widthPixels - w - marginPx);
                int desiredX = wantRight ? maxX : Math.min(layoutParams.x, maxX);
                if (layoutParams.x > maxX || (wantRight && layoutParams.x != maxX && (oldRight - oldLeft) != w)) {
                    layoutParams.x = desiredX;
                    try {
                        wm.updateViewLayout(v, layoutParams);
                    } catch (Throwable ignored) {
                    }
                }
            }
        });

        setupDragAndTap(dm);
    }

    private void setupDragAndTap(final DisplayMetrics dm) {
        rootView.setOnTouchListener(new View.OnTouchListener() {
            private float downRawX;
            private float downRawY;
            private int startX;
            private int startY;
            private boolean dragging;

            @Override
            public boolean onTouch(View v, MotionEvent event) {
                switch (event.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        downRawX = event.getRawX();
                        downRawY = event.getRawY();
                        startX = layoutParams.x;
                        startY = layoutParams.y;
                        dragging = false;
                        v.setAlpha(0.88f);
                        return true;

                    case MotionEvent.ACTION_MOVE:
                        float dx = event.getRawX() - downRawX;
                        float dy = event.getRawY() - downRawY;
                        if (!dragging && Math.hypot(dx, dy) > touchSlop) {
                            dragging = true;
                        }
                        if (dragging && attached && wm != null) {
                            int maxX = Math.max(0, dm.widthPixels - v.getWidth());
                            int maxY = Math.max(0, dm.heightPixels - v.getHeight() - AtlasTheme.dp(ctx, 48));
                            layoutParams.x = Math.max(0, Math.min(maxX, startX + (int) dx));
                            layoutParams.y = Math.max(AtlasTheme.dp(ctx, 44), Math.min(maxY, startY + (int) dy));
                            try {
                                wm.updateViewLayout(v, layoutParams);
                            } catch (Throwable ignored) {
                            }
                        }
                        return true;

                    case MotionEvent.ACTION_UP:
                    case MotionEvent.ACTION_CANCEL:
                        v.setAlpha(1f);
                        if (!dragging && event.getActionMasked() == MotionEvent.ACTION_UP) {
                            if (tapListener != null) {
                                tapListener.onCapsuleTapped();
                            }
                        } else if (dragging && attached && wm != null) {
                            int margin = AtlasTheme.dp(ctx, 10);
                            int center = layoutParams.x + v.getWidth() / 2;
                            boolean snapRight = center >= dm.widthPixels / 2;
                            layoutParams.x = snapRight
                                    ? Math.max(margin, dm.widthPixels - v.getWidth() - margin)
                                    : margin;
                            try {
                                wm.updateViewLayout(v, layoutParams);
                            } catch (Throwable ignored) {
                            }
                            float ratio = Math.max(0.08f, Math.min(0.85f,
                                    layoutParams.y / (float) Math.max(1, dm.heightPixels)));
                            ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                                    .putFloat(KEY_Y_RATIO, ratio)
                                    .putBoolean(KEY_ALIGN_RIGHT, snapRight)
                                    .apply();
                        }
                        return true;
                }
                return false;
            }
        });
    }
}
