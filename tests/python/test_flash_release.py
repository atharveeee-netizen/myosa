"""Release packaging and the flash tool: layout, checksums, safe defaults and port detection."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "python"))

import flash  # noqa: E402
import make_release  # noqa: E402

esptool = pytest.importorskip("esptool")

VERS = {"firmware_version": "9.9.9-test", "algo_version": "1.0.0", "protocol_version": "1"}
GIT = {"git_sha": "abc123def456", "dirty": False}


def _fake_build(tmp: Path) -> tuple[Path, Path]:
    build = tmp / "build"
    build.mkdir()
    # An ESP image starts with magic byte 0xE9 followed by segment count and flash parameters.
    (build / "bootloader.bin").write_bytes(bytes([0xE9, 0x03, 0x02, 0x20]) + b"B" * 4092)
    (build / "partitions.bin").write_bytes(b"\xaaP" + b"P" * 3070)
    (build / "firmware.bin").write_bytes(bytes([0xE9, 0x06, 0x02, 0x20]) + b"A" * 20000)
    boot = tmp / "boot_app0.bin"
    boot.write_bytes(b"\x01" * 16 + b"\xff" * 4080)
    return build, boot


@pytest.fixture()
def release(tmp_path: Path) -> Path:
    build, boot = _fake_build(tmp_path)
    out = tmp_path / "release"
    make_release.build_release(build, boot, out, versions=VERS, git=GIT)
    return out


def test_release_manifest_lists_every_part_with_checksums(release: Path) -> None:
    m = json.loads((release / "manifest.json").read_text())
    assert m["firmware_version"] == "9.9.9-test" and m["git_sha"] == "abc123def456"
    assert [(p["name"], p["offset"]) for p in m["parts"]] == [
        ("bootloader", "0x1000"), ("partitions", "0x8000"), ("boot_app0", "0xe000"), ("app", "0x10000"),
    ]
    sums = (release / "SHA256SUMS").read_text().splitlines()
    assert len(sums) == 5  # four parts and the factory image
    for p in m["parts"]:
        assert f"{p['sha256']}  {p['file']}" in sums
    assert m["factory_image"]["warning"].startswith("Writing this image erases")
    assert "Not for use on people" in m["use_notice"]


def test_factory_image_layout_and_nvs_gap(release: Path) -> None:
    m = json.loads((release / "manifest.json").read_text())
    img = (release / m["factory_image"]["file"]).read_bytes()
    boot = (release / "bootloader.bin").read_bytes()
    assert img[0x1000] == 0xE9 and img[0x1004:0x1000 + len(boot)] == boot[4:]
    assert img[0x8000:0x8000 + 3072] == (release / "partitions.bin").read_bytes()
    assert img[0xE000:0xE000 + 4096] == (release / "boot_app0.bin").read_bytes()
    assert img[0x10000:0x10000 + 20004] == (release / "firmware.bin").read_bytes()
    assert set(img[0x9000:0xE000]) == {0xFF}  # settings area is blank in the factory image
    assert m["nvs_range"] == ["0x9000", "0xe000"]


def test_load_release_detects_tampering_and_missing_files(release: Path) -> None:
    assert flash.load_release(release)["firmware_version"] == "9.9.9-test"
    (release / "firmware.bin").write_bytes(b"tampered" * 100)
    with pytest.raises(flash.FlashError, match="checksum"):
        flash.load_release(release)
    (release / "firmware.bin").unlink()
    with pytest.raises(flash.FlashError, match="Missing file"):
        flash.load_release(release)
    with pytest.raises(flash.FlashError, match="manifest.json"):
        flash.load_release(release / "nowhere")


def test_default_flash_writes_parts_and_never_erases(release: Path) -> None:
    m = flash.load_release(release)
    (cmd,) = flash.build_commands(m, release, "COM5")
    assert "erase_flash" not in cmd and "write_flash" in cmd
    tail = cmd[cmd.index("--flash_size") + 2:]
    assert [tail[i] for i in range(0, len(tail), 2)] == ["0x1000", "0x8000", "0xe000", "0x10000"]
    assert [Path(tail[i]).name for i in range(1, len(tail), 2)] == [
        "bootloader.bin", "partitions.bin", "boot_app0.bin", "firmware.bin"]
    assert "COM5" in cmd and cmd[cmd.index("--chip") + 1] == "esp32"


def test_erase_only_when_asked_and_factory_needs_confirmation(release: Path) -> None:
    m = flash.load_release(release)
    cmds = flash.build_commands(m, release, "COM5", erase=True)
    assert cmds[0][-1] == "erase_flash" and len(cmds) == 2
    with pytest.raises(flash.FlashError, match="erases stored settings"):
        flash.build_commands(m, release, "COM5", mode="factory")
    (cmd,) = flash.build_commands(m, release, "COM5", mode="factory", confirm_reset_settings=True)
    assert cmd[-2] == "0x0" and cmd[-1].endswith("-factory.bin")


def test_port_detection() -> None:
    cp = SimpleNamespace(device="COM7", vid=0x10C4, pid=0xEA60)
    other = SimpleNamespace(device="COM1", vid=0x0000, pid=0x0000)
    assert flash.detect_port([cp, other]) == "COM7"
    with pytest.raises(flash.FlashError, match="No ESP32 serial port"):
        flash.detect_port([other])
    ch = SimpleNamespace(device="COM8", vid=0x1A86, pid=0x7523)
    with pytest.raises(flash.FlashError, match="More than one"):
        flash.detect_port([cp, ch])


def test_cli_dry_run_changes_nothing_and_reports_errors(release: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert flash.main(["--release-dir", str(release), "--port", "COM5", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "9.9.9-test" in out and "dry run: nothing was written" in out and "erase_flash" not in out
    assert flash.main(["--release-dir", str(release / "nowhere"), "--dry-run"]) == 2
    assert "error:" in capsys.readouterr().err
    assert flash.main(["--release-dir", str(release), "--mode", "factory", "--port", "COM5", "--dry-run"]) == 2


def test_versions_are_read_from_the_header() -> None:
    v = make_release.read_versions()
    assert v["firmware_version"] and v["algo_version"] == "1.0.0" and v["protocol_version"] == "1"
