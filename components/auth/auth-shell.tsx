import Link from "next/link"
import { ArrowLeft } from "lucide-react"
import { BrandLogo } from "@/components/app/brand-logo"
import { ThemeToggle } from "@/components/app/theme-toggle"
import { Button } from "@/components/ui/button"

/** Two-column auth layout: caption artwork on wide screens, form always first on phones. */
export function AuthShell({ title, description, children, footer }: { title: string; description: string; children: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <a href="#main-content" className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        본문으로 건너뛰기
      </a>
      <aside className="relative hidden overflow-hidden border-r border-border bg-black bg-cover bg-center lg:block" style={{ backgroundImage: "url('/cinematic-scene.png')" }} aria-hidden>
        <div className="absolute inset-0 bg-gradient-to-t from-black/85 via-black/30 to-black/10" />
        <div className="absolute inset-x-10 bottom-36 flex flex-col items-center gap-1.5 text-center text-xl font-semibold text-white [text-shadow:0_2px_6px_rgb(0_0_0/.8)]">
          <span className="rounded bg-black/75 px-2 py-0.5 text-base text-neutral-300">[따뜻한 바람이 불어온다]</span>
          <span className="rounded bg-black/75 px-2 py-0.5">[민지] 오늘은 조금 천천히 걸을까?</span>
        </div>
        <p className="absolute inset-x-10 bottom-10 text-lg text-white/85">모든 이야기는 누구에게나 열려 있어야 하니까.</p>
      </aside>

      <div className="flex flex-col">
        <header className="flex h-16 items-center gap-2 px-4 sm:px-8">
          <BrandLogo />
          <div className="ml-auto flex items-center gap-1">
            <ThemeToggle />
            <Button variant="ghost" nativeButton={false} render={<Link href="/" />}><ArrowLeft aria-hidden /> 홈</Button>
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className="flex outline-none flex-1 items-center justify-center px-4 py-10 sm:px-8">
          <div className="flex w-full max-w-sm flex-col gap-6">
            <div className="flex flex-col gap-1.5">
              <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
              <p className="text-sm text-muted-foreground">{description}</p>
            </div>
            {children}
            <div className="text-center text-sm text-muted-foreground">{footer}</div>
          </div>
        </main>
      </div>
    </div>
  )
}
