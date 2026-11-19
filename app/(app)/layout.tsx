import { cookies } from "next/headers"
import { AppHeader } from "@/components/app/app-header"
import { AppSidebar } from "@/components/app/app-sidebar"
import { MobileBottomNav } from "@/components/app/mobile-bottom-nav"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  // Remember the collapsed/expanded sidebar between visits (cookie written by SidebarProvider).
  const sidebarState = (await cookies()).get("sidebar_state")?.value
  return (
    <SidebarProvider defaultOpen={sidebarState !== "false"}>
      <a href="#main-content" className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        본문으로 건너뛰기
      </a>
      <AppSidebar />
      <SidebarInset className="min-w-0 bg-background">
        <AppHeader />
        <main id="main-content" tabIndex={-1} className="flex flex-1 flex-col pt-2 outline-none">
          {children}
        </main>
      </SidebarInset>
      <MobileBottomNav />
    </SidebarProvider>
  )
}
