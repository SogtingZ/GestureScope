from __future__ import annotations

import asyncio
from pathlib import Path
import stat

import pytest

from gesture_scope.build_service import (
    FirmwareBuildService,
    manifest_identity,
    prepare_build_header,
    read_generated_build_id,
)
from gesture_scope.storage import Storage


def make_sketch(tmp_path: Path) -> Path:
    sketch = tmp_path / "sketch"
    sketch.mkdir()
    (sketch / "Demo.ino").write_text("void setup() {}\nvoid loop() {}\n", encoding="utf-8")
    (sketch / "helper.h").write_text("#pragma once\n", encoding="utf-8")
    return sketch


def test_manifest_hash_is_deterministic_and_header_does_not_change_identity(tmp_path):
    sketch = make_sketch(tmp_path)
    first = manifest_identity(sketch)
    second = manifest_identity(sketch)
    assert first["build_id"] == second["build_id"]
    assert first["file_count"] == 2
    prepare_build_header(sketch)
    third = manifest_identity(sketch)
    assert third["build_id"] == first["build_id"]
    assert read_generated_build_id(sketch) == first["build_id"]
    (sketch / "Demo.ino").write_text("void setup() { delay(1); }\nvoid loop() {}\n", encoding="utf-8")
    assert manifest_identity(sketch)["build_id"] != first["build_id"]
    assert read_generated_build_id(sketch) == first["build_id"]


def fake_cli(tmp_path: Path, exit_code: int = 0, text: str = "done") -> Path:
    target = tmp_path / f"fake-cli-{exit_code}.sh"
    target.write_text(f"#!/bin/sh\necho '{text}'\necho 'compiler diagnostic' >&2\nexit {exit_code}\n", encoding="utf-8")
    target.chmod(target.stat().st_mode | stat.S_IXUSR)
    return target


@pytest.mark.asyncio
async def test_compile_then_upload_only_verifies_with_fresh_serial_boot(tmp_path):
    sketch = make_sketch(tmp_path)
    storage = Storage(tmp_path / "data")
    broadcasts = []

    async def capture(message):
        broadcasts.append(message)

    service = FirmwareBuildService(storage, capture, project_root=tmp_path)
    cli = fake_cli(tmp_path)
    build_id = manifest_identity(sketch)["build_id"]
    await service.start("compile", {"cli_path": str(cli), "fqbn": "vendor:arch:board", "sketch_path": str(sketch)})
    await service._task
    assert service.state["phase"] == "compiled"
    assert service.state["return_code"] == 0
    assert any("compiler diagnostic" in line for line in service.state["logs"])

    # A new boot with a different build is not accepted as verification.
    await service.start("upload", {"cli_path": str(cli), "fqbn": "vendor:arch:board", "port": "COM7", "sketch_path": str(sketch)})
    await service._task
    assert service.state["phase"] == "upload_reported_waiting_device"
    assert any("$ " in line and " compile " in line for line in service.state["logs"])
    assert any("$ " in line and " upload " in line for line in service.state["logs"])
    await service.observe_hello({"boot_id": "old", "build_id": "0000000000000000"}, source="serial")
    assert service.state["phase"] == "build_mismatch"

    await service.start("upload", {"cli_path": str(cli), "fqbn": "vendor:arch:board", "port": "COM7", "sketch_path": str(sketch)})
    await service._task
    assert service.state["phase"] == "upload_reported_waiting_device"
    # A simulator hello never verifies a real upload.
    await service.observe_hello({"boot_id": "fresh", "build_id": build_id}, source="simulator")
    assert service.state["phase"] == "upload_reported_waiting_device"
    await service.observe_hello({"boot_id": "fresh", "build_id": build_id}, source="serial")
    assert service.state["phase"] == "verified"
    assert any(m.get("type") == "firmware_log" for m in broadcasts)


@pytest.mark.asyncio
async def test_hello_arriving_while_cli_is_still_uploading_is_kept_for_verification(tmp_path):
    sketch = make_sketch(tmp_path)
    storage = Storage(tmp_path / "data")

    async def ignore(message):
        return None

    service = FirmwareBuildService(storage, ignore, project_root=tmp_path)
    build_id = manifest_identity(sketch)["build_id"]
    await service._set(phase="uploading", action="upload", build_id=build_id, expected_boot_verification=False)
    await service.observe_hello({"boot_id": "early-fresh-boot", "build_id": build_id}, source="serial")
    assert service.state["phase"] == "uploading"
    await service._set(phase="upload_reported_waiting_device", expected_boot_verification=True)
    await service._verify_candidate(service._pending_upload_hello)
    assert service.state["phase"] == "verified"


@pytest.mark.asyncio
async def test_failure_and_cancel_states_are_not_reported_as_success(tmp_path):
    sketch = make_sketch(tmp_path)
    storage = Storage(tmp_path / "data")

    async def ignore(message):
        return None

    service = FirmwareBuildService(storage, ignore, project_root=tmp_path)
    cli = fake_cli(tmp_path, exit_code=2, text="compile error")
    await service.start("compile", {"cli_path": str(cli), "fqbn": "vendor:arch:board", "sketch_path": str(sketch)})
    await service._task
    assert service.state["phase"] == "compile_failed"
    assert service.state["return_code"] == 2
    with pytest.raises(ValueError):
        await service.start("upload", {"cli_path": str(cli), "fqbn": "", "port": "COM7", "sketch_path": str(sketch)})
    with pytest.raises(ValueError):
        await service.start("compile", {"cli_path": str(tmp_path / "missing"), "fqbn": "vendor:arch:board", "sketch_path": str(sketch)})

