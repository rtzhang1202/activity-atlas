package io.github.rtzhang.atlascollector.data;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import io.github.rtzhang.atlascollector.model.CollectedEntry;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Pure local SQLite repository for captured AtlasCollector entries.
 */
public final class EntryStore extends SQLiteOpenHelper {

    private static final String DB_NAME = "atlas_collector.db";
    private static final int DB_VERSION = 1;
    private static final String TABLE = "entries";

    private static volatile EntryStore instance;

    public static EntryStore get(Context ctx) {
        if (instance == null) {
            synchronized (EntryStore.class) {
                if (instance == null) {
                    instance = new EntryStore(ctx.getApplicationContext());
                }
            }
        }
        return instance;
    }

    private EntryStore(Context context) {
        super(context, DB_NAME, null, DB_VERSION);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL(
                "CREATE TABLE " + TABLE + " ("
                        + "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                        + "package_name TEXT NOT NULL,"
                        + "activity TEXT NOT NULL,"
                        + "component TEXT NOT NULL UNIQUE,"
                        + "app_name TEXT NOT NULL,"
                        + "label TEXT NOT NULL,"
                        + "description TEXT NOT NULL DEFAULT '',"
                        + "aliases_json TEXT NOT NULL DEFAULT '[]',"
                        + "entry_type TEXT NOT NULL DEFAULT 'activity',"
                        + "deep_link TEXT NOT NULL DEFAULT '',"
                        + "source TEXT NOT NULL DEFAULT 'user',"
                        + "collector TEXT NOT NULL DEFAULT 'atlas-collector-0.1',"
                        + "updated_at TEXT NOT NULL,"
                        + "created_at TEXT NOT NULL"
                        + ")"
        );
        db.execSQL("CREATE INDEX idx_entries_updated_at ON " + TABLE + "(updated_at DESC)");
        db.execSQL("CREATE INDEX idx_entries_package ON " + TABLE + "(package_name)");
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        // Reserved for future schema migrations
    }

    /**
     * Insert or update by canonical component name. Returns the saved entry with row ID.
     */
    public synchronized CollectedEntry upsert(CollectedEntry entry) {
        SQLiteDatabase db = getWritableDatabase();
        CollectedEntry existing = findByComponentInternal(db, entry.component);
        String now = CollectedEntry.nowIsoUtc();

        ContentValues cv = toContentValues(entry, now, existing != null ? existing.createdAt : now);
        if (existing != null) {
            db.update(TABLE, cv, "id = ?", new String[]{String.valueOf(existing.id)});
            return findByIdInternal(db, existing.id);
        } else {
            long newId = db.insertOrThrow(TABLE, null, cv);
            return findByIdInternal(db, newId);
        }
    }

    public synchronized CollectedEntry updateById(long id, CollectedEntry entry) {
        SQLiteDatabase db = getWritableDatabase();
        CollectedEntry existing = findByIdInternal(db, id);
        String now = CollectedEntry.nowIsoUtc();
        String createdAt = existing != null ? existing.createdAt : now;
        ContentValues cv = toContentValues(entry, now, createdAt);
        db.update(TABLE, cv, "id = ?", new String[]{String.valueOf(id)});
        return findByIdInternal(db, id);
    }

    public synchronized boolean deleteById(long id) {
        SQLiteDatabase db = getWritableDatabase();
        int affected = db.delete(TABLE, "id = ?", new String[]{String.valueOf(id)});
        return affected > 0;
    }

    public synchronized CollectedEntry findByComponent(String component) {
        if (component == null || component.trim().isEmpty()) {
            return null;
        }
        return findByComponentInternal(getReadableDatabase(), component.trim());
    }

    public synchronized List<CollectedEntry> queryAll(String filterQuery) {
        SQLiteDatabase db = getReadableDatabase();
        List<CollectedEntry> result = new ArrayList<>();
        String q = filterQuery == null ? "" : filterQuery.trim().toLowerCase(Locale.ROOT);

        Cursor c = db.query(TABLE, null, null, null, null, null, "updated_at DESC, id DESC");
        try {
            while (c.moveToNext()) {
                CollectedEntry item = fromCursor(c);
                if (q.isEmpty() || matchesQuery(item, q)) {
                    result.add(item);
                }
            }
        } finally {
            c.close();
        }
        return result;
    }

