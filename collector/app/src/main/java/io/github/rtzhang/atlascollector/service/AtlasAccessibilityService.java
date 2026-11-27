package io.github.rtzhang.atlascollector.service;

import android.accessibilityservice.AccessibilityService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;
import android.widget.Toast;

import io.github.rtzhang.atlascollector.model.ForegroundSnapshot;
import io.github.rtzhang.atlascollector.ui.CaptureSheetActivity;

import java.util.concurrent.CopyOnWriteArraySet;

/**
 * Pure non-root AccessibilityService listening exclusively to TYPE_WINDOW_STATE_CHANGED
 * to track the active foreground Activity (packageName + className + PackageManager label)
 * and drive the floating capture capsule.
 *
 * Zero root, zero su, zero shell execution.
 */
public final class AtlasAccessibilityService extends AccessibilityService {

    private static final String TAG = "AtlasCollectorSvc";
    private static final String PREFS = "atlas_service_prefs";
    private static final String KEY_CAPSULE_ENABLED = "capsule_enabled";
    private static final long PERMISSION_WATCHDOG_MS = 2000L;

    public interface StateListener {
        void onServiceStateChanged();
    }

    private static volatile AtlasAccessibilityService activeInstance;
    private static volatile ForegroundSnapshot latestSnapshot;
    private static volatile boolean overlayRevokedWarning = false;
    private static volatile boolean captureSheetOpen = false;
    private static final CopyOnWriteArraySet<StateListener> LISTENERS = new CopyOnWriteArraySet<>();

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private FloatingCapsuleController capsuleController;

    private final Runnable permissionWatchdog = new Runnable() {
        @Override
        public void run() {
            if (activeInstance != AtlasAccessibilityService.this) {
                return;
            }
            syncCapsulePermissionState(true);
            mainHandler.postDelayed(this, PERMISSION_WATCHDOG_MS);
        }
    };

    // -------------------------------------------------------------- Static State API

    public static boolean isRunning() {
        return activeInstance != null;
    }

    public static ForegroundSnapshot getLatestSnapshot() {
        return latestSnapshot;
    }

    public static boolean hasOverlayRevokedWarning() {
        return overlayRevokedWarning;
    }

    public static void clearOverlayRevokedWarning() {
        overlayRevokedWarning = false;
    }

    public static boolean isCapsuleUserEnabled(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .getBoolean(KEY_CAPSULE_ENABLED, true);
    }

