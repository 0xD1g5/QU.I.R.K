// D-13 color audit (Phase 7): all component color tokens verified to use CSS variables.
// Hardcoded values found and resolved: ScoreGauge.tsx hsl() literals -> hsl(var(--token)) CSS variable refs;
// chart.tsx #ccc/#fff are CSS attribute selectors targeting Recharts internals (intentional one-off).
import { useCallback, useEffect, useRef, useState } from "react"
import { Link, useLocation, useNavigate } from "react-router-dom"
import {
  LayoutDashboard,
  AlertTriangle,
  Shield,
  Database,
  GitBranch,
  Fingerprint,
  TrendingUp,
  Activity,
  HardDrive,
  ClipboardList,
  Calendar,
  Scan,
  History,
  LogOut,
  Radio,
  BookOpen,
  Server,
  Network,
  Settings,
  Stethoscope,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { BrandLogo } from "@/components/BrandLogo"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import { ModeToggle } from "@/components/mode-toggle"
import { ScanSelector } from "@/components/ScanSelector"
import { ScanDateBadge } from "@/components/ScanDateBadge"
import { useAuth } from "@/context/auth-context"
import { useVertical } from "@/context/vertical-context"

const NAV_ITEMS = [
  { path: "/", label: "Executive Summary", Icon: LayoutDashboard },
  { path: "/findings", label: "Findings", Icon: AlertTriangle },
  { path: "/identity", label: "Identity", Icon: Fingerprint },
  { path: "/motion", label: "Motion", Icon: Activity },
  { path: "/hardware", label: "Hardware", Icon: Server },
  { path: "/data-at-rest", label: "Data at Rest", Icon: HardDrive },
  { path: "/certificates", label: "Certificates", Icon: Shield },
  { path: "/cbom", label: "CBOM Viewer", Icon: Database },
  { path: "/roadmap", label: "Migration Roadmap", Icon: GitBranch },
  { path: "/exposure-map", label: "Exposure Map", Icon: Network },
  { path: "/trends", label: "Trends", Icon: TrendingUp },
  { path: "/scans", label: "Scan History", Icon: History },
  { path: "/sensors", label: "Sensors", Icon: Radio },
  { path: "/schedules", label: "Schedules", Icon: Calendar },
  { path: "/qramm", label: "QRAMM Assessment", Icon: ClipboardList },
  { path: "/health", label: "Health Check", Icon: Stethoscope },
  { path: "/settings", label: "Server Settings", Icon: Settings },
]

export function Sidebar() {
  const location = useLocation()
  const navigate = useNavigate()
  const { logout } = useAuth()
  const vertical = useVertical()

  // 269 D-21 / U-05: the nav is the only scroller; a bottom fade shows only while more links are below.
  const navRef = useRef<HTMLElement>(null)
  const [moreBelow, setMoreBelow] = useState(false)
  const updateCue = useCallback(() => {
    const el = navRef.current
    if (!el) return
    setMoreBelow(el.scrollTop + el.clientHeight < el.scrollHeight - 1)
  }, [])
  useEffect(() => {
    updateCue()
    const el = navRef.current
    if (!el || typeof ResizeObserver === "undefined") return
    const ro = new ResizeObserver(updateCue)
    ro.observe(el)
    return () => ro.disconnect()
  }, [updateCue])

  // Build the rendered nav list: base items + optional vertical-specific item
  const navItems = vertical.navItem
    ? [
        ...NAV_ITEMS,
        {
          path: vertical.navItem.path,
          label: vertical.navItem.label,
          Icon: vertical.Icon,
          highlight: true,
          accentColor: vertical.accentColor,
        },
      ]
    : NAV_ITEMS

  return (
    <aside
      className={cn(
        // 240px wide on desktop; 48px (icon-only) below 1024px
        "fixed left-0 top-0 h-full z-10",
        "w-12 lg:w-60",
        "flex flex-col",
        "bg-card border-r border-border",
      )}
    >
      {/* Logo / title */}
      <div className="flex items-center gap-2 px-3 lg:px-5 py-3 lg:py-2.5 border-b border-border">
        {/* Primary logo on wide sidebar (Phase 223 D-06, 28 px) */}
        <BrandLogo variant="logo" className="hidden lg:block h-7 w-auto text-foreground" />
        {/* Favicon-tier glyph on narrow sidebar (Phase 223 D-01/D-07, 24 px in the 48 px rail) */}
        <BrandLogo variant="glyph" className="lg:hidden h-6 w-6 shrink-0 text-foreground" />

        {/* Edition badge — only rendered for non-general verticals */}
        {vertical.id !== "general" && (
          <span
            className="hidden lg:flex items-center gap-1 text-[10px] font-semibold ml-auto"
            style={{ color: vertical.accentColor }}
          >
            <vertical.Icon className="h-3 w-3" aria-hidden="true" />
            {vertical.label}
          </span>
        )}
      </div>

      {/* New Scan CTA — above all nav items, below logo */}
      <div className="px-2 py-3 border-b border-border">
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="default"
              className="w-full justify-start gap-3 min-h-[44px]"
              onClick={() => navigate("/scan/new")}
              aria-label="New Scan"
            >
              <Scan className="h-5 w-5 flex-shrink-0" />
              <span className="hidden lg:inline">New Scan</span>
            </Button>
          </TooltipTrigger>
          <TooltipContent side="right" className="lg:hidden">New Scan</TooltipContent>
        </Tooltip>
      </div>

      {/* Navigation — scrollable so all items remain reachable on short/small screens.
          min-h-0 lets this flex child shrink below its content height so overflow-y-auto can kick in. */}
      <div className="relative flex-1 min-h-0 flex flex-col">
      <nav
        ref={navRef}
        onScroll={updateCue}
        className="flex-1 min-h-0 overflow-y-auto flex flex-col gap-1 py-4 px-2"
        aria-label="Dashboard navigation"
      >
        {navItems.map(({ path, label, Icon, ...rest }) => {
          const highlight = "highlight" in rest ? (rest as { highlight: boolean }).highlight : false
          const accentColor = "accentColor" in rest ? (rest as { accentColor: string }).accentColor : undefined
          const isActive = path === "/qramm"
            ? location.pathname.startsWith("/qramm")
            : location.pathname === path
          return (
            <Tooltip key={path}>
              <TooltipTrigger asChild>
                <Link
                  to={path}
                  aria-label={label}
                  className={cn(
                    "flex items-center gap-3 px-2 py-2 rounded-md text-sm transition-colors",
                    "min-h-[44px]", // accessibility touch target
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                    isActive
                      ? "text-foreground border-b-2 lg:border-b-0 lg:border-l-2 border-accent bg-accent/10"
                      : "text-muted-foreground hover:text-foreground hover:bg-accent/5",
                  )}
                  style={highlight && accentColor ? { color: isActive ? accentColor : undefined } : undefined}
                >
                  <Icon
                    className="h-5 w-5 flex-shrink-0"
                    style={highlight && accentColor ? { color: accentColor } : undefined}
                  />
                  <span className="hidden lg:block">{label}</span>
                </Link>
              </TooltipTrigger>
              {/* Tooltip only visible in collapsed (icon-only) state */}
              <TooltipContent side="right" className="lg:hidden">
                {label}
              </TooltipContent>
            </Tooltip>
          )
        })}
      </nav>
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 bottom-0 h-6 transition-opacity duration-150 motion-reduce:transition-none"
        style={{
          background: "linear-gradient(to bottom, transparent, hsl(var(--card)))",
          opacity: moreBelow ? 1 : 0,
        }}
      />
      </div>

      {/* User Guide — external docs link, opens in a new tab */}
      <div className="px-2 py-2 border-t border-border">
        <Tooltip>
          <TooltipTrigger asChild>
            <a
              href="https://github.com/0xD1g5/QU.I.R.K/blob/main/docs/getting-started.md"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="User Guide"
              className={cn(
                "flex items-center gap-3 px-2 py-2 rounded-md text-sm transition-colors",
                "min-h-[44px]",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2",
                "text-muted-foreground hover:text-foreground hover:bg-accent/5",
              )}
            >
              <BookOpen className="h-5 w-5 flex-shrink-0" />
              <span className="hidden lg:block">User Guide</span>
            </a>
          </TooltipTrigger>
          <TooltipContent side="right" className="lg:hidden">User Guide</TooltipContent>
        </Tooltip>
      </div>

      {/* Scan history selector — only shown when >1 scan exists */}
      <ScanSelector />

      {/* Persistent scan-date badge — TAIL-01, always rendered, every viewport */}
      <ScanDateBadge />

      {/* Theme toggle at bottom */}
      <div className="px-2 py-4 border-t border-border">
        <ModeToggle />
      </div>

      {/* Sign out control — below ModeToggle, pushed to bottom */}
      <Separator />
      <div className="px-2 py-2">
        {/* Collapsed (icon-only) state: icon Button with tooltip */}
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              onClick={logout}
              aria-label="Sign out"
              className="w-full lg:hidden"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="right" className="lg:hidden">Sign out</TooltipContent>
        </Tooltip>
        {/* Expanded state: full-width ghost button with icon + label */}
        <Button
          variant="ghost"
          onClick={logout}
          className="w-full justify-start gap-2 hidden lg:flex"
        >
          <LogOut className="h-4 w-4" />
          Sign out
        </Button>
      </div>
    </aside>
  )
}
