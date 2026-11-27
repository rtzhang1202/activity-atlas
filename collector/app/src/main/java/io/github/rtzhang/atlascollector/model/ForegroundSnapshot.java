package io.github.rtzhang.atlascollector.model;

/**
 * Immutable snapshot of the latest foreground external Android Activity observed
 * via AccessibilityService (TYPE_WINDOW_STATE_CHANGED).
 */
public final class ForegroundSnapshot {

    public final String packageName;
    public final String rawClassName;
    public final String activity;
    public final String component;
    public final String appName;
    public final long observedAtMs;

    public ForegroundSnapshot(String packageName,
                              String rawClassName,
                              String appName,
                              long observedAtMs) {
        this.packageName = packageName == null ? "" : packageName.trim();
        this.rawClassName = rawClassName == null ? "" : rawClassName.trim();
        this.activity = CollectedEntry.normalizeActivity(this.packageName, this.rawClassName);
        this.component = CollectedEntry.canonicalComponent(this.packageName, this.activity);
        String resolvedApp = appName == null ? "" : appName.trim();
        this.appName = resolvedApp.isEmpty() ? this.packageName : resolvedApp;
        this.observedAtMs = observedAtMs;
    }

    public boolean isValid() {
        return !packageName.isEmpty() && !activity.isEmpty();
    }

    /**
     * Compact capsule display format, e.g. "mm:BaseScanUI" or "settings:SubSettings".
     */
    public String shortCapsuleLabel() {
        if (!isValid()) {
            return "等待前台活动…";
        }
        String pkgTail = packageName;
        int lastPkgDot = packageName.lastIndexOf('.');
        if (lastPkgDot >= 0 && lastPkgDot < packageName.length() - 1) {
            pkgTail = packageName.substring(lastPkgDot + 1);
        }

        String clsSimple = activity;
        int lastClsDot = activity.lastIndexOf('.');
        if (lastClsDot >= 0 && lastClsDot < activity.length() - 1) {
            clsSimple = activity.substring(lastClsDot + 1);
        }
        return pkgTail + ":" + clsSimple;
    }
}
