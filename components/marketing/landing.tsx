import Link from "next/link"
import { ArrowRight, AudioLines, Captions, CheckCircle2, Clock3, FileText, HardDrive, Languages, LockKeyhole, Music2, Palette, ShieldCheck, Sparkles, UserRound, Volume2 } from "lucide-react"
import { CaptionPreview } from "@/components/captions/caption-preview"
import { PlanCards, PricingNotice } from "@/components/pricing/plan-cards"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { HeroDemo } from "./hero-demo"

const CC_KINDS = [
  { icon: UserRound, title: "누가 말하는지", sample: "[지훈] 오늘 무슨 일이 있었어?", copy: "화자 이름을 글자로 보여 줘요. 색은 보조 신호일 뿐이에요." },
  { icon: Volume2, title: "어떤 소리가 났는지", sample: "[문이 세게 닫히는 소리]", copy: "대사가 아닌 효과음과 환경음도 전해요." },
  { icon: Music2, title: "어떤 분위기인지", sample: "♪ 긴장감 있는 배경음악 ♪", copy: "배경음악의 분위기까지 담아요." },
]

const FEATURES: { icon: typeof Captions; title: string; copy: string; ready: boolean }[] = [
  { icon: Captions, title: "자막 스타일 맞춤 설정", copy: "글꼴, 크기, 배경, 위치, 화자 색을 원하는 대로.", ready: true },
  { icon: Palette, title: "무제한 UI 테마", copy: "대비 검사와 함께 나만의 색으로 화면을 바꿔요.", ready: true },
  { icon: FileText, title: "자막 스튜디오", copy: "편집, 타임라인, 품질 검사, SRT·VTT 내보내기.", ready: true },
  { icon: HardDrive, title: "업로드 없는 재생", copy: "내 영상과 자막 파일을 브라우저 안에서만 열어요.", ready: true },
  { icon: AudioLines, title: "AI 음성 인식·화자 분리", copy: "대사와 화자를 받아 적은 초안을 만들어요.", ready: false },
  { icon: Languages, title: "AI 번역·교정", copy: "검토한 뒤에만 반영되는 다국어 자막.", ready: false },
]

const PRIVACY = [
  { icon: HardDrive, title: "파일은 내 기기에", copy: "영상과 자막 파일을 서버로 보내지 않아요." },
  { icon: LockKeyhole, title: "AI는 동의한 뒤에만", copy: "연결 후에도 음성 트랙만, 동의한 뒤에 전송해요." },
  { icon: ShieldCheck, title: "결과는 내가 검토", copy: "AI 결과는 직접 확인한 뒤에만 자막에 반영돼요." },
]

