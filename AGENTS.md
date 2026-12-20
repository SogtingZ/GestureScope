# Gesture Scope

Use SogtingZ/GestureScope as the upstream. Inspect the current branch, remote changes and working tree before editing. Preserve unrelated changes. After authorized changes run the relevant tests, commit and push without force. Report the commit and any remaining hardware checks.

- Run tests from the root with `PYTHONPATH=backend python -m pytest backend/tests`.
- Rebuild frontend changes with `npm run build --prefix frontend`. Include the prebuilt backend/gesture_scope/static assets in releases for Windows users.
- Regenerate firmware build_info.h with `python tools/prepare_build_info.py` after sketch edits. Keep HID disabled by default. Do not upload to a board without explicit authorization.
- Keep experimental data, credentials and local paths private. Distinguish simulated results from hardware measurements. Keep Codespaces port 8765 private.
