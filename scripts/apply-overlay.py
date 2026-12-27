#!/usr/bin/env python3
"""Apply the sanitized OnePlus 11 (salami) overlay onto pinned upstream checkouts.

This script modifies only the working copies prepared in the CI workspace.
It never downloads private device backups or embeds credentials.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess


def git_head(repo: Path) -> str:
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()


def strip_initrd_fdt(src: Path, dst: Path) -> list[str]:
    """Replace stale /chosen/linux,initrd-* properties with FDT_NOP tokens."""
    data = bytearray(src.read_bytes())
    magic, total, pos, strings = struct.unpack_from(">4I", data)
    if magic != 0xD00DFEED or total > len(data):
        raise SystemExit(f"Invalid DTB header in {src}")
    stack: list[str] = []
    removed: list[str] = []

    def cstr(offset: int) -> str:
        end = data.index(0, offset)
        return bytes(data[offset:end]).decode("ascii")

    while pos < total:
        start = pos
        (token,) = struct.unpack_from(">I", data, pos)
        pos += 4
        if token == 1:  # FDT_BEGIN_NODE
            name = cstr(pos)
            stack.append(name)
            pos = (pos + len(name) + 4) & ~3
        elif token == 2:  # FDT_END_NODE
            stack.pop()
        elif token == 3:  # FDT_PROP
            length, name_off = struct.unpack_from(">II", data, pos)
            pos += 8
            prop_path = "/".join(stack) + "/" + cstr(strings + name_off)
            pos = (pos + length + 3) & ~3
            if prop_path in ("/chosen/linux,initrd-start", "/chosen/linux,initrd-end"):
                nop_count = (pos - start) // 4
                data[start:pos] = struct.pack(">I", 4) * nop_count
                removed.append(prop_path)
        elif token == 9:  # FDT_END
            break
        elif token != 4:  # FDT_NOP
            raise SystemExit(f"Unexpected FDT token {token} at {start}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return removed


def apply_patch_if_needed(repo: Path, patch: Path) -> None:
    if subprocess.run(["git", "-C", str(repo), "apply", "--reverse", "--check", str(patch)], capture_output=True).returncode == 0:
        print(f"patch already applied: {patch.name}")
        return
    subprocess.run(["git", "-C", str(repo), "apply", "--check", str(patch)], check=True)
    subprocess.run(["git", "-C", str(repo), "apply", str(patch)], check=True)
    print(f"patch applied: {patch.name}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--in-place", action="store_true", help="Apply overlay directly onto workspace/UniXNU-sheng (keeps .git and submodules intact for unixnu fetch)")
    args = parser.parse_args()

    ws = args.workspace.resolve()
    pins = json.loads(args.inputs.read_text(encoding="utf-8"))["repositories"]

    for name in ("UniXNU", "UniXNU-sheng", "UniXNU-salami", "Mu-Silicium"):
        repo = ws / name
        actual = git_head(repo)
        expected = pins[name]["commit"]
        if actual != expected:
            raise SystemExit(f"{name} commit mismatch: got {actual}, expected {expected}")
        print(f"pin OK: {name} @ {actual[:12]}")

    device = ws / "device"
    if args.in_place:
        shutil.copytree(args.overlay.resolve(), ws / "UniXNU-sheng", dirs_exist_ok=True)
        if device.is_symlink() or device.is_file():
            device.unlink()
        elif device.exists():
            shutil.rmtree(device)
        device.symlink_to("UniXNU-sheng")
    else:
        if device.exists():
            shutil.rmtree(device)
        shutil.copytree(
            ws / "UniXNU-sheng",
            device,
            ignore=shutil.ignore_patterns(".git", ".github", ".cache", "out", "__pycache__", "local.toml", "reports", "assets"),
        )
        shutil.copytree(args.overlay.resolve(), device, dirs_exist_ok=True)

    # Generate sanitized firmware.dtb from public Mu-Silicium salami.dtb.
    dtb_src = ws / "Mu-Silicium/Resources/DTBs/salami.dtb"
    dtb_dst = device / "out/salami/firmware.dtb"
    removed = strip_initrd_fdt(dtb_src, dtb_dst)
    digest = hashlib.sha256(dtb_dst.read_bytes()).hexdigest()
    print(f"firmware.dtb ready: sha256={digest} removed={removed}")

    # Apply upstream salami Mu-Silicium patch (adds SalamiPayloadDxe for unixnu partition).
    patch = ws / "UniXNU-salami/firmware/mu-silicium-salami.patch"
    apply_patch_if_needed(ws / "Mu-Silicium", patch)

    # Switch UniXNU's source-driver build and macOS 27.3 link list from Xiaomi Novatek (SPI)
    # to OnePlus 11 Synaptics S3908/S3910 (TouchComm v1/v2 over I2C, firmware lives in flash).
    sd = ws / "UniXNU/scripts/build-sheng-source-drivers.py"
    sd_text = sd.read_text(encoding="utf-8")
    if "S3910.c" not in sd_text:
        old_nvt_block = """        'ShengInputTransport': [(device / 'package/TouchProbe.cpp', [
            '-I', str(ROOT / 'drivers/QcomGeniSpi'), '-I', str(device / 'drivers/ShengNovatekTouch')]),
            (device / 'package/ButtonProbe.cpp', []),
            (ROOT / 'drivers/QcomGeniSpi/GeniSpi.c', []),
            (device / 'drivers/ShengNovatekTouch/NvtProtocol.c', []),
            (device / 'drivers/ShengNovatekTouch/NvtTouchCore.c', []),
            (firmware_source, [])],"""
        new_s3910_block = """        'ShengInputTransport': [(device / 'package/TouchProbe.cpp', [
            '-I', str(ROOT / 'drivers/QcomGeniSpi')]),
            (device / 'package/ButtonProbe.cpp', []),
            (ROOT / 'drivers/QcomGeniSpi/GeniSpi.c', []),
            (device / 'package/S3910.c', [])],"""
        assert old_nvt_block in sd_text, "ShengInputTransport Novatek block not found"
        old_fw_report = "touch_firmware=dict(path=str(firmware), sha256=sha(firmware), size=len(data)),"
        assert old_fw_report in sd_text, "touch_firmware report line not found"
        sd_text = sd_text.replace(old_nvt_block, new_s3910_block, 1)
        sd_text = sd_text.replace(old_fw_report, "touch_firmware=dict(kind='synaptics-s3908-flash'),", 1)
        sd.write_text(sd_text, encoding="utf-8")
        print("patched: build-sheng-source-drivers.py -> Synaptics S3910/S3908")
    else:
        print("already patched: build-sheng-source-drivers.py")

    gop = ws / "UniXNU-sheng/scripts/build-gop-legacy-display-27.py"
    gop_text = gop.read_text(encoding="utf-8")
    old_link = "[SRC / (stem + '.o') for stem in ('TouchProbe', 'ButtonProbe', 'GeniSpi', 'NvtProtocol', 'NvtTouchCore', 'NvtFirmware')]"
    new_link = "[SRC / (stem + '.o') for stem in ('TouchProbe', 'ButtonProbe', 'GeniSpi', 'S3910')]"
    if new_link not in gop_text:
        assert old_link in gop_text, "Novatek link list not found in build-gop-legacy-display-27.py"
        gop_text = gop_text.replace(old_link, new_link, 1)
        gop.write_text(gop_text, encoding="utf-8")
        print("patched: build-gop-legacy-display-27.py -> Synaptics S3910/S3908")
    else:
        print("already patched: build-gop-legacy-display-27.py")


if __name__ == "__main__":
    main()
