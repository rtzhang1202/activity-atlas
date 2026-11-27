package io.github.rtzhang.atlascollector.model;

import org.json.JSONArray;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/**
 * Single captured activity / deeplink / entry record aligned with ActivityAtlas Schema v1.0
 * and docs/EXPORT-FORMAT.md.
 */
public final class CollectedEntry {

    public static final String SOURCE_USER = "user";
    public static final String COLLECTOR_VERSION = "atlas-collector-0.1";

    public static final String TYPE_ACTIVITY = "activity";
    public static final String TYPE_DEEPLINK = "deeplink";
    public static final String TYPE_ENTRY = "入口";

    public static final String[] TYPE_VALUES = new String[]{
            TYPE_ACTIVITY,
            TYPE_DEEPLINK,
            TYPE_ENTRY
    };

    public static final String[] TYPE_DISPLAY_LABELS = new String[]{
            "activity（页面活动）",
            "deeplink（深链 / URI）",
            "入口（应用入口 / Launcher）"
    };

    public final long id;
    public final String packageName;
    public final String activity;
    public final String component;
    public final String appName;
    public final String label;
    public final String description;
    public final List<String> aliases;
    public final String type;
    public final String deepLink;
    public final String source;
    public final String collector;
    public final String updatedAt;
    public final String createdAt;

    public CollectedEntry(long id,
                          String packageName,
                          String activity,
                          String appName,
                          String label,
                          String description,
                          List<String> aliases,
                          String type,
                          String deepLink,
                          String source,
                          String collector,
                          String updatedAt,
                          String createdAt) {
        this.id = id;
        this.packageName = safeTrim(packageName);
        this.activity = normalizeActivity(this.packageName, activity);
        this.component = canonicalComponent(this.packageName, this.activity);
        String resolvedApp = safeTrim(appName);
        this.appName = resolvedApp.isEmpty() ? this.packageName : resolvedApp;
        this.label = safeTrim(label);
        this.description = safeTrim(description);
        this.aliases = aliases == null
                ? Collections.<String>emptyList()
                : Collections.unmodifiableList(new ArrayList<>(aliases));
        this.type = normalizeType(type);
        this.deepLink = safeTrim(deepLink);
        this.source = safeTrim(source).isEmpty() ? SOURCE_USER : safeTrim(source);
        this.collector = safeTrim(collector).isEmpty() ? COLLECTOR_VERSION : safeTrim(collector);
        String now = nowIsoUtc();
        this.updatedAt = safeTrim(updatedAt).isEmpty() ? now : safeTrim(updatedAt);
        this.createdAt = safeTrim(createdAt).isEmpty() ? this.updatedAt : safeTrim(createdAt);
    }

    public static String normalizeActivity(String pkg, String rawClass) {
        String p = safeTrim(pkg);
        String c = safeTrim(rawClass);
        if (c.isEmpty()) {
            return "";
        }
        int slash = c.indexOf('/');
        if (slash >= 0) {
            c = c.substring(slash + 1).trim();
        }
        if (!p.isEmpty() && c.startsWith(p + ".")) {
            return c.substring(p.length());
        }
        return c;
    }

    public static String canonicalComponent(String pkg, String activity) {
        String p = safeTrim(pkg);
        String a = normalizeActivity(p, activity);
        if (p.isEmpty()) {
            return a;
        }
        if (a.isEmpty()) {
            return p;
        }
        return p + "/" + a;
    }

    public static String normalizeType(String raw) {
        String t = safeTrim(raw);
        if (TYPE_DEEPLINK.equalsIgnoreCase(t)) {
            return TYPE_DEEPLINK;
        }
        if (TYPE_ENTRY.equals(t) || "entry".equalsIgnoreCase(t)) {
            return TYPE_ENTRY;
        }
        return TYPE_ACTIVITY;
    }

    public static int typeIndex(String type) {
        String norm = normalizeType(type);
        for (int i = 0; i < TYPE_VALUES.length; i++) {
            if (TYPE_VALUES[i].equals(norm)) {
                return i;
            }
        }
        return 0;
    }

    public static String displayLabelForType(String type) {
        return TYPE_DISPLAY_LABELS[typeIndex(type)];
    }