    public static void setCapsuleUserEnabled(Context ctx, boolean enabled) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .edit()
                .putBoolean(KEY_CAPSULE_ENABLED, enabled)
                .apply();
        AtlasAccessibilityService svc = activeInstance;
        if (svc != null) {
            svc.mainHandler.post(new Runnable() {
                @Override
                public void run() {
                    svc.syncCapsulePermissionState(false);
                    notifyListeners();
                }
            });
        } else {
            notifyListeners();
        }
    }

    public static void addStateListener(StateListener l) {
        if (l != null) {
            LISTENERS.add(l);
        }
    }

    public static void removeStateListener(StateListener l) {
        if (l != null) {
            LISTENERS.remove(l);
        }
    }

    public static void notifyCaptureSheetVisibility(final boolean open) {
        captureSheetOpen = open;
        final AtlasAccessibilityService svc = activeInstance;
        if (svc != null) {
            svc.mainHandler.post(new Runnable() {
                @Override
                public void run() {
                    if (svc.capsuleController != null) {
                        svc.capsuleController.setVisible(!open);
                    }
                }
            });
        }
    }

    public static void notifyEntrySaved(final String savedLabel) {
        captureSheetOpen = false;
        final AtlasAccessibilityService svc = activeInstance;
        if (svc != null) {
            svc.mainHandler.post(new Runnable() {
                @Override
                public void run() {
                    if (svc.capsuleController != null) {
                        svc.capsuleController.setVisible(true);
                        svc.capsuleController.flashSaved(savedLabel);
                    }
                }
            });
        }
        notifyListeners();
    }

    public static void refreshOverlayNow() {
        final AtlasAccessibilityService svc = activeInstance;
        if (svc != null) {
            svc.mainHandler.post(new Runnable() {
                @Override
                public void run() {
                    svc.syncCapsulePermissionState(false);
                }
            });
        }
    }

    private static void notifyListeners() {
        for (StateListener l : LISTENERS) {
            try {
                l.onServiceStateChanged();
            } catch (Throwable ignored) {
            }
        }
    }

    // -------------------------------------------------------------- Lifecycle

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        activeInstance = this;
        capsuleController = new FloatingCapsuleController(this, new FloatingCapsuleController.OnTapListener() {
            @Override
            public void onCapsuleTapped() {
                openCaptureSheet();
            }
        });
        syncCapsulePermissionState(false);
        mainHandler.removeCallbacks(permissionWatchdog);
        mainHandler.postDelayed(permissionWatchdog, PERMISSION_WATCHDOG_MS);
        notifyListeners();
        Log.i(TAG, "AtlasAccessibilityService connected");
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null || event.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            return;
        }
        syncCapsulePermissionState(true);

        CharSequence pkgCs = event.getPackageName();
        CharSequence clsCs = event.getClassName();
        if (pkgCs == null || clsCs == null) {
            return;
        }
        String pkg = pkgCs.toString().trim();
        String cls = clsCs.toString().trim();
        if (pkg.isEmpty() || cls.isEmpty()) {
            return;
        }
        // Ignore our own app so tapping capsule / returning to MainActivity preserves target snapshot
        if (pkg.equals(getPackageName())) {
            return;
        }
        if (!isRealActivity(pkg, cls)) {
            return;
        }

        String appName = resolveAppLabel(pkg);
        ForegroundSnapshot snap = new ForegroundSnapshot(pkg, cls, appName, System.currentTimeMillis());
        if (!snap.isValid()) {
            return;
        }
        if (latestSnapshot != null && snap.component.equals(latestSnapshot.component)) {
            return;
        }

        latestSnapshot = snap;
        Log.i(TAG, "Foreground activity: " + snap.component + " (" + snap.appName + ") -> " + snap.shortCapsuleLabel());
        if (capsuleController != null) {
            capsuleController.updateSnapshot(snap);
        }
        notifyListeners();
    }

    @Override
    public void onInterrupt() {
        // Required override; keep capsule state synced
        syncCapsulePermissionState(true);
    }

    @Override
    public boolean onUnbind(Intent intent) {
        teardown("无障碍服务已关闭，采集胶囊已隐藏");
        return super.onUnbind(intent);
    }

    @Override
    public void onDestroy() {
        teardown(null);
        super.onDestroy();
    }

    private void teardown(String toastMsg) {
        mainHandler.removeCallbacks(permissionWatchdog);
        if (capsuleController != null) {
            capsuleController.detach();
            capsuleController = null;
        }
        if (activeInstance == this) {
            activeInstance = null;
        }
        if (toastMsg != null) {
            Toast.makeText(getApplicationContext(), toastMsg, Toast.LENGTH_SHORT).show();
        }
        notifyListeners();
        Log.i(TAG, "AtlasAccessibilityService stopped");
    }

    // -------------------------------------------------------------- Helpers

    private void syncCapsulePermissionState(boolean alertOnRevoke) {
        if (capsuleController == null) {
            return;
        }
        boolean userEnabled = isCapsuleUserEnabled(this);
        boolean canOverlay = PermissionHelper.canDrawOverlays(this);

        if (!canOverlay) {
            boolean wasAttached = capsuleController.isAttached();
            if (wasAttached) {
                capsuleController.detach();
                overlayRevokedWarning = true;
                if (alertOnRevoke) {
                    Toast.makeText(
                            getApplicationContext(),
                            "悬浮窗权限已撤销，采集胶囊已自动隐藏",
                            Toast.LENGTH_LONG).show();
                }
                notifyListeners();
            }
            return;
        }

        overlayRevokedWarning = false;
        if (!userEnabled) {
            if (capsuleController.isAttached()) {
                capsuleController.detach();
            }
            return;
        }

        if (!capsuleController.isAttached()) {
            if (capsuleController.attach()) {
                capsuleController.updateSnapshot(latestSnapshot);
                capsuleController.setVisible(!captureSheetOpen);
            }
        }
    }

    private void openCaptureSheet() {
        if (!PermissionHelper.canDrawOverlays(this)) {
            syncCapsulePermissionState(true);
            return;
        }
        Intent intent = new Intent(this, CaptureSheetActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_NO_ANIMATION);
        ForegroundSnapshot snap = latestSnapshot;
        if (snap != null && snap.isValid()) {
            intent.putExtra(CaptureSheetActivity.EXTRA_PACKAGE, snap.packageName);
            intent.putExtra(CaptureSheetActivity.EXTRA_ACTIVITY, snap.activity);
            intent.putExtra(CaptureSheetActivity.EXTRA_COMPONENT, snap.component);
            intent.putExtra(CaptureSheetActivity.EXTRA_APP_NAME, snap.appName);
        }
        try {
            captureSheetOpen = true;
            if (capsuleController != null) {
                capsuleController.setVisible(false);
            }
            startActivity(intent);
        } catch (Throwable t) {
            captureSheetOpen = false;
            if (capsuleController != null) {
                capsuleController.setVisible(true);
            }
            Toast.makeText(this, "打开采集面板失败：" + t.getMessage(), Toast.LENGTH_SHORT).show();
        }
    }

    /**
     * Filters out transient non-Activity windows (Toasts, Dialogs, IMEs, FrameLayouts, SystemUI panels).
     * Uses pure non-root PackageManager.getActivityInfo as primary authoritative check.
     */
    private boolean isRealActivity(String pkg, String cls) {
        // Reject obvious non-Activity framework widgets/dialogs/IME windows immediately
        if (cls.startsWith("android.widget.")
                || cls.startsWith("android.view.")
                || cls.startsWith("android.inputmethodservice.")
                || cls.equals("android.app.Dialog")
                || cls.equals("android.app.AlertDialog")
                || cls.contains("PopupWindow")
                || cls.contains("SoftInputWindow")
                || cls.endsWith("Dialog")
                || cls.endsWith("Layout")
                || cls.endsWith("Toast")) {
            return false;
        }
        if ("com.android.systemui".equals(pkg)) {
            // Ignore notification shade / volume dialog / recents scrims unless genuinely a registered Activity
            try {
                getPackageManager().getActivityInfo(new ComponentName(pkg, cls), 0);
                return cls.endsWith("Activity");
            } catch (Throwable ignored) {
                return false;
            }
        }

        // Primary check: registered Activity in PackageManager (works for exported & non-exported activities)
        try {
            getPackageManager().getActivityInfo(new ComponentName(pkg, cls), 0);
            return true;
        } catch (PackageManager.NameNotFoundException ignored) {
            // Fallback for dynamic / alias / unresolvable classes that clearly name an Activity/UI screen
            return cls.indexOf('.') > 0
                    && (cls.endsWith("Activity")
                    || cls.endsWith("UI")
                    || cls.endsWith("Screen")
                    || cls.endsWith("SubSettings")
                    || cls.endsWith("Settings"));
        } catch (Throwable ignored) {
            return false;
        }
    }

    private String resolveAppLabel(String pkg) {
        try {
            PackageManager pm = getPackageManager();
            ApplicationInfo info = pm.getApplicationInfo(pkg, 0);
            CharSequence label = pm.getApplicationLabel(info);
            if (label != null && label.length() > 0) {
                return label.toString().trim();
            }
        } catch (Throwable ignored) {
        }
        return pkg;
    }
}
