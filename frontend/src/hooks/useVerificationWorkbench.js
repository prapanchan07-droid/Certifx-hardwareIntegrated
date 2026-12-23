import { useState, useRef, useEffect, useCallback } from "react";
import {
  verifyCertificate,
  fetchSystemHealth,
  createSimulationSession,
  runSimulationStep1,
  runSimulationStep2,
  runSimulationStep3,
  createLatestRequestController,
  isAbortError,
} from "../lib/api";
import {
  SCANNER_PROFILES,
  createInitialSimSteps,
  createLogEntry,
} from "../lib/simulation";

export const ACCEPTED_TYPES = [
  "image/jpeg",
  "image/png",
  "image/webp",
  "application/pdf",
];
export const MAX_SIZE_MB = 20;

function classifyError(err) {
  const status = err?.status;
  const rawMessage = err?.message || "";
  const isFetchFailure =
    !status ||
    err?.name === "TypeError" ||
    /failed to fetch|networkerror|load failed|network request failed/i.test(
      rawMessage
    );

  if (isFetchFailure) {
    return {
      errorType: "NETWORK_ERROR",
      httpStatus: null,
      message:
        "Couldn't reach the verification server. Check that the backend is running and try again.",
    };
  }
  if (status >= 500) {
    return {
      errorType: "SERVER_ERROR",
      httpStatus: status,
      message:
        rawMessage ||
        `Verification server returned HTTP ${status}. Check backend logs and try again.`,
    };
  }
  return {
    errorType: "FILE_ERROR",
    httpStatus: status || null,
    message: rawMessage || "Something went wrong while processing this certificate.",
  };
}

function errorResult(message, errorType = "FILE_ERROR", httpStatus = null) {
  return {
    final_decision: "ERROR",
    error_type: errorType,
    http_status: httpStatus,
    confidence_score: 0,
    ai_match_score: 0,
    tamper_probability: 0,
    extracted_metadata: {
      candidate_name: null,
      roll_no: null,
      reg_no: null,
      total_marks: null,
      institution: null,
      error: message,
    },
    qr_verification: {
      status: "NOT_FOUND",
      is_secure: false,
      data: null,
      domain: null,
      domain_authenticity: false,
    },
  };
}

