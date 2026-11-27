package io.github.rtzhang.atlascollector.ui;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import io.github.rtzhang.atlascollector.data.EntryStore;
import io.github.rtzhang.atlascollector.model.CollectedEntry;
import io.github.rtzhang.atlascollector.model.ForegroundSnapshot;
import io.github.rtzhang.atlascollector.service.AtlasAccessibilityService;

import java.util.List;

/**
 * Translucent M3 bottom-sheet Activity launched directly when the user taps the
 * floating capture capsule over any target app.
 *
 * Sections:
 * 1. Auto-filled read-only metadata card (App Name / Package / Activity Component) — tap any row to copy.
 * 2. User input form (Feature Label* required / Description / Comma-separated Aliases / Type dropdown).
 * 3. Save action: persists to SQLite, displays Toast, and triggers capsule flash feedback.
 */
public final class CaptureSheetActivity extends Activity {

    public static final String EXTRA_PACKAGE = "extra_package";
    public static final String EXTRA_ACTIVITY = "extra_activity";
    public static final String EXTRA_COMPONENT = "extra_component";
    public static final String EXTRA_APP_NAME = "extra_app_name";

    private String targetPackage = "";
    private String targetActivity = "";
    private String targetComponent = "";
    private String targetAppName = "";

    private EditText labelInput;
    private EditText descInput;
    private EditText aliasesInput;
    private EditText deepLinkInput;
    private LinearLayout typeDropdown;
    private String selectedType = CollectedEntry.TYPE_ACTIVITY;
    private boolean savedThisSession = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        AtlasTheme.Palette p = AtlasTheme.colors(this);
        AtlasAccessibilityService.notifyCaptureSheetVisibility(true);

