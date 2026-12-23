import ScannerControls from "./ScannerControls";
import FileUploader from "./FileUploader";
import VerificationMetrics from "./VerificationMetrics";
import ImagingPipeline from "./ImagingPipeline";
import Dashboard from "./Dashboard";
import TechnicalDetailsDrawer from "./TechnicalDetailsDrawer";
import { useEffect } from "react";
import { useVerificationWorkbench } from "../hooks/useVerificationWorkbench";

export default function Workbench({ onVerified }) {
  const {
    scannerStatus,
    scannerProfile,
    setScannerProfile,
    connectScanner,
    disconnectScanner,
    systemHealth,
    refreshSystemHealth,
    docType,
    setDocType,
    stagedFile,
    validationError,
    selectAndVerifyFile,
    rerunStagedFile,
    resetWorkbench,
    simSteps,
    realVerification,
    results,
    isBusy,
    cancelActiveRun,
  } = useVerificationWorkbench();

  // A finished verification is saved to history by the server: let the sidebar re-read it.
  // Asked twice because the save can land just after the response is rendered.
  useEffect(() => {
    if (!results || results.final_decision === "ERROR" || !onVerified) return undefined;
    onVerified();
    const timer = setTimeout(onVerified, 1500);
    return () => clearTimeout(timer);
  }, [results]); // eslint-disable-line react-hooks/exhaustive-deps

  const isSimulating =
    scannerStatus === "scanning" && realVerification.status !== "running";
  const isRealLoading = realVerification.status === "running";
  const isCancelled = realVerification.status === "cancelled";

  return (
    <div className="min-h-screen bg-canvas text-ink font-body flex flex-col">
      <main className="max-w-7xl mx-auto px-6 py-6 space-y-6 flex-1 w-full">
        <ScannerControls
          scannerStatus={scannerStatus}
          scannerProfile={scannerProfile}
          onProfileChange={setScannerProfile}
          onConnect={connectScanner}
          onDisconnect={disconnectScanner}
          systemHealth={systemHealth}
          onRefreshHealth={refreshSystemHealth}
          realVerification={realVerification}
        />

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
          <div className="lg:col-span-1 space-y-6">
            <FileUploader
              docType={docType}
              setDocType={setDocType}
              stagedFile={stagedFile}
              validationError={validationError}
              onSelectFile={selectAndVerifyFile}
              onRerun={rerunStagedFile}
              onReset={resetWorkbench}
              onCancel={cancelActiveRun}
              isBusy={isBusy}
            />
            {results && results.final_decision !== "ERROR" && (
              <VerificationMetrics results={results} />
            )}
          </div>

          <div className="lg:col-span-2 space-y-5">
            <ImagingPipeline
              simSteps={simSteps}
              realVerification={realVerification}
            />
            <Dashboard
              results={results}
              loading={isRealLoading}
              simulating={isSimulating}
              cancelled={isCancelled}
            />
            <TechnicalDetailsDrawer
              simSteps={simSteps}
              stagedFile={stagedFile}
            />
          </div>
        </div>
      </main>

      <footer className="max-w-7xl mx-auto px-6 pb-8 pt-2 text-xs text-ink-muted w-full">
        Cross-checks certificate QR and OCR records against the issuing board. Does not replace direct board verification.
      </footer>
    </div>
  );
}
