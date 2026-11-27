package io.github.rtzhang.atlascollector.data;

import android.content.ClipData;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;

import io.github.rtzhang.atlascollector.model.CollectedEntry;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Exports single or all {@link CollectedEntry} records as UTF-8 JSONL to:
 * 1. Public {@code Documents/AtlasCollector/<filename>.jsonl} (via MediaStore on API 29+, zero storage permission required).
 * 2. App-private staging file served via {@link ExportFileProvider} for Share Intent (WeChat / Email / Files).
 */
public final class ExportManager {

    public static final String SUBDIR = "AtlasCollector";

    public static final class ExportResult {
        public final String fileName;
        public final int count;
        public final String jsonlContent;
        public final String publicDisplayPath;
        public final Uri shareUri;
        public final boolean savedToDocuments;

        public ExportResult(String fileName,
                            int count,
                            String jsonlContent,
                            String publicDisplayPath,
                            Uri shareUri,
                            boolean savedToDocuments) {
            this.fileName = fileName;
            this.count = count;
            this.jsonlContent = jsonlContent;
            this.publicDisplayPath = publicDisplayPath;
            this.shareUri = shareUri;
            this.savedToDocuments = savedToDocuments;
        }
    }

    private ExportManager() {
    }

    public static ExportResult exportSingle(Context ctx, CollectedEntry entry) throws IOException {
        return exportEntries(ctx, Collections.singletonList(entry), "atlas_single");
    }

    public static ExportResult exportAll(Context ctx, List<CollectedEntry> entries) throws IOException {
        return exportEntries(ctx, entries, "atlas_export");
    }

    private static ExportResult exportEntries(Context ctx,
                                              List<CollectedEntry> entries,
                                              String prefix) throws IOException {
        if (entries == null || entries.isEmpty()) {
            throw new IOException("没有可导出的采集记录");
        }
        StringBuilder sb = new StringBuilder();
        for (CollectedEntry e : entries) {
            sb.append(e.toExportJsonLine()).append('\n');
        }
        String content = sb.toString();
        byte[] bytes = content.getBytes(StandardCharsets.UTF_8);

        String stamp = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(new Date());
        String fileName = prefix + "_" + stamp + ".jsonl";

        // 1. Write app-private copy for ExportFileProvider sharing
        File staged = new File(ExportFileProvider.exportDir(ctx), fileName);
        try (FileOutputStream fos = new FileOutputStream(staged)) {
            fos.write(bytes);
            fos.flush();
        }
        Uri shareUri = ExportFileProvider.uriForFileName(fileName);

        // 2. Write public copy to Documents/AtlasCollector/
        String publicPath = "Documents/" + SUBDIR + "/" + fileName;
        boolean savedPublic = writeToPublicDocuments(ctx, fileName, bytes);
        if (!savedPublic) {
            publicPath = staged.getAbsolutePath();
        }

        return new ExportResult(fileName, entries.size(), content, publicPath, shareUri, savedPublic);
    }

    private static boolean writeToPublicDocuments(Context ctx, String fileName, byte[] bytes) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ContentResolver resolver = ctx.getContentResolver();
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, fileName);
            // application/octet-stream keeps the exact .jsonl suffix intact in MediaStore
            values.put(MediaStore.MediaColumns.MIME_TYPE, "application/octet-stream");
            values.put(MediaStore.MediaColumns.RELATIVE_PATH,
                    Environment.DIRECTORY_DOCUMENTS + "/" + SUBDIR);
            Uri uri = null;
            try {
                uri = resolver.insert(MediaStore.Files.getContentUri("external"), values);
                if (uri == null) {
                    return false;
                }
                try (OutputStream os = resolver.openOutputStream(uri)) {
                    if (os == null) {
                        return false;
                    }
                    os.write(bytes);
                    os.flush();
                }
                return true;
            } catch (Throwable ignored) {
                if (uri != null) {
                    try {
                        resolver.delete(uri, null, null);
                    } catch (Throwable ignored2) {
                    }
                }
                return false;
            }
        } else {
            try {
                File docs = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOCUMENTS);
                File dir = new File(docs, SUBDIR);
                if (!dir.exists() && !dir.mkdirs()) {
                    return false;
                }
                File out = new File(dir, fileName);
                try (FileOutputStream fos = new FileOutputStream(out)) {
                    fos.write(bytes);
                    fos.flush();
                }
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }
    }

    public static Intent buildShareIntent(ExportResult result) {
        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_STREAM, result.shareUri);
        send.putExtra(Intent.EXTRA_SUBJECT, "ActivityAtlas 采集导出 (" + result.count + " 条)");
        send.putExtra(Intent.EXTRA_TEXT,
                "图谱采集导出文件：" + result.fileName + "（共 " + result.count + " 条记录）");
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        send.setClipData(ClipData.newRawUri(result.fileName, result.shareUri));
        return Intent.createChooser(send, "分享 JSONL 到微信 / 邮件");
    }
}