export function Landing() {
  return (
    <>
      <section className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-x-0 -top-40 h-96 bg-[radial-gradient(ellipse_at_center,var(--accent),transparent_70%)] opacity-70" aria-hidden />
        <div className="relative mx-auto grid max-w-6xl items-center gap-10 px-4 pt-14 pb-16 sm:px-6 lg:grid-cols-[1fr_1.15fr] lg:px-8 lg:pt-20 lg:pb-24">
          <div className="flex flex-col gap-6">
            <Badge variant="outline" className="self-start">모두를 위한 CC 자막</Badge>
            <h1 className="text-4xl leading-tight font-semibold tracking-tight text-balance sm:text-5xl">
              소리가 들리지 않아도,
              <br />
              <span className="text-link">모든 이야기를 이해할 수 있도록.</span>
            </h1>
            <p className="max-w-lg text-lg text-muted-foreground">화자, 효과음, 음악까지 전하는 자막을 내 눈에 가장 편한 모습으로 보세요.</p>
            <div className="flex flex-wrap gap-3">
              <Button size="lg" nativeButton={false} render={<Link href="/dashboard" />}>바로 시작하기 <ArrowRight aria-hidden /></Button>
              <Button size="lg" variant="outline" nativeButton={false} render={<Link href="/settings/captions" />}>자막 스타일 만들기</Button>
            </div>
            <p className="text-sm text-muted-foreground">가입 없이 바로 쓸 수 있어요. 설정은 이 브라우저에 저장돼요.</p>
          </div>
          <HeroDemo />
        </div>
      </section>

      <section aria-labelledby="cc-heading" className="border-y border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-16 sm:px-6 lg:px-8">
          <SectionHeading id="cc-heading" kicker="Closed Captions" title="자막은 대사만이 아니에요" description="CC 자막은 들리지 않는 소리의 맥락까지 글로 전해요." />
          <ul className="grid gap-4 md:grid-cols-3">
            {CC_KINDS.map(({ icon: Icon, title, sample, copy }) => (
              <li key={title} className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-5">
                <span className="flex size-10 items-center justify-center rounded-lg bg-accent text-accent-foreground" aria-hidden><Icon className="size-5" /></span>
                <h3 className="font-semibold">{title}</h3>
                <p className="rounded-lg bg-black px-3 py-2 text-center font-medium text-white">{sample}</p>
                <p className="text-sm text-muted-foreground">{copy}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section id="features" aria-labelledby="features-heading" className="scroll-mt-20">
        <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-16 sm:px-6 lg:px-8">
          <SectionHeading id="features-heading" kicker="Features" title="지금 쓸 수 있는 것과 준비 중인 것" description="되는 기능과 연결 전 기능을 분명히 구분해 알려 드려요." />
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, copy, ready }) => (
              <li key={title} className="flex gap-4 rounded-2xl border border-border bg-card p-5">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground" aria-hidden><Icon className="size-5" /></span>
                <div className="flex min-w-0 flex-col gap-1.5">
                  <h3 className="font-semibold">{title}</h3>
                  <p className="text-sm text-muted-foreground">{copy}</p>
                  <span className="mt-1 flex items-center gap-1.5 text-xs font-medium">
                    {ready ? <CheckCircle2 className="size-3.5 text-link" aria-hidden /> : <Clock3 className="size-3.5 text-muted-foreground" aria-hidden />}
                    {ready ? "지금 사용 가능" : "서버 연결 후 제공"}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section id="personalize" aria-labelledby="personalize-heading" className="scroll-mt-20 border-y border-border bg-surface">
        <div className="mx-auto grid max-w-6xl items-start gap-10 px-4 py-16 sm:px-6 lg:grid-cols-[0.8fr_1.2fr] lg:px-8">
          <div className="flex flex-col gap-5">
            <SectionHeading id="personalize-heading" kicker="Personalize" title="내 눈에 맞는 자막" description="장면과 자막 종류를 바꿔 가며 지금 내 스타일의 가독성을 확인해 보세요." />
            <ul className="flex flex-col gap-2 text-sm">
              {["프리셋 6종과 이름 붙여 저장하는 스타일", "장면 밝기를 고려한 가독성 검사", "영상마다 따로 기억하는 자막 위치"].map(item => (
                <li key={item} className="flex items-start gap-2"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-link" aria-hidden />{item}</li>
              ))}
            </ul>
            <Button className="self-start" nativeButton={false} render={<Link href="/settings/captions" />}>자막 설정 열기 <ArrowRight aria-hidden /></Button>
          </div>
          <CaptionPreview />
        </div>
      </section>

      <section id="privacy" aria-labelledby="privacy-heading" className="scroll-mt-20">
        <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-16 sm:px-6 lg:px-8">
          <SectionHeading id="privacy-heading" kicker="Privacy" title="내 영상은 내 기기에" description="필요한 것만, 동의한 뒤에만 보내요." />
          <ul className="grid gap-4 md:grid-cols-3">
            {PRIVACY.map(({ icon: Icon, title, copy }) => (
              <li key={title} className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-5">
                <Icon className="size-5 text-link" aria-hidden />
                <h3 className="font-semibold">{title}</h3>
                <p className="text-sm text-muted-foreground">{copy}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section aria-labelledby="plans-heading" className="border-t border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-16 sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <SectionHeading id="plans-heading" kicker="Pricing" title="요금제" description="감상과 편집은 무료, AI 기능은 필요한 만큼." />
            <Button variant="outline" nativeButton={false} render={<Link href="/pricing" />}>요금제 자세히 보기 <ArrowRight aria-hidden /></Button>
          </div>
          <PricingNotice />
          <PlanCards />
        </div>
      </section>

      <section aria-labelledby="cta-heading" className="relative overflow-hidden">
        <div className="mx-auto flex max-w-3xl flex-col items-center gap-5 px-4 py-20 text-center sm:px-6">
          <Sparkles className="size-6 text-link" aria-hidden />
          <h2 id="cta-heading" className="text-3xl font-semibold tracking-tight text-balance sm:text-4xl">이야기를 놓치지 않도록, 지금 시작하세요.</h2>
          <p className="text-muted-foreground">가입 없이 바로 자막 스타일을 만들고 영상을 볼 수 있어요.</p>
          <Button size="lg" nativeButton={false} render={<Link href="/dashboard" />}>바로 시작하기 <ArrowRight aria-hidden /></Button>
        </div>
      </section>
    </>
  )
}

function SectionHeading({ id, kicker, title, description }: { id: string; kicker: string; title: string; description: string }) {
  return (
    <div className="flex max-w-2xl flex-col gap-2">
      <p className="text-xs font-semibold tracking-[0.14em] text-link uppercase">{kicker}</p>
      <h2 id={id} className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h2>
      <p className="text-muted-foreground">{description}</p>
    </div>
  )
}