function waitMs(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export function useVerificationWorkbench() {
  // Virtual scanner (simulated hardware) state
  const [scannerStatus, setScannerStatus] = useState("disconnected"); // disconnected | connecting | connected | scanning
  const [scannerProfile, setScannerProfile] = useState("standard");

  // Live backend system & engine status
  const [systemHealth, setSystemHealth] = useState({
    status: "checking", // checking | online | proxy_unverified | offline
    mode: "direct",
    info: null,
    checkedAt: null,
    error: null,
  });

  // Upload & staged document state
  const [docType, setDocType] = useState("sslc");
  const [stagedFile, setStagedFile] = useState(null); // { file, name, type, size, previewUrl }
  const [validationError, setValidationError] = useState(null);

  // 3 simulated imaging steps & log stream
  const [simSteps, setSimSteps] = useState(createInitialSimSteps);
  const [logs, setLogs] = useState(() => [
    createLogEntry({
      source: "SIMULATED",
      level: "info",
      message: "Virtual scanner initialized in offline state. Connect scanner to run the 3-step simulated imaging pipeline.",
    }),
  ]);

  // Live real backend verification progress & final result
  const [realVerification, setRealVerification] = useState({
    status: "idle", // idle | running | completed | error | cancelled
    docType: null,
    endpointLabel: null,
    elapsedMs: 0,
    error: null,
  });
  const [results, setResults] = useState(null);
  const [lastRunMode, setLastRunMode] = useState(null); // "simulated_plus_live" | "direct_live" | null

  // Request ordering & cancellation refs
  const verifyControllerRef = useRef(createLatestRequestController());
  const healthControllerRef = useRef(createLatestRequestController());
  const runSequenceRef = useRef(0);
  const scannerConnectSeqRef = useRef(0);
  const previewUrlRef = useRef(null);
  const scannerStatusRef = useRef(scannerStatus);

  useEffect(() => {
    scannerStatusRef.current = scannerStatus;
  }, [scannerStatus]);

  const appendLog = useCallback((entry) => {
    setLogs((prev) => [...prev.slice(-79), createLogEntry(entry)]);
  }, []);

  const clearLogs = useCallback(() => {
    setLogs([]);
  }, []);

  const markBackendOnline = useCallback(() => {
    const checkedAt = new Date().toTimeString().slice(0, 8);
    setSystemHealth((prev) => ({
      status: "online",
      mode: prev.mode || "direct",
      info: prev.info || { service: "CertifyX", version: "2.0" },
      checkedAt,
      error: null,
    }));
  }, []);

  // Revoke object URL and abort in-flight requests on unmount
  useEffect(() => {
    return () => {
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }
      verifyControllerRef.current.cancel();
      healthControllerRef.current.cancel();
    };
  }, []);

  // Real elapsed timer while backend POST is running
  useEffect(() => {
    if (realVerification.status !== "running") return undefined;
    const started = Date.now();
    const timer = setInterval(() => {
      setRealVerification((prev) =>
        prev.status === "running"
          ? { ...prev, elapsedMs: Date.now() - started }
          : prev
      );
    }, 100);
    return () => clearInterval(timer);
  }, [realVerification.status]);

  const refreshSystemHealth = useCallback(async () => {
    const req = healthControllerRef.current.begin();
    setSystemHealth((prev) => ({ ...prev, status: "checking", error: null }));
    try {
      const res = await fetchSystemHealth({ signal: req.signal });
      if (!req.isCurrent()) return;
      const checkedAt = new Date().toTimeString().slice(0, 8);
      if (res.online) {
        setSystemHealth({
          status: "online",
          mode: res.mode,
          info: res.data,
          checkedAt,
          error: null,
        });
      } else if (res.proxyHtmlDetected) {
        setSystemHealth({
          status: "proxy_unverified",
          mode: res.mode,
          info: null,
          checkedAt,
          error: "Proxy mode active (/api only); backend status updates on verification.",
        });
      } else {
        setSystemHealth({
          status: "offline",
          mode: res.mode,
          info: null,
          checkedAt,
          error: "Backend health check returned non-OK status.",
        });
      }
    } catch (err) {
      if (!req.isCurrent() || isAbortError(err)) return;
      setSystemHealth({
        status: "offline",
        mode: "direct",
        info: null,
        checkedAt: new Date().toTimeString().slice(0, 8),
        error: err.message || "Backend unreachable",
      });
    } finally {
      req.finish();
    }
  }, []);

  useEffect(() => {
    refreshSystemHealth();
  }, [refreshSystemHealth]);

  const cancelActiveRun = useCallback((reason) => {
    runSequenceRef.current += 1;
    verifyControllerRef.current.cancel();
    if (scannerStatusRef.current === "scanning") {
      setScannerStatus("connected");
    }
    setSimSteps((prev) =>
      prev.map((step) =>
        step.status === "running" ? { ...step, status: "cancelled" } : step
      )
    );
    setRealVerification((prev) =>
      prev.status === "running" || scannerStatusRef.current === "scanning"
        ? { ...prev, status: "cancelled", error: reason || "Cancelled" }
        : prev
    );
    appendLog({
      source: "LIVE_API",
      level: "warn",
      message: reason || "Active verification run cancelled.",
    });
  }, [appendLog]);

  const connectScanner = useCallback(async () => {
    if (scannerStatusRef.current === "connected" || scannerStatusRef.current === "connecting" || scannerStatusRef.current === "scanning") {
      return;
    }
    const connectId = ++scannerConnectSeqRef.current;
    setScannerStatus("connecting");
    const profile = SCANNER_PROFILES[scannerProfile] || SCANNER_PROFILES.standard;
    appendLog({
      source: "SIMULATED",
      level: "info",
      message: `Connecting virtual scanner ${profile.name} (${profile.dpi}, ${profile.channels})…`,
    });

    await waitMs(350);
    if (connectId !== scannerConnectSeqRef.current) return;

    setScannerStatus("connected");
    setSimSteps(createInitialSimSteps());
    appendLog({
      source: "SIMULATED",
      level: "success",
      message: `Virtual scanner connected and calibrated (${profile.name}).`,
    });
  }, [scannerProfile, appendLog]);

  const disconnectScanner = useCallback(() => {
    scannerConnectSeqRef.current += 1;
    const wasScanning = scannerStatusRef.current === "scanning";
    if (wasScanning) {
      cancelActiveRun("Virtual scanner disconnected during active run");
      appendLog({
        source: "SIMULATED",
        level: "warn",
        message: "Active run aborted because virtual scanner was disconnected.",
      });
    }
    setScannerStatus("disconnected");
    setSimSteps(createInitialSimSteps());
    appendLog({
      source: "SIMULATED",
      level: "info",
      message: "Virtual scanner disconnected.",
    });
  }, [cancelActiveRun, appendLog]);

  const executePipeline = useCallback(
    async (fileToVerify, targetDocType, { useSimulation: requestedSimulation }) => {
      // The scanner simulation only has SSLC/HSC scripts; NPTEL always runs live.
      const useSimulation = requestedSimulation && targetDocType !== "nptel";
      const runId = ++runSequenceRef.current;
      const req = verifyControllerRef.current.begin();

      const isRunStillActive = () =>
        runId === runSequenceRef.current && req.isCurrent();

      setResults(null);
      setRealVerification({
        status: "idle",
        docType: targetDocType.toUpperCase(),
        endpointLabel: useSimulation
          ? "/api/simulation/scanner/sessions/…/imaging/step-3"
          : `/api/academic/${targetDocType.toLowerCase()}`,
        elapsedMs: 0,
        error: null,
      });

      const profile = SCANNER_PROFILES[scannerProfile] || SCANNER_PROFILES.standard;
      const stepList = createInitialSimSteps();

      const runPipelineStep = async (idx, serverAction) => {
        if (!isRunStillActive()) return null;
        const step = stepList[idx];
        const logSource = step.kind === "LIVE_API" ? "LIVE_API" : "SIMULATED";
        const stepStart = Date.now();

        setSimSteps((prev) =>
          prev.map((s, i) =>
            i === idx ? { ...s, status: "running", progress: 20 } : s
          )
        );
        appendLog({
          source: logSource,
          level: "info",
          message: step.startLog,
        });

        let serverPayload = null;
        if (serverAction) {
          setSimSteps((prev) =>
            prev.map((s, i) => (i === idx ? { ...s, progress: 55 } : s))
          );
          serverPayload = await serverAction();
          if (!isRunStillActive()) return null;
          markBackendOnline();
          setSimSteps((prev) =>
            prev.map((s, i) =>
              i === idx
                ? {
                    ...s,
                    status: "completed",
                    progress: 100,
                    elapsedMs: Date.now() - stepStart,
                  }
                : s
            )
          );
          appendLog({
            source: logSource,
            level: "success",
            message: serverPayload?.message
              ? `[Step ${idx + 1}/3] ${serverPayload.message}`
              : step.doneLog,
          });
          return serverPayload;
        }

        const ticks = [35, 68, 92, 100];
        const tickDelay = Math.max(90, Math.round(profile.stepDelayMs / ticks.length));
        for (const pct of ticks) {
          await waitMs(tickDelay);
          if (!isRunStillActive()) return null;
          setSimSteps((prev) =>
            prev.map((s, i) =>
              i === idx
                ? {
                    ...s,
                    status: pct === 100 ? "completed" : "running",
                    progress: pct,
                    elapsedMs: Date.now() - stepStart,
                  }
                : s
            )
          );
        }

        appendLog({
          source: logSource,
          level: "success",
          message: step.doneLog,
        });
        return null;
      };

      if (useSimulation) {
        setLastRunMode("simulated_plus_live");
        setScannerStatus("scanning");
        setSimSteps(createInitialSimSteps());

        let backendSession = null;
        try {
          backendSession = await createSimulationSession(targetDocType, {
            signal: req.signal,
          });
          if (!isRunStillActive()) {
            req.finish();
            return;
          }
          markBackendOnline();
          const sessionStep3Route = `/api/simulation/scanner/sessions/${backendSession.session_id.slice(
            0,
            8
          )}…/imaging/step-3`;
          setRealVerification((prev) => ({
            ...prev,
            endpointLabel: sessionStep3Route,
          }));
          appendLog({
            source: "SIMULATED",
            level: "info",
            message: `${backendSession.operation_label || "Virtual scanner session ready"} (session ${backendSession.session_id.slice(0, 8)}).`,
          });
        } catch (err) {
          if (isAbortError(err) || !isRunStillActive()) {
            req.finish();
            return;
          }
          backendSession = null;
          setRealVerification((prev) => ({
            ...prev,
            endpointLabel: `/api/academic/${targetDocType.toLowerCase()}`,
          }));
          appendLog({
            source: "SIMULATED",
            level: "warn",
            message:
              err.status === 404 || err.status === 405
                ? "Backend simulation session route unavailable — using local Steps 1–2 simulation before live /api/academic verification."
                : `Backend simulation session unavailable (${err.message}) — falling back to local Steps 1–2 simulation + direct /api/academic verification.`,
          });
        }

        try {
          if (backendSession) {
            await runPipelineStep(0, () =>
              runSimulationStep1(backendSession.session_id, { signal: req.signal })
            );
            if (!isRunStillActive()) {
              req.finish();
              return;
            }

            await runPipelineStep(1, () =>
              runSimulationStep2(backendSession.session_id, fileToVerify, {
                signal: req.signal,
              })
            );
            if (!isRunStillActive()) {
              req.finish();
              return;
            }

            const step3Endpoint = `/api/simulation/scanner/sessions/${backendSession.session_id.slice(
              0,
              8
            )}…/imaging/step-3`;
            const realStart = Date.now();
            setRealVerification({
              status: "running",
              docType: targetDocType.toUpperCase(),
              endpointLabel: step3Endpoint,
              elapsedMs: 0,
              error: null,
            });
            appendLog({
              source: "LIVE_API",
              level: "info",
              message: `Running real ${targetDocType.toUpperCase()} verification via POST ${step3Endpoint} for "${fileToVerify.name}"…`,
            });

            const step3Payload = await runPipelineStep(2, () =>
              runSimulationStep3(backendSession.session_id, { signal: req.signal })
            );
            if (!isRunStillActive()) {
              req.finish();
              return;
            }

            const data = step3Payload?.verification;
            if (!data) {
              const missingErr = new Error("Simulation step 3 returned no verification payload.");
              missingErr.status = 502;
              throw missingErr;
            }
            const totalMs = Date.now() - realStart;
            data.doc_type_used = targetDocType.toUpperCase();
            setResults(data);
            setRealVerification({
              status: data.final_decision === "ERROR" ? "error" : "completed",
              docType: targetDocType.toUpperCase(),
              endpointLabel: step3Endpoint,
              elapsedMs: totalMs,
              error:
                data.final_decision === "ERROR"
                  ? data.extracted_metadata?.error || "Backend returned ERROR"
                  : null,
            });
            const officialStatus = data.official_verification?.status || "NOT_CHECKED";
            appendLog({
              source: "LIVE_API",
              level: data.final_decision === "ERROR" ? "error" : "success",
              message: `Verification completed in ${(totalMs / 1000).toFixed(2)}s — Verdict: ${data.final_decision} (${data.confidence_score}%), Official check: ${officialStatus}.`,
            });
            if (scannerStatusRef.current === "scanning") {
              setScannerStatus("connected");
            }
            req.finish();
            return;
          }

          // Local Steps 1-2 simulation fallback; Step 3 runs real /api/academic/{docType} below
          for (let idx = 0; idx < 2; idx += 1) {
            await runPipelineStep(idx, null);
            if (!isRunStillActive()) {
              req.finish();
              return;
            }
          }
        } catch (err) {
          if (isAbortError(err) || !isRunStillActive()) {
            appendLog({
              source: "LIVE_API",
              level: "warn",
              message: `Superseded or cancelled verification request for "${fileToVerify.name}".`,
            });
            req.finish();
            return;
          }
          const classified = classifyError(err);
          setSimSteps((prev) =>
            prev.map((s) => (s.status === "running" ? { ...s, status: "error" } : s))
          );
          setResults(
            errorResult(classified.message, classified.errorType, classified.httpStatus)
          );
          setRealVerification((prev) => ({
            ...prev,
            status: "error",
            error: classified.message,
          }));
          appendLog({
            source: "LIVE_API",
            level: "error",
            message: `Verification failed: ${classified.message}`,
          });
          if (scannerStatusRef.current === "scanning") {
            setScannerStatus("connected");
          }
          req.finish();
          return;
        }
      } else {
        setLastRunMode("direct_live");
        setSimSteps(
          createInitialSimSteps().map((s) => ({
            ...s,
            status: "skipped",
            progress: 0,
          }))
        );
        appendLog({
          source: "SIMULATED",
          level: "warn",
          message:
            "Virtual scanner is offline — skipped simulated imaging steps 1–2 and ran direct live backend verification.",
        });
      }

      if (!isRunStillActive()) {
        req.finish();
        return;
      }

      // Live real backend verification phase (either Step 3 in fallback sim mode, or direct upload)
      const directEndpoint = `/api/academic/${targetDocType.toLowerCase()}`;
      const realStart = Date.now();
      setRealVerification({
        status: "running",
        docType: targetDocType.toUpperCase(),
        endpointLabel: directEndpoint,
        elapsedMs: 0,
        error: null,
      });

      if (useSimulation) {
        setSimSteps((prev) =>
          prev.map((s, i) => (i === 2 ? { ...s, status: "running", progress: 45 } : s))
        );
      }

      appendLog({
        source: "LIVE_API",
        level: "info",
        message: `Uploading "${fileToVerify.name}" to POST ${directEndpoint}…`,
      });

      try {
        const data = await verifyCertificate(fileToVerify, targetDocType, {
          signal: req.signal,
        });

        if (!isRunStillActive()) {
          return;
        }

        markBackendOnline();
        const totalMs = Date.now() - realStart;
        data.doc_type_used = targetDocType.toUpperCase();
        if (useSimulation) {
          setSimSteps((prev) =>
            prev.map((s, i) =>
              i === 2
                ? { ...s, status: "completed", progress: 100, elapsedMs: totalMs }
                : s
            )
          );
        }
        setResults(data);
        setRealVerification({
          status: data.final_decision === "ERROR" ? "error" : "completed",
          docType: targetDocType.toUpperCase(),
          endpointLabel: directEndpoint,
          elapsedMs: totalMs,
          error:
            data.final_decision === "ERROR"
              ? data.extracted_metadata?.error || "Backend returned ERROR"
              : null,
        });

        const officialStatus = data.official_verification?.status || "NOT_CHECKED";
        appendLog({
          source: "LIVE_API",
          level: data.final_decision === "ERROR" ? "error" : "success",
          message: `Verification completed in ${(totalMs / 1000).toFixed(2)}s — Verdict: ${data.final_decision} (${data.confidence_score}%), Official check: ${officialStatus}.`,
        });

        if (useSimulation && scannerStatusRef.current === "scanning") {
          setScannerStatus("connected");
        }
      } catch (err) {
        if (isAbortError(err) || !isRunStillActive()) {
          appendLog({
            source: "LIVE_API",
            level: "warn",
            message: `Superseded or cancelled verification request for "${fileToVerify.name}".`,
          });
          return;
        }

        const totalMs = Date.now() - realStart;
        const classified = classifyError(err);
        if (useSimulation) {
          setSimSteps((prev) =>
            prev.map((s, i) =>
              i === 2 ? { ...s, status: "error", elapsedMs: totalMs } : s
            )
          );
        }
        setResults(
          errorResult(classified.message, classified.errorType, classified.httpStatus)
        );
        setRealVerification({
          status: "error",
          docType: targetDocType.toUpperCase(),
          endpointLabel: directEndpoint,
          elapsedMs: totalMs,
          error: classified.message,
        });
        appendLog({
          source: "LIVE_API",
          level: "error",
          message: `Backend verification failed: ${classified.message}`,
        });

        if (useSimulation && scannerStatusRef.current === "scanning") {
          setScannerStatus("connected");
        }
      } finally {
        req.finish();
      }
    },
    [scannerProfile, appendLog, markBackendOnline]
  );

  const selectAndVerifyFile = useCallback(
    (file, overrideDocType) => {
      if (!file) return;
      setValidationError(null);

      if (!ACCEPTED_TYPES.includes(file.type)) {
        setValidationError("Please upload a JPG, PNG, WebP, or PDF file.");
        return;
      }
      if (file.size > MAX_SIZE_MB * 1024 * 1024) {
        setValidationError(
          `That file is larger than ${MAX_SIZE_MB} MB. Try a smaller scan.`
        );
        return;
      }

      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }

      const nextPreviewUrl =
        file.type !== "application/pdf" ? URL.createObjectURL(file) : null;
      previewUrlRef.current = nextPreviewUrl;

      setStagedFile({
        file,
        name: file.name,
        type: file.type,
        size: file.size,
        previewUrl: nextPreviewUrl,
      });

      const targetDocType = overrideDocType || docType;
      const shouldSimulate =
        scannerStatusRef.current === "connected" ||
        scannerStatusRef.current === "scanning";

      executePipeline(file, targetDocType, { useSimulation: shouldSimulate });
    },
    [docType, executePipeline]
  );

  const rerunStagedFile = useCallback(
    (forceSimulation) => {
      if (!stagedFile?.file) return;
      const shouldSimulate =
        typeof forceSimulation === "boolean"
          ? forceSimulation
          : scannerStatusRef.current === "connected" ||
            scannerStatusRef.current === "scanning";

      if (shouldSimulate && scannerStatusRef.current === "disconnected") {
        return;
      }
      executePipeline(stagedFile.file, docType, { useSimulation: shouldSimulate });
    },
    [stagedFile, docType, executePipeline]
  );

  const resetWorkbench = useCallback(() => {
    runSequenceRef.current += 1;
    verifyControllerRef.current.cancel();
    if (scannerStatusRef.current === "scanning") {
      setScannerStatus("connected");
    }
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setStagedFile(null);
    setValidationError(null);
    setResults(null);
    setLastRunMode(null);
    setSimSteps(createInitialSimSteps());
    setRealVerification({
      status: "idle",
      docType: null,
      endpointLabel: null,
      elapsedMs: 0,
      error: null,
    });
  }, []);

  const isBusy =
    scannerStatus === "scanning" || realVerification.status === "running";

  return {
    // Scanner controls & profile (simulated)
    scannerStatus,
    scannerProfile,
    setScannerProfile,
    connectScanner,
    disconnectScanner,
    // System & engine health (live)
    systemHealth,
    refreshSystemHealth,
    // Upload & staged document
    docType,
    setDocType,
    stagedFile,
    validationError,
    selectAndVerifyFile,
    rerunStagedFile,
    resetWorkbench,
    // Simulation steps & logs
    simSteps,
    logs,
    clearLogs,
    lastRunMode,
    // Live verification progress & actual backend results
    realVerification,
    results,
    isBusy,
    cancelActiveRun,
  };
}
