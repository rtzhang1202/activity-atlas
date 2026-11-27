package io.github.rtzhang.atlascollector.ui;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import io.github.rtzhang.atlascollector.data.EntryStore;
import io.github.rtzhang.atlascollector.model.CollectedEntry;

import java.util.List;

/**
 * Reusable M3 modal bottom sheet for editing an existing {@link CollectedEntry}
 * inside MainActivity's local library.
 */
public final class EntryEditorSheet {

    public interface OnSavedListener {
        void onEntryUpdated(CollectedEntry updated);
    }

    private EntryEditorSheet() {
    }

    public static void show(final Context ctx,
                            final CollectedEntry entry,
                            final OnSavedListener listener) {
        final AtlasTheme.BottomSheet sheet = AtlasTheme.createBottomSheet(
                ctx,
                "编辑采集记录",
                entry.appName + " · " + entry.component,
                true);
        AtlasTheme.Palette p = AtlasTheme.colors(ctx);

        // Read-only info strip (tap to copy component)
        LinearLayout metaCard = AtlasTheme.makeSubCard(ctx);
        TextView pkgTv = AtlasTheme.makeText(ctx, "包名：" + entry.packageName, 12, false, p.onSurfaceVariant);
        pkgTv.setTypeface(AtlasTheme.fontMono());
        TextView compTv = AtlasTheme.makeText(ctx, "组件：" + entry.component, 12, false, p.onSurface);
        compTv.setTypeface(AtlasTheme.fontMono());
        metaCard.addView(pkgTv);
        metaCard.addView(compTv);
        metaCard.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                AtlasTheme.copyToClipboard(ctx, "组件名", entry.component);
            }
        });
        sheet.body.addView(metaCard);

        final EditText labelInput = AtlasTheme.makeInput(ctx, "功能名 *（必填）", entry.label, false);
        final EditText descInput = AtlasTheme.makeInput(ctx, "功能描述（可选）", entry.description, true);
        final EditText aliasesInput = AtlasTheme.makeInput(
                ctx, "别名（逗号分隔）", CollectedEntry.joinAliasesForInput(entry.aliases), false);

        final String[] chosenType = new String[]{entry.type};
        final EditText deepLinkInput = AtlasTheme.makeInput(ctx, "DeepLink URI（可选）", entry.deepLink, false);
        deepLinkInput.setVisibility(CollectedEntry.TYPE_DEEPLINK.equals(chosenType[0]) ? View.VISIBLE : View.GONE);

        final LinearLayout[] typeDropdownHolder = new LinearLayout[1];
        typeDropdownHolder[0] = AtlasTheme.makeDropdownField(
                ctx,
                "条目类型",
                CollectedEntry.displayLabelForType(chosenType[0]),
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        AtlasTheme.showOptionSheet(
                                ctx,
                                "选择条目类型",
                                null,
                                CollectedEntry.TYPE_DISPLAY_LABELS,
                                CollectedEntry.typeIndex(chosenType[0]),
                                new AtlasTheme.OnOptionPicked() {
                                    @Override
                                    public void onPicked(int index) {
                                        chosenType[0] = CollectedEntry.TYPE_VALUES[index];
                                        AtlasTheme.setDropdownValue(
                                                typeDropdownHolder[0],
                                                CollectedEntry.TYPE_DISPLAY_LABELS[index]);
                                        deepLinkInput.setVisibility(
                                                CollectedEntry.TYPE_DEEPLINK.equals(chosenType[0])
                                                        ? View.VISIBLE : View.GONE);
                                    }
                                });
                    }
                });

        sheet.body.addView(labelInput);
        sheet.body.addView(descInput);
        sheet.body.addView(aliasesInput);
        sheet.body.addView(typeDropdownHolder[0]);
        sheet.body.addView(deepLinkInput);

        sheet.footer.addView(AtlasTheme.makeButton(ctx, "取消", AtlasTheme.ButtonStyle.TEXT,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        sheet.dismiss();
                    }
                }));

        TextView saveBtn = AtlasTheme.makeButton(ctx, "保存修改", AtlasTheme.ButtonStyle.FILLED,
                new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        String newLabel = labelInput.getText().toString().trim();
                        if (newLabel.isEmpty()) {
                            labelInput.setError("请输入功能名");
                            Toast.makeText(ctx, "功能名为必填项", Toast.LENGTH_SHORT).show();
                            return;
                        }
                        List<String> newAliases = CollectedEntry.parseAliasesInput(
                                aliasesInput.getText().toString());
                        String newDl = CollectedEntry.TYPE_DEEPLINK.equals(chosenType[0])
                                ? deepLinkInput.getText().toString().trim()
                                : "";
                        CollectedEntry updated = new CollectedEntry(
                                entry.id,
                                entry.packageName,
                                entry.activity,
                                entry.appName,
                                newLabel,
                                descInput.getText().toString().trim(),
                                newAliases,
                                chosenType[0],
                                newDl,
                                CollectedEntry.SOURCE_USER,
                                CollectedEntry.COLLECTOR_VERSION,
                                CollectedEntry.nowIsoUtc(),
                                entry.createdAt
                        );
                        CollectedEntry saved = EntryStore.get(ctx).updateById(entry.id, updated);
                        sheet.dismiss();
                        Toast.makeText(ctx, "已更新：" + newLabel, Toast.LENGTH_SHORT).show();
                        if (listener != null) {
                            listener.onEntryUpdated(saved);
                        }
                    }
                });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.leftMargin = AtlasTheme.dp(ctx, 8);
        sheet.footer.addView(saveBtn, lp);

        sheet.show();
    }
}