        resolveTargetFromIntent(getIntent());
        buildUi();
        AtlasTheme.applyEdgeToEdge(getWindow(), p.isDark);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        resolveTargetFromIntent(intent);
        buildUi();
    }

    @Override
    protected void onDestroy() {
        if (!savedThisSession) {
            AtlasAccessibilityService.notifyCaptureSheetVisibility(false);
        }
        super.onDestroy();
    }

    @Override
    public void finish() {
        super.finish();
        overridePendingTransition(0, 0);
    }

    private void resolveTargetFromIntent(Intent intent) {
        String pkg = intent != null ? intent.getStringExtra(EXTRA_PACKAGE) : null;
        String act = intent != null ? intent.getStringExtra(EXTRA_ACTIVITY) : null;
        String app = intent != null ? intent.getStringExtra(EXTRA_APP_NAME) : null;

        if ((pkg == null || pkg.trim().isEmpty()) && AtlasAccessibilityService.getLatestSnapshot() != null) {
            ForegroundSnapshot snap = AtlasAccessibilityService.getLatestSnapshot();
            pkg = snap.packageName;
            act = snap.activity;
            app = snap.appName;
        }

        targetPackage = pkg == null ? "" : pkg.trim();
        targetActivity = CollectedEntry.normalizeActivity(targetPackage, act);
        targetComponent = CollectedEntry.canonicalComponent(targetPackage, targetActivity);
        targetAppName = (app == null || app.trim().isEmpty()) ? targetPackage : app.trim();
    }

    private void buildUi() {
        final AtlasTheme.Palette p = AtlasTheme.colors(this);
        CollectedEntry existing = targetComponent.isEmpty()
                ? null
                : EntryStore.get(this).findByComponent(targetComponent);

        selectedType = existing != null ? existing.type : CollectedEntry.TYPE_ACTIVITY;

        // Full-screen translucent scrim
        FrameLayout scrim = new FrameLayout(this);
        scrim.setBackgroundColor(Color.argb(136, 0, 0, 0));
        scrim.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                finish();
            }
        });

        // Bottom-docked M3 Sheet (28dp top corners)
        final LinearLayout sheet = new LinearLayout(this);
        sheet.setOrientation(LinearLayout.VERTICAL);
        sheet.setClickable(true);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(p.surfaceContainer);
        float r = AtlasTheme.dp(this, AtlasTheme.RADIUS_PILL);
        bg.setCornerRadii(new float[]{r, r, r, r, 0, 0, 0, 0});
        sheet.setBackground(bg);

        final int ph = AtlasTheme.dp(this, 20);
        final int pt = AtlasTheme.dp(this, 12);
        final int pbBase = AtlasTheme.dp(this, 20);
        sheet.setPadding(ph, pt, ph, pbBase);

        scrim.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
            @Override
            public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                int bottom = insets.getSystemWindowInsetBottom();
                sheet.setPadding(ph, pt, ph, Math.max(pbBase, bottom + AtlasTheme.dp(CaptureSheetActivity.this, 12)));
                return insets;
            }
        });

        // Drag handle pill
        View handle = new View(this);
        handle.setBackground(AtlasTheme.roundedShape(this, p.outlineVariant, 0, 0, AtlasTheme.RADIUS_PILL));
        LinearLayout.LayoutParams hLp = new LinearLayout.LayoutParams(
                AtlasTheme.dp(this, 36), AtlasTheme.dp(this, 4));
        hLp.gravity = Gravity.CENTER_HORIZONTAL;
        hLp.bottomMargin = AtlasTheme.dp(this, 12);
        sheet.addView(handle, hLp);

        // Header row: title + status badge
        LinearLayout headerRow = new LinearLayout(this);
        headerRow.setOrientation(LinearLayout.HORIZONTAL);
        headerRow.setGravity(Gravity.CENTER_VERTICAL);
        TextView titleTv = AtlasTheme.makeText(this, "采集当前页面", 20, true, p.onSurface);
        titleTv.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        headerRow.addView(titleTv);
        if (existing != null) {
            headerRow.addView(AtlasTheme.makeChip(this, "已有记录 · 更新", p.primaryContainer, p.onPrimaryContainer));
        } else {
            headerRow.addView(AtlasTheme.makeChip(this, "非 ROOT 实时", p.successContainer, p.onSuccessContainer));
        }
        sheet.addView(headerRow);

        // Scrollable form body
        int maxBodyH = (int) (getResources().getDisplayMetrics().heightPixels * 0.62f);
        AtlasTheme.MaxHeightScrollView sv = new AtlasTheme.MaxHeightScrollView(this, maxBodyH);
        LinearLayout body = new LinearLayout(this);
        body.setOrientation(LinearLayout.VERTICAL);
        sv.addView(body, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        LinearLayout.LayoutParams svLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        svLp.topMargin = AtlasTheme.dp(this, 10);
        sheet.addView(sv, svLp);

        // ---- 1. Auto-filled read-only card (tap any row to copy) ----
        LinearLayout autoCard = AtlasTheme.makeSubCard(this);
        LinearLayout autoHeader = new LinearLayout(this);
        autoHeader.setOrientation(LinearLayout.HORIZONTAL);
        autoHeader.setGravity(Gravity.CENTER_VERTICAL);
        TextView autoTitle = AtlasTheme.makeText(this, "自动识别信息（点击可复制）", 12, true, p.primary);
        autoTitle.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        autoHeader.addView(autoTitle);

        if (!targetComponent.isEmpty()) {
            TextView copyAll = AtlasTheme.makeChip(this, "复制组件", p.primaryContainer, p.onPrimaryContainer);
            copyAll.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    AtlasTheme.copyToClipboard(CaptureSheetActivity.this, "组件名", targetComponent);
                }
            });
            autoHeader.addView(copyAll);
        }
        autoCard.addView(autoHeader);

        if (targetComponent.isEmpty()) {
            TextView warn = AtlasTheme.makeText(
                    this,
                    "暂未捕获到外部前台活动。请先切换到目标 APP 页面再点击悬浮胶囊。",
                    13, false, p.error);
            LinearLayout.LayoutParams wLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            wLp.topMargin = AtlasTheme.dp(this, 8);
            autoCard.addView(warn, wLp);
        } else {
            autoCard.addView(makeReadonlyRow("所属应用", targetAppName, false));
            autoCard.addView(makeReadonlyRow("应用包名", targetPackage, true));
            autoCard.addView(makeReadonlyRow("Activity 完整组件", targetComponent, true));
        }
        body.addView(autoCard);

        // ---- 2. User input section ----
        body.addView(AtlasTheme.makeSectionHeader(this, "页面功能标注"));

        labelInput = AtlasTheme.makeInput(
                this,
                "功能名 *（必填，例如：扫一扫、Wi-Fi 设置）",
                existing != null ? existing.label : "",
                false);
        labelInput.setContentDescription("功能名输入框");
        body.addView(labelInput);

        descInput = AtlasTheme.makeInput(
                this,
                "功能描述（可选，例如：直接拉起相机扫码或查看某功能页）",
                existing != null ? existing.description : "",
                true);
        descInput.setContentDescription("功能描述输入框");
        body.addView(descInput);

        aliasesInput = AtlasTheme.makeInput(
                this,
                "别名（逗号分隔，例如：扫码, 二维码, sys）",
                existing != null ? CollectedEntry.joinAliasesForInput(existing.aliases) : "",
                false);
        aliasesInput.setContentDescription("别名输入框");
        body.addView(aliasesInput);

        typeDropdown = AtlasTheme.makeDropdownField(
                this,
                "条目类型（activity / deeplink / 入口）",
                CollectedEntry.displayLabelForType(selectedType),
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        AtlasTheme.showOptionSheet(
                                CaptureSheetActivity.this,
                                "选择条目类型",
                                "导出时写入 JSONL 的 type 字段，导入 ActivityAtlas 时自动映射",
                                CollectedEntry.TYPE_DISPLAY_LABELS,
                                CollectedEntry.typeIndex(selectedType),
                                new AtlasTheme.OnOptionPicked() {
                                    @Override
                                    public void onPicked(int index) {
                                        selectedType = CollectedEntry.TYPE_VALUES[index];
                                        AtlasTheme.setDropdownValue(
                                                typeDropdown,
                                                CollectedEntry.TYPE_DISPLAY_LABELS[index]);
                                        updateDeepLinkVisibility();
                                    }
                                });
                    }
                });
        body.addView(typeDropdown);

        deepLinkInput = AtlasTheme.makeInput(
                this,
                "DeepLink URI（可选，例如：alipays://platformapi/startapp?appId=10000007）",
                existing != null ? existing.deepLink : "",
                false);
        deepLinkInput.setContentDescription("深链输入框");
        body.addView(deepLinkInput);
        updateDeepLinkVisibility();

        // ---- 3. Footer buttons ----
        LinearLayout footer = new LinearLayout(this);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams fLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        fLp.topMargin = AtlasTheme.dp(this, 14);
        footer.setLayoutParams(fLp);

        TextView cancelBtn = AtlasTheme.makeButton(this, "取消", AtlasTheme.ButtonStyle.TEXT,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        finish();
                    }
                });
        footer.addView(cancelBtn);

        TextView saveBtn = AtlasTheme.makeButton(this, "保存采集", AtlasTheme.ButtonStyle.FILLED,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        handleSave();
                    }
                });
        LinearLayout.LayoutParams sLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        sLp.leftMargin = AtlasTheme.dp(this, 8);
        footer.addView(saveBtn, sLp);

        sheet.addView(footer);

        scrim.addView(sheet, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM));
        setContentView(scrim);
    }

    private LinearLayout makeReadonlyRow(final String key, final String value, boolean monospace) {
        AtlasTheme.Palette p = AtlasTheme.colors(this);
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.VERTICAL);
        row.setBackground(AtlasTheme.rippleSurface(
                this, Color.TRANSPARENT, 0, 0, 14, p.onSurface));
        row.setPadding(AtlasTheme.dp(this, 4), AtlasTheme.dp(this, 6),
                AtlasTheme.dp(this, 4), AtlasTheme.dp(this, 6));
        row.setClickable(true);
        row.setFocusable(true);
        row.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                AtlasTheme.copyToClipboard(CaptureSheetActivity.this, key, value);
            }
        });

        row.addView(AtlasTheme.makeText(this, key, 11, false, p.onSurfaceVariant));
        TextView valTv = AtlasTheme.makeText(this, value, monospace ? 12.5f : 14f, !monospace, p.onSurface);
        if (monospace) {
            valTv.setTypeface(AtlasTheme.fontMono());
        }
        valTv.setTextIsSelectable(true);
        row.addView(valTv);
        return row;
    }

    private void updateDeepLinkVisibility() {
        if (deepLinkInput != null) {
            boolean show = CollectedEntry.TYPE_DEEPLINK.equals(selectedType);
            deepLinkInput.setVisibility(show ? View.VISIBLE : View.GONE);
        }
    }

    private void handleSave() {
        if (targetPackage.isEmpty() || targetActivity.isEmpty()) {
            Toast.makeText(this, "未检测到目标活动，请先切换至目标 APP 页面", Toast.LENGTH_SHORT).show();
            return;
        }
        String label = labelInput.getText().toString().trim();
        if (label.isEmpty()) {
            labelInput.setError("请输入功能名");
            labelInput.requestFocus();
            Toast.makeText(this, "功能名为必填项", Toast.LENGTH_SHORT).show();
            return;
        }
        String desc = descInput.getText().toString().trim();
        List<String> aliases = CollectedEntry.parseAliasesInput(aliasesInput.getText().toString());
        String deepLink = CollectedEntry.TYPE_DEEPLINK.equals(selectedType)
                ? deepLinkInput.getText().toString().trim()
                : "";

        CollectedEntry entry = new CollectedEntry(
                0L,
                targetPackage,
                targetActivity,
                targetAppName,
                label,
                desc,
                aliases,
                selectedType,
                deepLink,
                CollectedEntry.SOURCE_USER,
                CollectedEntry.COLLECTOR_VERSION,
                CollectedEntry.nowIsoUtc(),
                ""
        );

        EntryStore.get(this).upsert(entry);
        savedThisSession = true;
        Toast.makeText(getApplicationContext(), "已保存：" + label, Toast.LENGTH_SHORT).show();
        AtlasAccessibilityService.notifyEntrySaved(label);
        finish();
    }
}
