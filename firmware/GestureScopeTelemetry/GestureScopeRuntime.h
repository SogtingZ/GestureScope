#pragma once

// Telemetry-only runtime. It never initializes USB keyboard or mouse HID.
void gestureScopeSetup();
void gestureScopeLoop();

