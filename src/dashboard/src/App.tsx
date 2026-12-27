import { ScanListProvider } from "@/context/ScanListProvider"
import { BrowserRouter, Routes, Route, useLocation } from "react-router-dom"
import { ThemeProvider } from "@/components/theme-provider"
import { AuthProvider } from "@/context/AuthProvider"
import { useAuth } from "@/context/auth-context"
import { VerticalProvider } from "@/context/VerticalProvider"
import { useVertical } from "@/context/vertical-context"
import { ScanProvider } from "@/context/ScanProvider"
import { QRAMMProvider } from "@/context/QRAMMProvider"
import { Sidebar } from "@/components/sidebar"
import { TooltipProvider } from "@/components/ui/tooltip"
import { LoginPage } from "@/pages/login"
import { PrintPage } from "@/pages/print"
import { PrintErrorBoundary } from "@/components/PrintErrorBoundary"
import { ExecutivePage } from "@/pages/executive"
import { FindingsPage } from "@/pages/findings"
import { IdentityPage } from "@/pages/identity"
import { MotionPage } from "@/pages/motion"
import { HardwarePage } from "@/pages/hardware"
import { DataAtRestPage } from "@/pages/data-at-rest"
import { CertificatesPage } from "@/pages/certificates"
import { CbomPage } from "@/pages/cbom"
import { RoadmapPage } from "@/pages/roadmap"
import { ExposureMapPage } from "@/pages/exposure-map"
import { TrendsPage } from "@/pages/trends"
import { OrgProfilePage } from "@/pages/qramm-profile"
import { AssessmentPage } from "@/pages/qramm-assessment"
import { SchedulesPage } from "@/pages/schedules"
import { ServerSettingsPage } from "@/pages/settings"
import { HealthCheckPage } from "@/pages/health"
import { ScanNewPage } from "@/pages/scan-new"
import { ScanJobPage } from "@/pages/scan-job"
import { ScanHistoryPage } from "@/pages/scan-history"
import { ComparePage } from "@/pages/compare"
import { SensorsPage } from "@/pages/sensors"

/**
 * AppShell — AUTH-03 mount guard.
 *
 * Switches on AuthContext status:
 *   loading        → blank dark screen (no flash, no sidebar)
 *   unauthenticated → LoginPage (no sidebar, no routes)
 *   authenticated   → existing Sidebar + main routes tree (unchanged)
 *
 * Must be rendered inside AuthProvider (uses useAuth hook).
 * ScanProvider + QRAMMProvider are inside AuthProvider so their API calls
 * are already guarded by the auth gate.
 */
export function AppShell() {
  const { status } = useAuth()
  const vertical = useVertical()
  const location = useLocation()

  if (status === "loading") {
    return <div className="min-h-screen bg-background" />
  }

  if (status === "unauthenticated") {
    return <LoginPage />
  }

  // /print renders WITHOUT the dashboard chrome.
  //
  // `/print` is not a dashboard page — it is the client deliverable that
  // `POST /api/export/pdf` renders to PDF by pointing headless Chromium at it
  // (quirk/dashboard/api/routes/pdf.py). Mounted inside the shell below, every
  // exported PDF carried the navigation sidebar down its left edge plus the
  // shell's `ml-12 lg:ml-60` content offset, because nothing in `src/` has ever
  // defined a `print:hidden` rule or an `@media print` block.
  //
  // Fixed structurally rather than with CSS deliberately. Hiding the sidebar
  // from PrintPage's own <style> block would couple the deliverable to the
  // sidebar's class names and to Tailwind's generated margin utilities —
  // rename either and the sidebar silently reappears in client PDFs, a
  // regression whose only symptom is visual and whose only witness is the
  // client.
  //
  // This branch sits INSIDE `status === "authenticated"` on purpose, and must
  // stay there. The PDF renderer opens a cookie-less Playwright context and
  // reaches this route only through AuthProvider's documented auth-disabled
  // passthrough (no token + 200 → authenticated). Hoisting `/print` above the
  // auth gate to "simplify" this would quietly turn an authenticated view into
  // an anonymous one.
  if (location.pathname.replace(/\/+$/, "") === "/print") {
    return (
      <PrintErrorBoundary>
        <PrintPage />
      </PrintErrorBoundary>
    )
  }

  // status === "authenticated" — render full dashboard
  return (
    <ScanListProvider>
    <div className="flex min-h-screen bg-background text-foreground">
      <Sidebar />
      {/* Main content offset by sidebar width */}
      <main className="flex-1 ml-12 lg:ml-60 min-h-screen overflow-auto">
        <div className="max-w-[1200px] mx-auto px-4 lg:px-8 py-6">
          <Routes>
            <Route path="/" element={<ExecutivePage />} />
            <Route path="/findings" element={<FindingsPage />} />
            <Route path="/identity" element={<IdentityPage />} />
            <Route path="/motion" element={<MotionPage />} />
            <Route path="/hardware" element={<HardwarePage />} />
            <Route path="/data-at-rest" element={<DataAtRestPage />} />
            <Route path="/certificates" element={<CertificatesPage />} />
            <Route path="/cbom" element={<CbomPage />} />
            <Route path="/roadmap" element={<RoadmapPage />} />
            <Route path="/exposure-map" element={<ExposureMapPage />} />
            <Route path="/trends" element={<TrendsPage />} />
            {/* /print is handled above, chrome-free — see the comment in AppShell.
                Deliberately NOT registered here: a second registration inside the
                shell would render the sidebar again for any path that reached it. */}
            <Route path="/qramm" element={<OrgProfilePage />} />
            <Route path="/qramm/assessment" element={<AssessmentPage />} />
            <Route path="/schedules" element={<SchedulesPage />} />
            <Route path="/health" element={<HealthCheckPage />} />
            <Route path="/settings" element={<ServerSettingsPage />} />
            <Route path="/scan/new" element={<ScanNewPage />} />
            <Route path="/scan/job/:jobId" element={<ScanJobPage />} />
            <Route path="/scans" element={<ScanHistoryPage />} />
            <Route path="/sensors" element={<SensorsPage />} />
            <Route path="/compare" element={<ComparePage />} />
            {/* Vertical-specific routes — only registered when the vertical has a page */}
            {vertical.PageComponent !== null && vertical.navItem !== null && (
              <Route
                path={vertical.navItem.path}
                element={<vertical.PageComponent />}
              />
            )}
          </Routes>
        </div>
      </main>
    </div>
    </ScanListProvider>
  )
}

export default function App() {
  return (
    <ThemeProvider defaultTheme="dark" storageKey="quirk-ui-theme">
      <AuthProvider>
        <VerticalProvider>
          <ScanProvider>
            <QRAMMProvider>
              <TooltipProvider>
                <BrowserRouter>
                  <AppShell />
                </BrowserRouter>
              </TooltipProvider>
            </QRAMMProvider>
          </ScanProvider>
        </VerticalProvider>
      </AuthProvider>
    </ThemeProvider>
  )
}
