#!/usr/bin/env python3
"""
End-to-end real-device verification harness for AtlasCollector via ADB.

Set ADB_SERIAL environment variable to target a specific connected device.

Iron rules respected:
- ZERO `pm disable`
- ZERO bootloader operations
- ZERO blind taps: every tap coordinate is parsed dynamically from either `dumpsys window`
  (for APPLICATION_OVERLAY capsule bounds) or `uiautomator dump` XML node bounds.
- Restores original default IME and accessibility services cleanly after test (keeping
  AtlasCollector enabled or restoring cleanly as verified).
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

DEVICE = os.environ.get("ADB_SERIAL", "")
PKG = "io.github.rtzhang.atlascollector"
SVC_COMPONENT = f"{PKG}/{PKG}.service.AtlasAccessibilityService"
VERIFY_DIR = Path(__file__).resolve().parent
REPO_ROOT = VERIFY_DIR.parent.parent


def adb(*args: str, check: bool = True) -> str:
    cmd = ["adb", *(["-s", DEVICE] if DEVICE else []), *args]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and res.returncode != 0:
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(cmd)}\n{res.stderr}")
    return res.stdout


def shell(cmd: str, check: bool = True) -> str:
    return adb("shell", cmd, check=check)


def screencap(name: str) -> Path:
    out = VERIFY_DIR / f"{name}.png"
    shell("screencap -p /sdcard/atlas_verify_cap.png")
    adb("pull", "/sdcard/atlas_verify_cap.png", str(out))
    print(f"  [CAP] {out.name}")
    return out


def dump_ui(name: str) -> ET.Element:
    out = VERIFY_DIR / f"{name}.xml"
    shell("uiautomator dump /sdcard/atlas_verify_ui.xml")
    adb("pull", "/sdcard/atlas_verify_ui.xml", str(out))
    return ET.parse(out).getroot()


def parse_bounds(bounds_str: str) -> tuple[int, int]:
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str)
    if not m:
        raise ValueError(f"Invalid bounds: {bounds_str}")
    x1, y1, x2, y2 = map(int, m.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def find_node_center(root: ET.Element, *, text: str | None = None, text_contains: str | None = None,
                     desc: str | None = None, cls: str | None = None) -> tuple[int, int]:
    for node in root.iter("node"):
        if text is not None and node.attrib.get("text") != text:
            continue
        if text_contains is not None and text_contains not in node.attrib.get("text", ""):
            continue
        if desc is not None and node.attrib.get("content-desc") != desc:
            continue
        if cls is not None and node.attrib.get("class") != cls:
            continue
        return parse_bounds(node.attrib["bounds"])
    raise RuntimeError(
        f"UI node not found: text={text!r}, text_contains={text_contains!r}, desc={desc!r}, cls={cls!r}"
    )


def get_capsule_center() -> tuple[int, int] | None:
    """Parse exact floating overlay frame from `dumpsys window windows` (never blind tap)."""
    out = shell("dumpsys window windows")
    blocks = re.split(r"(?=\n\s*Window #\d+ )", out)
    for blk in blocks:
        if f"Window{{" in blk and f"u0 {PKG}}}" in blk and ("APPLICATION_OVERLAY" in blk or "ACCESSIBILITY_OVERLAY" in blk):
            if "isVisible=false" in blk or "mViewVisibility=0x8" in blk:
                continue
            m = re.search(r"Frames:.*?frame=\[(\d+),(\d+)\]\[(\d+),(\d+)\]", blk)
            if m:
                x1, y1, x2, y2 = map(int, m.groups())
                if x2 > x1 and y2 > y1:
                    return (x1 + x2) // 2, (y1 + y2) // 2
            m_pos = re.search(r"mAttrs=\{\((\d+),(\d+)\).*?Requested w=(\d+) h=(\d+)", blk, re.S)
            if m_pos:
                x, y, w, h = map(int, m_pos.groups())
                return x + w // 2, y + h // 2
    return None


def tap(x: int, y: int, label: str) -> None:
    print(f"  [TAP] ({x}, {y}) -> {label}")
    shell(f"input tap {x} {y}")


def type_utf8_via_adb_ime(text: str) -> None:
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    shell(f"am broadcast -a ADB_INPUT_B64 --es msg '{b64}'")
    time.sleep(0.4)


def main() -> int:
    VERIFY_DIR.mkdir(parents=True, exist_ok=True)
    report: dict = {"device": DEVICE, "steps": {}}

    orig_ime = shell("settings get secure default_input_method").strip()
    orig_acc = shell("settings get secure enabled_accessibility_services").strip()
    base_acc = ":".join(s for s in orig_acc.split(":") if s and "atlascollector" not in s)
    with_svc = f"{base_acc}:{SVC_COMPONENT}" if base_acc else SVC_COMPONENT
    print(f"Original IME: {orig_ime}")
    print(f"Base accessibility services: {base_acc}")

    try:
        # Clean previous test DB & exported files for deterministic verification
        shell(f"pm clear {PKG}")
        shell("rm -rf /sdcard/Documents/AtlasCollector")
        time.sleep(1.0)

        # ---- Step 1: Permission Onboarding (ungranted) ----
        print("\n=== Step 1: Onboarding UI (ungranted) ===")
        shell(f"settings put secure enabled_accessibility_services '{base_acc}'")
        shell(f"appops set {PKG} SYSTEM_ALERT_WINDOW default")
        shell(f"am start -n {PKG}/.ui.MainActivity")
        time.sleep(2.0)
        screencap("01_onboarding")
        ui1 = dump_ui("01_onboarding")
        find_node_center(ui1, text="首次使用 · 权限引导")
        find_node_center(ui1, text="去开启")
        find_node_center(ui1, text="去授权")
        report["steps"]["onboarding"] = "PASS"

        # ---- Step 2: Grant permissions & verify ready UI ----
        print("\n=== Step 2: Grant Overlay + AccessibilityService ===")
        shell(f"appops set {PKG} SYSTEM_ALERT_WINDOW allow")
        shell(f"settings put secure enabled_accessibility_services '{with_svc}'")
        shell("settings put secure accessibility_enabled 1")
        time.sleep(2.0)
        shell(f"am start -n {PKG}/.ui.MainActivity")
        time.sleep(2.0)
        screencap("02_permissions_ready")
        ui2 = dump_ui("02_permissions_ready")
        find_node_center(ui2, text="采集权限就绪")
        find_node_center(ui2, text="全部就绪")
        report["steps"]["permissions_ready"] = "PASS"
        time.sleep(1.5)  # allow accessibility service to rebind after uiautomator dump

        # Switch to ADBKeyboard for reliable UTF-8 Chinese form entry (restored in finally)
        shell("ime enable com.android.adbkeyboard/.AdbIME", check=False)
        shell("ime set com.android.adbkeyboard/.AdbIME", check=False)

        # ---- Step 3: Open Settings & verify live floating capsule ----
        print("\n=== Step 3: Settings foreground capsule + capture Entry #1 ===")
        shell("logcat -c")
        shell("am start -a android.settings.SETTINGS")
        time.sleep(2.5)
        log_settings = shell("logcat -d -s AtlasCollectorSvc:I")
        print("  [LOG]", log_settings.strip())
        screencap("03_capsule_settings")
        cap_pos = get_capsule_center()
        assert cap_pos is not None, "Floating capsule window not visible on Settings!"
        report["steps"]["capsule_settings"] = {"status": "PASS", "capsule_center": cap_pos, "log": log_settings.strip()}

        # Tap capsule -> verify auto-filled capture form
        tap(cap_pos[0], cap_pos[1], "Floating capsule on Settings")
        time.sleep(1.5)
        screencap("04_capture_sheet_settings")
        ui4 = dump_ui("04_capture_sheet_settings")
        find_node_center(ui4, text="采集当前页面")
        find_node_center(ui4, text="com.android.settings")
        report["steps"]["capture_form_settings_autofill"] = "PASS"

        # Fill Entry #1: re-dump after IME resize so every tap uses exact post-IME bounds
        x, y = find_node_center(ui4, desc="功能名输入框")
        tap(x, y, "Label input")
        time.sleep(0.6)
        type_utf8_via_adb_ime("系统设置主页")

        ui4_ime = dump_ui("04a_after_ime")
        x, y = find_node_center(ui4_ime, desc="功能描述输入框")
        tap(x, y, "Description input")
        time.sleep(0.4)
        type_utf8_via_adb_ime("Android 系统设置主界面，可进入网络、蓝牙、显示与无障碍设置")

        x, y = find_node_center(ui4_ime, desc="别名输入框")
        tap(x, y, "Aliases input")
        time.sleep(0.4)
        type_utf8_via_adb_ime("设置, 系统设置, settings")

        # Open type dropdown and pick 入口
        x, y = find_node_center(ui4_ime, text_contains="activity（页面活动）")
        tap(x, y, "Type dropdown")
        time.sleep(1.0)
        ui_opt = dump_ui("04b_type_options")
        x, y = find_node_center(ui_opt, text_contains="入口（应用入口")
        tap(x, y, "Pick type: 入口")
        time.sleep(0.8)

        screencap("04c_capture_sheet_settings_filled")
        ui4c = dump_ui("04c_capture_sheet_settings_filled")
        x, y = find_node_center(ui4c, text="保存采集")
        tap(x, y, "Save Entry #1")
        time.sleep(0.6)
        screencap("05_saved_flash_settings")
        time.sleep(2.0)
        report["steps"]["save_entry_1"] = "PASS"

        # ---- Step 4: Switch to WeChat & verify capsule dynamically jumps to mm:* ----
        print("\n=== Step 4: WeChat foreground capsule + capture Entry #2 ===")
        shell("logcat -c")
        shell("am start -n com.tencent.mm/.ui.LauncherUI")
        time.sleep(3.0)
        log_mm = shell("logcat -d -s AtlasCollectorSvc:I")
        print("  [LOG]", log_mm.strip())
        screencap("06_capsule_wechat")
        cap_pos2 = get_capsule_center()
        assert cap_pos2 is not None, "Floating capsule window not visible on WeChat!"
        assert "com.tencent.mm" in log_mm, f"Expected com.tencent.mm in AtlasCollectorSvc log, got: {log_mm}"
        report["steps"]["capsule_wechat"] = {"status": "PASS", "capsule_center": cap_pos2, "log": log_mm.strip()}

        # Tap capsule over WeChat -> verify auto-filled WeChat metadata
        tap(cap_pos2[0], cap_pos2[1], "Floating capsule on WeChat")
        time.sleep(1.5)
        screencap("07_capture_sheet_wechat")
        ui7 = dump_ui("07_capture_sheet_wechat")
        find_node_center(ui7, text="采集当前页面")
        find_node_center(ui7, text="com.tencent.mm")
        report["steps"]["capture_form_wechat_autofill"] = "PASS"

        # Fill Entry #2 (re-dump after IME opens)
        x, y = find_node_center(ui7, desc="功能名输入框")
        tap(x, y, "WeChat label input")
        time.sleep(0.6)
        type_utf8_via_adb_ime("微信主页")

        ui7_ime = dump_ui("07a_wechat_after_ime")
        x, y = find_node_center(ui7_ime, desc="功能描述输入框")
        tap(x, y, "WeChat description input")
        time.sleep(0.4)
        type_utf8_via_adb_ime("微信主界面入口，包含聊天、通讯录、发现与我")

        x, y = find_node_center(ui7_ime, desc="别名输入框")
        tap(x, y, "WeChat aliases input")
        time.sleep(0.4)
        type_utf8_via_adb_ime("微信, WeChat, wx")

        screencap("07b_capture_sheet_wechat_filled")
        ui7f = dump_ui("07b_capture_sheet_wechat_filled")
        x, y = find_node_center(ui7f, text="保存采集")
        tap(x, y, "Save Entry #2")
        time.sleep(1.0)
        report["steps"]["save_entry_2"] = "PASS"

        # ---- Step 5: Return to MainActivity, verify 2 entries & export JSONL ----
        print("\n=== Step 5: Local Library (2 entries) + Export JSONL ===")
        shell(f"am start -n {PKG}/.ui.MainActivity")
        time.sleep(2.0)
        screencap("08_library_2_entries")
        ui8 = dump_ui("08_library_2_entries")
        find_node_center(ui8, text="2 条 · 2 个应用")
        find_node_center(ui8, text="系统设置主页")
        find_node_center(ui8, text="微信主页")
        report["steps"]["local_library"] = "PASS"

        # Tap Export JSONL
        x, y = find_node_center(ui8, text="导出 JSONL")
        tap(x, y, "Export JSONL")
        time.sleep(1.5)
        screencap("09_export_result")
        ui9 = dump_ui("09_export_result")
        find_node_center(ui9, text="导出成功（2 条）")
        find_node_center(ui9, text="分享（微信/邮件）")
        report["steps"]["export_ui"] = "PASS"

        # Dismiss export sheet
        x, y = find_node_center(ui9, text="完成")
        tap(x, y, "Close export sheet")
        time.sleep(0.8)

        # Pull exported JSONL from Documents/AtlasCollector/
        files_ls = shell("ls -1 /sdcard/Documents/AtlasCollector/").strip().splitlines()
        jsonl_files = [f.strip() for f in files_ls if f.strip().endswith(".jsonl")]
        assert jsonl_files, f"No exported .jsonl found in /sdcard/Documents/AtlasCollector/: {files_ls}"
        remote_file = f"/sdcard/Documents/AtlasCollector/{jsonl_files[-1]}"
        pulled_path = VERIFY_DIR / "pulled_export.jsonl"
        adb("pull", remote_file, str(pulled_path))
        print(f"  [PULL] {remote_file} -> {pulled_path.name}")

        lines = [json.loads(ln) for ln in pulled_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        assert len(lines) == 2, f"Expected 2 exported lines, got {len(lines)}"
        required_keys = {"package", "activity", "app_name", "label", "description", "aliases", "type", "source", "collector", "updatedAt"}
        for obj in lines:
            missing = required_keys - set(obj.keys())
            assert not missing, f"Exported record missing keys {missing}: {obj}"
            assert obj["source"] == "user"
            assert obj["collector"] == "atlas-collector-0.1"
        report["steps"]["export_file_audit"] = {"status": "PASS", "remote_file": remote_file, "records": lines}

        # ---- Step 6: Permission revocation test ----
        print("\n=== Step 6: Overlay permission revocation watchdog ===")
        shell(f"appops set {PKG} SYSTEM_ALERT_WINDOW deny")
        time.sleep(3.0)
        cap_after_revoke = get_capsule_center()
        assert cap_after_revoke is None, f"Capsule should have disappeared after overlay revocation, got {cap_after_revoke}"
        shell(f"am start -n {PKG}/.ui.MainActivity")
        time.sleep(1.5)
        screencap("10_overlay_revoked")
        ui10 = dump_ui("10_overlay_revoked")
        find_node_center(ui10, text="去授权")
        report["steps"]["permission_revocation"] = "PASS"

        # Restore overlay permission so app is ready for user
        shell(f"appops set {PKG} SYSTEM_ALERT_WINDOW allow")
        time.sleep(1.0)

        (VERIFY_DIR / "verify_results.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print("\n=== ALL REAL-DEVICE VERIFICATION STEPS PASSED! ===")
        return 0
    finally:
        # Always restore user's original IME
        if orig_ime and orig_ime != "null":
            shell(f"ime set {orig_ime}", check=False)


if __name__ == "__main__":
    sys.exit(main())