    public synchronized int countAll() {
        Cursor c = getReadableDatabase().rawQuery("SELECT COUNT(*) FROM " + TABLE, null);
        try {
            return c.moveToFirst() ? c.getInt(0) : 0;
        } finally {
            c.close();
        }
    }

    public synchronized int countDistinctPackages() {
        Cursor c = getReadableDatabase().rawQuery("SELECT COUNT(DISTINCT package_name) FROM " + TABLE, null);
        try {
            return c.moveToFirst() ? c.getInt(0) : 0;
        } finally {
            c.close();
        }
    }

    private CollectedEntry findByComponentInternal(SQLiteDatabase db, String component) {
        Cursor c = db.query(TABLE, null, "component = ?", new String[]{component}, null, null, null, "1");
        try {
            return c.moveToFirst() ? fromCursor(c) : null;
        } finally {
            c.close();
        }
    }

    private CollectedEntry findByIdInternal(SQLiteDatabase db, long id) {
        Cursor c = db.query(TABLE, null, "id = ?", new String[]{String.valueOf(id)}, null, null, null, "1");
        try {
            return c.moveToFirst() ? fromCursor(c) : null;
        } finally {
            c.close();
        }
    }

    private static ContentValues toContentValues(CollectedEntry entry, String updatedAt, String createdAt) {
        ContentValues cv = new ContentValues();
        cv.put("package_name", entry.packageName);
        cv.put("activity", entry.activity);
        cv.put("component", entry.component);
        cv.put("app_name", entry.appName);
        cv.put("label", entry.label);
        cv.put("description", entry.description);
        cv.put("aliases_json", CollectedEntry.aliasesToJson(entry.aliases));
        cv.put("entry_type", entry.type);
        cv.put("deep_link", entry.deepLink);
        cv.put("source", CollectedEntry.SOURCE_USER);
        cv.put("collector", CollectedEntry.COLLECTOR_VERSION);
        cv.put("updated_at", updatedAt);
        cv.put("created_at", createdAt);
        return cv;
    }

    private static CollectedEntry fromCursor(Cursor c) {
        return new CollectedEntry(
                c.getLong(c.getColumnIndexOrThrow("id")),
                c.getString(c.getColumnIndexOrThrow("package_name")),
                c.getString(c.getColumnIndexOrThrow("activity")),
                c.getString(c.getColumnIndexOrThrow("app_name")),
                c.getString(c.getColumnIndexOrThrow("label")),
                c.getString(c.getColumnIndexOrThrow("description")),
                CollectedEntry.aliasesFromJson(c.getString(c.getColumnIndexOrThrow("aliases_json"))),
                c.getString(c.getColumnIndexOrThrow("entry_type")),
                c.getString(c.getColumnIndexOrThrow("deep_link")),
                c.getString(c.getColumnIndexOrThrow("source")),
                c.getString(c.getColumnIndexOrThrow("collector")),
                c.getString(c.getColumnIndexOrThrow("updated_at")),
                c.getString(c.getColumnIndexOrThrow("created_at"))
        );
    }

    private static boolean matchesQuery(CollectedEntry e, String qLower) {
        if (contains(e.label, qLower)) return true;
        if (contains(e.appName, qLower)) return true;
        if (contains(e.packageName, qLower)) return true;
        if (contains(e.activity, qLower)) return true;
        if (contains(e.component, qLower)) return true;
        if (contains(e.description, qLower)) return true;
        if (contains(e.type, qLower)) return true;
        for (String a : e.aliases) {
            if (contains(a, qLower)) return true;
        }
        return false;
    }

    private static boolean contains(String haystack, String needleLower) {
        return haystack != null && haystack.toLowerCase(Locale.ROOT).contains(needleLower);
    }
}
