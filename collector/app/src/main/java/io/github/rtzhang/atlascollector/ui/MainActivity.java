package io.github.rtzhang.atlascollector.ui;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import io.github.rtzhang.atlascollector.data.EntryStore;
import io.github.rtzhang.atlascollector.data.ExportManager;
import io.github.rtzhang.atlascollector.model.CollectedEntry;
import io.github.rtzhang.atlascollector.model.ForegroundSnapshot;
import io.github.rtzhang.atlascollector.service.AtlasAccessibilityService;
import io.github.rtzhang.atlascollector.service.PermissionHelper;

import java.util.List;

/**
 * AtlasCollector main M3 screen:
 * - Permission onboarding & live status card (AccessibilityService + SYSTEM_ALERT_WINDOW, pure non-root).
 * - Permission revocation alert banner when either permission is withdrawn.
 * - Floating capsule switch + latest captured foreground Activity preview.
 * - Searchable local library of captured entries (edit / single export / delete) + full export & share.
 */
public final class MainActivity extends Activity implements AtlasAccessibilityService.StateListener {

    private LinearLayout rootContent;
    private LinearLayout permissionSection;
    private LinearLayout liveStatusSection;
    private LinearLayout entriesContainer;
    private TextView statsText;
    private TextView exportAllBtn;
    private EditText searchInput;
    private String currentQuery = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        AtlasTheme.Palette p = AtlasTheme.colors(this);
        buildShell();
        AtlasTheme.applyEdgeToEdge(getWindow(), p.isDark);
    }

    @Override
    protected void onResume() {
        super.onResume();
        AtlasAccessibilityService.addStateListener(this);
        AtlasAccessibilityService.refreshOverlayNow();
        refreshAll();
    }

    @Override
    protected void onPause() {
        AtlasAccessibilityService.removeStateListener(this);
        super.onPause();
    }

    @Override
    public void onServiceStateChanged() {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                refreshAll();
            }
        });
    }

    private void buildShell() {
        final AtlasTheme.Palette p = AtlasTheme.colors(this);

        final ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(p.surface);
        scroll.setVerticalScrollBarEnabled(false);

        rootContent = new LinearLayout(this);
        rootContent.setOrientation(LinearLayout.VERTICAL);
        final int ph = AtlasTheme.dp(this, 16);
        final int ptBase = AtlasTheme.dp(this, 24);
        final int pbBase = AtlasTheme.dp(this, 36);
        rootContent.setPadding(ph, ptBase, ph, pbBase);

        scroll.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override
            public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                int top = insets.getSystemWindowInsetTop();
                int bot = insets.getSystemWindowInsetBottom();
                rootContent.setPadding(ph, top + AtlasTheme.dp(MainActivity.this, 16),
                        ph, bot + pbBase);
                return insets;
            }
        });

        // ---- Top App Bar ----
        LinearLayout topBar = new LinearLayout(this);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);

        LinearLayout titleCol = new LinearLayout(this);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        titleCol.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        titleCol.addView(AtlasTheme.makeText(this, "图谱采集", 26, true, p.onSurface));
        titleCol.addView(AtlasTheme.makeText(this, "ActivityAtlas 非 ROOT 实时采集器", 12.5f, false, p.onSurfaceVariant));
        topBar.addView(titleCol);

        exportAllBtn = AtlasTheme.makeButton(this, "导出 JSONL", AtlasTheme.ButtonStyle.FILLED,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        handleExportAll();
                    }
                });
        topBar.addView(exportAllBtn);
        rootContent.addView(topBar);

        // ---- Dynamic Permission Onboarding / Revocation Section ----
        permissionSection = new LinearLayout(this);
        permissionSection.setOrientation(LinearLayout.VERTICAL);
        rootContent.addView(permissionSection);

        // ---- Live Capsule Control & Current Foreground Preview ----
        liveStatusSection = new LinearLayout(this);
        liveStatusSection.setOrientation(LinearLayout.VERTICAL);
        rootContent.addView(liveStatusSection);

        // ---- Local Library Section ----
        LinearLayout libHeader = new LinearLayout(this);
        libHeader.setOrientation(LinearLayout.HORIZONTAL);
        libHeader.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams lhLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lhLp.topMargin = AtlasTheme.dp(this, 16);
        libHeader.setLayoutParams(lhLp);

        TextView libTitle = AtlasTheme.makeText(this, "本地采集库", 16, true, p.onSurface);
        libTitle.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        libHeader.addView(libTitle);

        statsText = AtlasTheme.makeText(this, "0 条", 12.5f, true, p.primary);
        libHeader.addView(statsText);
        rootContent.addView(libHeader);

        searchInput = AtlasTheme.makeInput(this, "搜索功能名、APP、包名、别名或描述…", "", false);
        searchInput.setContentDescription("搜索本地采集库");
        searchInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                currentQuery = s == null ? "" : s.toString();
                refreshEntriesList();
            }

            @Override
            public void afterTextChanged(Editable s) {
            }
        });
        rootContent.addView(searchInput);

        entriesContainer = new LinearLayout(this);
        entriesContainer.setOrientation(LinearLayout.VERTICAL);
        rootContent.addView(entriesContainer);

        scroll.addView(rootContent, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(scroll);
    }

    private void refreshAll() {
        refreshPermissionSection();
        refreshLiveStatusSection();
        refreshEntriesList();
    }

    private void refreshPermissionSection() {
        permissionSection.removeAllViews();
        AtlasTheme.Palette p = AtlasTheme.colors(this);

        boolean accOk = PermissionHelper.isAccessibilityServiceEnabled(this);
        boolean ovOk = PermissionHelper.canDrawOverlays(this);

        // Revocation alert card if overlay permission was revoked while running
        if (!ovOk && AtlasAccessibilityService.hasOverlayRevokedWarning()) {
            LinearLayout alert = new LinearLayout(this);
            alert.setOrientation(LinearLayout.VERTICAL);
            alert.setBackground(AtlasTheme.roundedShape(this, p.errorContainer, 0, 0, AtlasTheme.RADIUS_CARD));
            alert.setPadding(AtlasTheme.dp(this, 18), AtlasTheme.dp(this, 14),
                    AtlasTheme.dp(this, 18), AtlasTheme.dp(this, 14));
            LinearLayout.LayoutParams aLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            aLp.topMargin = AtlasTheme.dp(this, 10);
            alert.setLayoutParams(aLp);
            alert.addView(AtlasTheme.makeText(this, "悬浮窗权限已被撤销", 14, true, p.onErrorContainer));
            alert.addView(AtlasTheme.makeText(this, "采集胶囊已自动隐藏，重新授予悬浮窗权限后即可立即恢复。", 12.5f, false, p.onErrorContainer));
            permissionSection.addView(alert);
        }

        // Onboarding & Permission Checklist Card
        LinearLayout card = AtlasTheme.makeCard(this);
        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        TextView hTitle = AtlasTheme.makeText(
                this,
                (accOk && ovOk) ? "采集权限就绪" : "首次使用 · 权限引导",
                16, true, p.onSurface);
        hTitle.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        head.addView(hTitle);
        head.addView(AtlasTheme.makeChip(
                this,
                (accOk && ovOk) ? "全部就绪" : "需开启 2 项",
                (accOk && ovOk) ? p.successContainer : p.errorContainer,
                (accOk && ovOk) ? p.onSuccessContainer : p.onErrorContainer));
        card.addView(head);

        if (!(accOk && ovOk)) {
            TextView intro = AtlasTheme.makeText(
                    this,
                    "纯非 ROOT 运行：只需开启「无障碍服务」监听前台页面，并开启「悬浮窗」显示实时胶囊。",
                    12.5f, false, p.onSurfaceVariant);
            LinearLayout.LayoutParams iLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            iLp.topMargin = AtlasTheme.dp(this, 6);
            card.addView(intro, iLp);
        }

        // Row 1: AccessibilityService
        card.addView(makePermissionRow(
                "1. 无障碍服务",
                accOk ? "已开启 · 实时监听前台包名与 Activity" : "未开启 · 点击前往系统无障碍设置启用「图谱采集」",
                accOk,
                "去开启",
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        PermissionHelper.openAccessibilitySettings(MainActivity.this);
                    }
                }));

        // Row 2: Overlay Permission
        card.addView(makePermissionRow(
                "2. 悬浮窗权限",
                ovOk ? "已授权 · 悬浮胶囊可在任意 APP 上层展示" : "未授权 · 点击允许在其他应用上层显示",
                ovOk,
                "去授权",
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        PermissionHelper.openOverlayPermissionSettings(MainActivity.this);
                    }
                }));

        permissionSection.addView(card);
    }

    private LinearLayout makePermissionRow(String title, String subtitle, boolean granted,
                                           String actionLabel, View.OnClickListener onAction) {
        AtlasTheme.Palette p = AtlasTheme.colors(this);
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setBackground(AtlasTheme.roundedShape(this, p.surfaceContainerHigh, 0, 0, AtlasTheme.RADIUS_CARD));
        row.setPadding(AtlasTheme.dp(this, 14), AtlasTheme.dp(this, 12),
                AtlasTheme.dp(this, 14), AtlasTheme.dp(this, 12));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = AtlasTheme.dp(this, AtlasTheme.GAP_DP);
        row.setLayoutParams(lp);

        LinearLayout textCol = new LinearLayout(this);
        textCol.setOrientation(LinearLayout.VERTICAL);
        textCol.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        textCol.addView(AtlasTheme.makeText(this, title, 14, true, p.onSurface));
        TextView sub = AtlasTheme.makeText(this, subtitle, 12, false, p.onSurfaceVariant);
        LinearLayout.LayoutParams sLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        sLp.topMargin = AtlasTheme.dp(this, 2);
        textCol.addView(sub, sLp);
        row.addView(textCol);

        if (granted) {
            TextView badge = AtlasTheme.makeChip(this, "已开启", p.successContainer, p.onSuccessContainer);
            LinearLayout.LayoutParams bLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            bLp.leftMargin = AtlasTheme.dp(this, 8);
            row.addView(badge, bLp);
        } else {
            TextView btn = AtlasTheme.makeButton(this, actionLabel, AtlasTheme.ButtonStyle.TONAL, onAction);
            LinearLayout.LayoutParams bLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            bLp.leftMargin = AtlasTheme.dp(this, 8);
            row.addView(btn, bLp);
        }
        return row;
    }

    private void refreshLiveStatusSection() {
        liveStatusSection.removeAllViews();
        AtlasTheme.Palette p = AtlasTheme.colors(this);

        LinearLayout card = AtlasTheme.makeCard(this);

        // Capsule toggle row
        LinearLayout switchRow = new LinearLayout(this);
        switchRow.setOrientation(LinearLayout.HORIZONTAL);
        switchRow.setGravity(Gravity.CENTER_VERTICAL);

        LinearLayout labelCol = new LinearLayout(this);
        labelCol.setOrientation(LinearLayout.VERTICAL);
        labelCol.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        labelCol.addView(AtlasTheme.makeText(this, "显示悬浮采集胶囊", 15, true, p.onSurface));
        labelCol.addView(AtlasTheme.makeText(this, "切换到任意 APP 后点击胶囊即可快速标注", 12, false, p.onSurfaceVariant));
        switchRow.addView(labelCol);

        Switch capsuleSwitch = AtlasTheme.makeSwitch(this);
        capsuleSwitch.setChecked(AtlasAccessibilityService.isCapsuleUserEnabled(this));
        capsuleSwitch.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            @Override
            public void onCheckedChanged(CompoundButton buttonView, boolean isChecked) {
                AtlasAccessibilityService.setCapsuleUserEnabled(MainActivity.this, isChecked);
                if (isChecked && !PermissionHelper.canDrawOverlays(MainActivity.this)) {
                    Toast.makeText(MainActivity.this, "请先授予悬浮窗权限", Toast.LENGTH_SHORT).show();
                } else if (isChecked && !PermissionHelper.isAccessibilityServiceEnabled(MainActivity.this)) {
                    Toast.makeText(MainActivity.this, "请先开启无障碍服务", Toast.LENGTH_SHORT).show();
                }
            }
        });
        switchRow.addView(capsuleSwitch);
        card.addView(switchRow);

        // Current captured snapshot preview
        ForegroundSnapshot snap = AtlasAccessibilityService.getLatestSnapshot();
        LinearLayout snapBox = AtlasTheme.makeSubCard(this);
        if (snap != null && snap.isValid()) {
            snapBox.addView(AtlasTheme.makeText(
                    this,
                    "最近捕获：" + snap.appName + " (" + snap.shortCapsuleLabel() + ")",
                    13, true, p.primary));
            TextView compTv = AtlasTheme.makeText(this, snap.component, 12, false, p.onSurfaceVariant);
            compTv.setTypeface(AtlasTheme.fontMono());
            snapBox.addView(compTv);
            snapBox.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    Intent i = new Intent(MainActivity.this, CaptureSheetActivity.class);
                    i.putExtra(CaptureSheetActivity.EXTRA_PACKAGE, snap.packageName);
                    i.putExtra(CaptureSheetActivity.EXTRA_ACTIVITY, snap.activity);
                    i.putExtra(CaptureSheetActivity.EXTRA_COMPONENT, snap.component);
                    i.putExtra(CaptureSheetActivity.EXTRA_APP_NAME, snap.appName);
                    startActivity(i);
                }
            });
        } else {
            snapBox.addView(AtlasTheme.makeText(
                    this,
                    "最近捕获：暂无（授权后切换到设置、微信等 APP 即自动显示）",
                    12.5f, false, p.onSurfaceVariant));
        }
        card.addView(snapBox);
        liveStatusSection.addView(card);
    }

    private void refreshEntriesList() {
        entriesContainer.removeAllViews();
        AtlasTheme.Palette p = AtlasTheme.colors(this);

        EntryStore store = EntryStore.get(this);
        int totalCount = store.countAll();
        int pkgCount = store.countDistinctPackages();
        List<CollectedEntry> entries = store.queryAll(currentQuery);

        statsText.setText(totalCount + " 条 · " + pkgCount + " 个应用");
        exportAllBtn.setAlpha(totalCount > 0 ? 1f : 0.45f);

        if (entries.isEmpty()) {
            LinearLayout emptyCard = AtlasTheme.makeCard(this);
            String msg = totalCount == 0
                    ? "尚未采集任何条目。\n开启权限后切换到任意 APP，点击悬浮胶囊即可开始采集。"
                    : "没有匹配「" + currentQuery + "」的采集条目。";
            TextView tv = AtlasTheme.makeText(this, msg, 13.5f, false, p.onSurfaceVariant);
            tv.setGravity(Gravity.CENTER);
            tv.setPadding(0, AtlasTheme.dp(this, 16), 0, AtlasTheme.dp(this, 16));
            emptyCard.addView(tv);
            entriesContainer.addView(emptyCard);
            return;
        }

        for (final CollectedEntry item : entries) {
            entriesContainer.addView(buildEntryCard(item));
        }
    }

    private LinearLayout buildEntryCard(final CollectedEntry item) {
        AtlasTheme.Palette p = AtlasTheme.colors(this);
        LinearLayout card = AtlasTheme.makeCard(this, true);
        card.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                EntryEditorSheet.show(MainActivity.this, item, new EntryEditorSheet.OnSavedListener() {
                    @Override
                    public void onEntryUpdated(CollectedEntry updated) {
                        refreshEntriesList();
                    }
                });
            }
        });

        // Header row: label + type chip + time
        LinearLayout topRow = new LinearLayout(this);
        topRow.setOrientation(LinearLayout.HORIZONTAL);
        topRow.setGravity(Gravity.CENTER_VERTICAL);

        TextView labelTv = AtlasTheme.makeText(this, item.label, 16, true, p.onSurface);
        labelTv.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        labelTv.setSingleLine(true);
        labelTv.setEllipsize(TextUtils.TruncateAt.END);
        topRow.addView(labelTv);

        TextView typeChip = AtlasTheme.makeChip(this, item.type, p.primaryContainer, p.onPrimaryContainer);
        LinearLayout.LayoutParams cLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cLp.leftMargin = AtlasTheme.dp(this, 8);
        topRow.addView(typeChip, cLp);
        card.addView(topRow);

        // App name + timestamp
        TextView appTv = AtlasTheme.makeText(
                this,
                item.appName + "  ·  " + CollectedEntry.formatLocalDisplayTime(item.updatedAt),
                12.5f, false, p.onSurfaceVariant);
        LinearLayout.LayoutParams aLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        aLp.topMargin = AtlasTheme.dp(this, 4);
        card.addView(appTv, aLp);

        // Component (mono)
        TextView compTv = AtlasTheme.makeText(this, item.component, 12, false, p.primary);
        compTv.setTypeface(AtlasTheme.fontMono());
        LinearLayout.LayoutParams compLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        compLp.topMargin = AtlasTheme.dp(this, 4);
        card.addView(compTv, compLp);

        // Optional description
        if (!item.description.isEmpty()) {
            TextView descTv = AtlasTheme.makeText(this, item.description, 13, false, p.onSurface);
            descTv.setMaxLines(2);
            descTv.setEllipsize(TextUtils.TruncateAt.END);
            LinearLayout.LayoutParams dLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            dLp.topMargin = AtlasTheme.dp(this, 6);
            card.addView(descTv, dLp);
        }

        // Optional aliases
        if (!item.aliases.isEmpty()) {
            TextView aliasTv = AtlasTheme.makeText(
                    this,
                    "别名：" + CollectedEntry.joinAliasesForInput(item.aliases),
                    12, false, p.onSurfaceVariant);
            LinearLayout.LayoutParams alLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            alLp.topMargin = AtlasTheme.dp(this, 4);
            card.addView(aliasTv, alLp);
        }

        // Action bar: Edit / Export Single / Delete
        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams actLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        actLp.topMargin = AtlasTheme.dp(this, 8);
        actions.setLayoutParams(actLp);

        actions.addView(AtlasTheme.makeButton(this, "编辑", AtlasTheme.ButtonStyle.TEXT,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        EntryEditorSheet.show(MainActivity.this, item, new EntryEditorSheet.OnSavedListener() {
                            @Override
                            public void onEntryUpdated(CollectedEntry updated) {
                                refreshEntriesList();
                            }
                        });
                    }
                }));

        actions.addView(AtlasTheme.makeButton(this, "导出单条", AtlasTheme.ButtonStyle.TEXT,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        handleExportSingle(item);
                    }
                }));

        actions.addView(AtlasTheme.makeButton(this, "删除", AtlasTheme.ButtonStyle.TEXT_DANGER,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        confirmDelete(item);
                    }
                }));

        card.addView(actions);
        return card;
    }

    private void confirmDelete(final CollectedEntry item) {
        final AtlasTheme.BottomSheet sheet = AtlasTheme.createBottomSheet(
                this,
                "删除采集记录？",
                item.label + "（" + item.component + "）将从本地库移除。",
                false);

        sheet.footer.addView(AtlasTheme.makeButton(this, "取消", AtlasTheme.ButtonStyle.TEXT,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        sheet.dismiss();
                    }
                }));

        TextView delBtn = AtlasTheme.makeButton(this, "确认删除", AtlasTheme.ButtonStyle.TEXT_DANGER,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        EntryStore.get(MainActivity.this).deleteById(item.id);
                        sheet.dismiss();
                        Toast.makeText(MainActivity.this, "已删除：" + item.label, Toast.LENGTH_SHORT).show();
                        refreshEntriesList();
                    }
                });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.leftMargin = AtlasTheme.dp(this, 8);
        sheet.footer.addView(delBtn, lp);
        sheet.show();
    }

    private void handleExportSingle(CollectedEntry item) {
        try {
            ExportManager.ExportResult res = ExportManager.exportSingle(this, item);
            showExportResultSheet(res);
        } catch (Throwable t) {
            Toast.makeText(this, "导出失败：" + t.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void handleExportAll() {
        List<CollectedEntry> all = EntryStore.get(this).queryAll("");
        if (all.isEmpty()) {
            Toast.makeText(this, "本地库为空，请先采集条目", Toast.LENGTH_SHORT).show();
            return;
        }
        try {
            ExportManager.ExportResult res = ExportManager.exportAll(this, all);
            showExportResultSheet(res);
        } catch (Throwable t) {
            Toast.makeText(this, "导出失败：" + t.getMessage(), Toast.LENGTH_LONG).show();
        }
    }

    private void showExportResultSheet(final ExportManager.ExportResult res) {
        AtlasTheme.Palette p = AtlasTheme.colors(this);
        final AtlasTheme.BottomSheet sheet = AtlasTheme.createBottomSheet(
                this,
                "导出成功（" + res.count + " 条）",
                res.savedToDocuments
                        ? "已保存到 " + res.publicDisplayPath
                        : "已导出到应用目录 " + res.publicDisplayPath,
                true);

        LinearLayout pathCard = AtlasTheme.makeSubCard(this);
        pathCard.addView(AtlasTheme.makeText(this, "JSONL 内容预览", 12, true, p.primary));
        TextView preview = AtlasTheme.makeText(this, res.jsonlContent.trim(), 11.5f, false, p.onSurface);
        preview.setTypeface(AtlasTheme.fontMono());
        preview.setMaxLines(10);
        preview.setEllipsize(TextUtils.TruncateAt.END);
        LinearLayout.LayoutParams pLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        pLp.topMargin = AtlasTheme.dp(this, 6);
        pathCard.addView(preview, pLp);
        sheet.body.addView(pathCard);

        sheet.footer.addView(AtlasTheme.makeButton(this, "复制内容", AtlasTheme.ButtonStyle.TEXT,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        AtlasTheme.copyToClipboard(MainActivity.this, "JSONL 内容", res.jsonlContent);
                    }
                }));

        TextView closeBtn = AtlasTheme.makeButton(this, "完成", AtlasTheme.ButtonStyle.OUTLINED,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        sheet.dismiss();
                    }
                });
        LinearLayout.LayoutParams cLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cLp.leftMargin = AtlasTheme.dp(this, 6);
        sheet.footer.addView(closeBtn, cLp);

        TextView shareBtn = AtlasTheme.makeButton(this, "分享（微信/邮件）", AtlasTheme.ButtonStyle.FILLED,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        try {
                            startActivity(ExportManager.buildShareIntent(res));
                        } catch (Throwable t) {
                            Toast.makeText(MainActivity.this, "无法打开分享：" + t.getMessage(), Toast.LENGTH_SHORT).show();
                        }
                    }
                });
        LinearLayout.LayoutParams sLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        sLp.leftMargin = AtlasTheme.dp(this, 6);
        sheet.footer.addView(shareBtn, sLp);

        sheet.show();
    }
}