    public static List<String> parseAliasesInput(String raw) {
        if (raw == null || raw.trim().isEmpty()) {
            return Collections.emptyList();
        }
        String normalized = raw.replace('，', ',').replace('、', ',');
        String[] parts = normalized.split(",");
        LinkedHashSet<String> set = new LinkedHashSet<>();
        for (String part : parts) {
            String trimmed = part.trim();
            if (!trimmed.isEmpty()) {
                set.add(trimmed);
            }
        }
        return new ArrayList<>(set);
    }

    public static String joinAliasesForInput(List<String> aliases) {
        if (aliases == null || aliases.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < aliases.size(); i++) {
            if (i > 0) sb.append(", ");
            sb.append(aliases.get(i));
        }
        return sb.toString();
    }

    public static String aliasesToJson(List<String> aliases) {
        JSONArray arr = new JSONArray();
        if (aliases != null) {
            for (String a : aliases) {
                if (a != null && !a.trim().isEmpty()) {
                    arr.put(a.trim());
                }
            }
        }
        return arr.toString();
    }

    public static List<String> aliasesFromJson(String json) {
        List<String> out = new ArrayList<>();
        if (json == null || json.trim().isEmpty()) {
            return out;
        }
        try {
            JSONArray arr = new JSONArray(json);
            for (int i = 0; i < arr.length(); i++) {
                String s = arr.optString(i, "").trim();
                if (!s.isEmpty()) {
                    out.add(s);
                }
            }
        } catch (Throwable ignored) {
        }
        return out;
    }

    public static String nowIsoUtc() {
        return formatIsoUtc(System.currentTimeMillis());
    }

    public static String formatIsoUtc(long epochMs) {
        SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
        return sdf.format(new Date(epochMs));
    }

    public static String formatLocalDisplayTime(String isoUtc) {
        if (isoUtc == null || isoUtc.trim().isEmpty()) {
            return "";
        }
        try {
            SimpleDateFormat in = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
            in.setTimeZone(TimeZone.getTimeZone("UTC"));
            Date d = in.parse(isoUtc.trim());
            if (d != null) {
                SimpleDateFormat out = new SimpleDateFormat("MM-dd HH:mm", Locale.getDefault());
                return out.format(d);
            }
        } catch (Throwable ignored) {
        }
        return isoUtc;
    }

    /**
     * Deterministic compact single-line JSON matching docs/EXPORT-FORMAT.md (without escaping '/').
     */
    public String toExportJsonLine() {
        StringBuilder sb = new StringBuilder(256);
        sb.append('{');
        appendKv(sb, "package", packageName, true);
        appendKv(sb, "activity", activity, false);
        appendKv(sb, "component", component, false);
        appendKv(sb, "app_name", appName, false);
        appendKv(sb, "label", label, false);
        appendKv(sb, "description", description, false);
        sb.append(",\"aliases\":[");
        for (int i = 0; i < aliases.size(); i++) {
            if (i > 0) sb.append(',');
            appendJsonString(sb, aliases.get(i));
        }
        sb.append(']');
        appendKv(sb, "type", type, false);
        if (!deepLink.isEmpty()) {
            appendKv(sb, "deep_link", deepLink, false);
        }
        appendKv(sb, "source", source, false);
        appendKv(sb, "collector", collector, false);
        appendKv(sb, "updatedAt", updatedAt, false);
        sb.append('}');
        return sb.toString();
    }

    private static void appendKv(StringBuilder sb, String key, String value, boolean first) {
        if (!first) sb.append(',');
        appendJsonString(sb, key);
        sb.append(':');
        appendJsonString(sb, value == null ? "" : value);
    }

    private static void appendJsonString(StringBuilder sb, String value) {
        sb.append('"');
        if (value != null) {
            for (int i = 0; i < value.length(); i++) {
                char ch = value.charAt(i);
                switch (ch) {
                    case '"':
                        sb.append("\\\"");
                        break;
                    case '\\':
                        sb.append("\\\\");
                        break;
                    case '\b':
                        sb.append("\\b");
                        break;
                    case '\f':
                        sb.append("\\f");
                        break;
                    case '\n':
                        sb.append("\\n");
                        break;
                    case '\r':
                        sb.append("\\r");
                        break;
                    case '\t':
                        sb.append("\\t");
                        break;
                    default:
                        if (ch < 0x20) {
                            sb.append(String.format(Locale.US, "\\u%04x", (int) ch));
                        } else {
                            sb.append(ch);
                        }
                        break;
                }
            }
        }
        sb.append('"');
    }

    private static String safeTrim(String s) {
        return s == null ? "" : s.trim();
    }
}
