package io.github.rtzhang.atlascollector.service;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.provider.Settings;
import android.text.TextUtils;

/**
 * Non-root permission inspection and Settings navigation helpers
 * (AccessibilityService + SYSTEM_ALERT_WINDOW overlay permission).
 */
public final class PermissionHelper {

    private PermissionHelper() {
    }

    public static boolean canDrawOverlays(Context ctx) {
        try {
            return Settings.canDrawOverlays(ctx);
        } catch (Throwable t) {
            return false;
        }
    }

    public static boolean isAccessibilityServiceEnabled(Context ctx) {
        if (AtlasAccessibilityService.isRunning()) {
            return true;
        }
        try {
            String enabled = Settings.Secure.getString(
                    ctx.getContentResolver(),
                    Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
            if (TextUtils.isEmpty(enabled)) {
                return false;
            }
            ComponentName target = new ComponentName(ctx, AtlasAccessibilityService.class);
            String full = target.flattenToString();
            String shortForm = target.flattenToShortString();
            TextUtils.SimpleStringSplitter splitter = new TextUtils.SimpleStringSplitter(':');
            splitter.setString(enabled);
            while (splitter.hasNext()) {
                String item = splitter.next().trim();
                if (item.equalsIgnoreCase(full) || item.equalsIgnoreCase(shortForm)) {
                    return true;
                }
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    public static void openAccessibilitySettings(Context ctx) {
        Intent intent = new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        ctx.startActivity(intent);
    }

    public static void openOverlayPermissionSettings(Context ctx) {
        Intent intent = new Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:" + ctx.getPackageName()));
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            ctx.startActivity(intent);
        } catch (Throwable t) {
            Intent fallback = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION);
            fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(fallback);
        }
    }
}
