export const SCANNER_PROFILES = {
  standard: {
    id: "standard",
    name: "VX-2000 Flatbed (Simulated)",
    dpi: "600 DPI",
    channels: "RGB + UV-365nm + IR-850nm",
    stepDelayMs: 520,
  },
  forensic: {
    id: "forensic",
    name: "VX-4000 Forensic Pro (Simulated)",
    dpi: "1200 DPI",
    channels: "RGB + Dual UV + Narrowband IR",
    stepDelayMs: 720,
  },
};

export const SIMULATED_IMAGING_STEPS = [
  {
    id: "optical_capture",
    number: 1,
    kind: "SIMULATED",
    title: "Optical Capture",
    subtitle: "RGB frame & deskew alignment",
    startLog: "[Step 1/3] Virtual platen illuminated — acquiring simulated RGB frame.",
    doneLog: "[Step 1/3] Simulated optical capture aligned.",
  },
  {
    id: "multispectral_pass",
    number: 2,
    kind: "SIMULATED",
    title: "Multispectral Scan",
    subtitle: "UV / IR illumination sweep",
    startLog: "[Step 2/3] Running simulated UV-365nm and IR-850nm sweep.",
    doneLog: "[Step 2/3] Simulated multispectral sweep complete.",
  },
  {
    id: "live_verification_handoff",
    number: 3,
    kind: "LIVE_API",
    title: "Official & AI Verification",
    subtitle: "OCR, QR, board record & ML check",
    startLog: "[Step 3/3] Sending certificate to live verification pipeline.",
    doneLog: "[Step 3/3] Live verification pipeline completed.",
  },
];

export function createInitialSimSteps() {
  return SIMULATED_IMAGING_STEPS.map((step) => ({
    ...step,
    status: "idle", // idle | running | completed | skipped | cancelled
    progress: 0,
    elapsedMs: null,
  }));
}

let logSeq = 0;

export function createLogEntry({ source, level = "info", message }) {
  logSeq += 1;
  const now = new Date();
  const time = now.toTimeString().slice(0, 8);
  return {
    id: `log-${logSeq}`,
    time,
    source, // "SIMULATED" | "LIVE_API"
    level, // "info" | "success" | "warn" | "error"
    message,
  };
}
