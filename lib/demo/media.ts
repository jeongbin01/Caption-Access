/**
 * DEMO DATA — sample titles and hand-written caption scripts.
 * No real video files ship with the project: demo titles play a simulated
 * 2-minute timeline over a still image so caption timing and styling can be tested.
 * Users can open their own local video files for real playback.
 */
import type { CaptionTrack, Cue, CueKind } from "@/lib/captions/types"

export type DemoMedia = {
  id: string
  title: string
  category: string
  year: string
  /** Original runtime label shown in the library (the demo timeline is shorter). */
  runtimeLabel: string
  image: string
  /** Seconds of the simulated demo timeline. */
  demoDuration: number
  tracks: CaptionTrack[]
}

type Line = [start: number, end: number, kind: CueKind, text: string, speaker?: string]

const toCues = (prefix: string, lines: Line[]): Cue[] =>
  lines.map(([start, end, kind, text, speaker], index) => ({ id: `${prefix}-${index}`, start, end, kind, text, ...(speaker ? { speaker } : {}) }))

const DRAMA_KO: Line[] = [
  [0.5, 4, "music", "잔잔한 파도 소리와 피아노 선율"],
  [4.5, 7.5, "dialogue", "오늘 무슨 일이 있었어?", "지훈"],
  [8, 10.5, "dialogue", "아무것도 아니야.", "민지"],
  [11, 13, "effect", "문이 세게 닫히는 소리"],
  [13.5, 17, "dialogue", "아무것도 아닌 얼굴이 아닌데.\n말해 줘, 기다릴게.", "지훈"],
  [17.5, 20, "effect", "멀리서 갈매기 우는 소리"],
  [20.5, 24, "dialogue", "그냥… 조금 천천히 걷고 싶었어.", "민지"],
  [24.5, 27, "dialogue", "그럼 같이 천천히 걷자.", "지훈"],
  [27.5, 31, "music", "따뜻한 현악기 선율이 점점 커진다"],
  [32, 35, "effect", "사람들이 웃는 소리"],
  [35.5, 39, "dialogue", "저기 봐, 노을이 바다에 닿았어.", "민지"],
  [39.5, 42.5, "dialogue", "너랑 이 장면을 꼭 같이 보고 싶었어.", "지훈"],
  [43, 46, "effect", "휴대폰 진동이 울린다"],
  [46.5, 50, "dialogue", "잠깐만, 엄마한테서 온 전화야.", "민지"],
  [50.5, 53, "effect", "파도가 발밑까지 밀려온다"],
  [53.5, 57, "dialogue", "괜찮아? 표정이 좀 어두워졌어.", "지훈"],
  [57.5, 61, "dialogue", "응, 괜찮아. 오늘은 그냥 여기 있고 싶어.", "민지"],
  [61.5, 65, "music", "긴장감 있는 배경음악"],
  [65.5, 68, "effect", "자동차 경적이 길게 울린다"],
  [68.5, 72, "dialogue", "우리, 내일도 여기 올까?", "지훈"],
  [72.5, 75, "dialogue", "내일도, 그다음 날도.", "민지"],
  [76, 80, "music", "피아노 선율이 잦아든다"],
  [81, 84, "effect", "바람에 깃발이 펄럭이는 소리"],
  [85, 89, "dialogue", "고마워. 오늘 내 얘기 들어줘서.", "민지"],
  [89.5, 93, "dialogue", "언제든지. 그게 내가 여기 있는 이유야.", "지훈"],
  [94, 98, "music", "엔딩 테마가 흐른다"],
  [100, 104, "effect", "고요한 파도 소리"],
]

const DRAMA_EN: Line[] = [
  [0.5, 4, "music", "Gentle waves and a soft piano melody"],
  [4.5, 7.5, "dialogue", "What happened today?", "Jihun"],
  [8, 10.5, "dialogue", "Nothing.", "Minji"],
  [11, 13, "effect", "Door slams shut"],
  [13.5, 17, "dialogue", "That doesn't look like nothing.\nTell me, I'll wait.", "Jihun"],
  [17.5, 20, "effect", "Seagulls crying in the distance"],
  [20.5, 24, "dialogue", "I just… wanted to walk a little slower.", "Minji"],
  [24.5, 27, "dialogue", "Then let's walk slowly together.", "Jihun"],
  [27.5, 31, "music", "Warm strings swell"],
  [32, 35, "effect", "People laughing"],
  [35.5, 39, "dialogue", "Look, the sunset is touching the sea.", "Minji"],
  [39.5, 42.5, "dialogue", "I really wanted to see this with you.", "Jihun"],
  [43, 46, "effect", "Phone vibrates"],
  [46.5, 50, "dialogue", "Hold on, it's my mom calling.", "Minji"],
  [50.5, 53, "effect", "Waves wash up to our feet"],
  [53.5, 57, "dialogue", "Are you okay? You look upset.", "Jihun"],
  [57.5, 61, "dialogue", "Yeah, I'm fine. I just want to stay here today.", "Minji"],
  [61.5, 65, "music", "Tense background music"],
  [65.5, 68, "effect", "A long car horn"],
  [68.5, 72, "dialogue", "Should we come back tomorrow?", "Jihun"],
  [72.5, 75, "dialogue", "Tomorrow, and the day after.", "Minji"],
  [76, 80, "music", "Piano fades out"],
  [81, 84, "effect", "Flags flapping in the wind"],
  [85, 89, "dialogue", "Thank you for listening to me today.", "Minji"],
  [89.5, 93, "dialogue", "Anytime. That's why I'm here.", "Jihun"],
  [94, 98, "music", "Ending theme plays"],
  [100, 104, "effect", "Quiet waves"],
]

const DOC_KO: Line[] = [
  [0.5, 4, "music", "낮게 깔리는 앰비언트 사운드"],
  [4.5, 9, "dialogue", "새벽 다섯 시, 도시는 아직 숨을 고르고 있다.", "내레이터"],
  [9.5, 12, "effect", "첫 지하철이 역으로 들어오는 소리"],
  [12.5, 17, "dialogue", "가장 먼저 불을 켜는 곳은 시장 골목의 작은 빵집이다.", "내레이터"],
  [17.5, 20, "effect", "오븐 문이 열리는 소리"],
  [20.5, 24, "dialogue", "이 시간이 제일 좋아요. 아무도 재촉하지 않거든요.", "제빵사"],
  [24.5, 28, "music", "경쾌한 기타 연주"],
  [28.5, 33, "dialogue", "해가 뜨면 고요는 순식간에 사라진다.", "내레이터"],
  [33.5, 36, "effect", "자전거 벨 소리와 사람들의 발걸음"],
  [36.5, 41, "dialogue", "그러나 소리가 사라진 자리에도 이야기는 남는다.", "내레이터"],
  [42, 46, "music", "현악 사중주가 시작된다"],
  [47, 52, "dialogue", "도시를 듣는다는 건, 결국 사람을 보는 일이다.", "내레이터"],
  [53, 56, "effect", "멀리서 아이들이 웃는 소리"],
  [57, 61, "music", "음악이 서서히 잦아든다"],
]

const IMAGES = {
  wave: "https://images.unsplash.com/photo-1518837695005-2083093ee35b?auto=format&fit=crop&w=1600&q=80",
  city: "https://images.unsplash.com/photo-1519501025264-65ba15a82390?auto=format&fit=crop&w=1600&q=80",
  summer: "https://images.unsplash.com/photo-1470252649378-9c29740c9fa8?auto=format&fit=crop&w=1600&q=80",
  moon: "https://images.unsplash.com/photo-1519608487953-e999c86e7455?auto=format&fit=crop&w=1600&q=80",
}

export const DEMO_MEDIA: DemoMedia[] = [
  {
    id: "waves-end",
    title: "파도 끝의 우리",
    category: "드라마",
    year: "2025",
    runtimeLabel: "1시간 42분",
    image: IMAGES.wave,
    demoDuration: 108,
    tracks: [
      { id: "ko", language: "ko", label: "한국어 (CC)", cues: toCues("we-ko", DRAMA_KO) },
      { id: "en", language: "en", label: "English (CC)", cues: toCues("we-en", DRAMA_EN) },
    ],
  },
  {
    id: "quiet-city",
    title: "고요한 도시",
    category: "다큐멘터리",
    year: "2024",
    runtimeLabel: "58분",
    image: IMAGES.city,
    demoDuration: 64,
    tracks: [{ id: "ko", language: "ko", label: "한국어 (CC)", cues: toCues("qc-ko", DOC_KO) }],
  },
  {
    id: "summer-portrait",
    title: "여름의 초상",
    category: "단편 영화",
    year: "2025",
    runtimeLabel: "24분",
    image: IMAGES.summer,
    demoDuration: 108,
    tracks: [{ id: "ko", language: "ko", label: "한국어 (CC)", cues: toCues("sp-ko", DRAMA_KO) }],
  },
  {
    id: "under-moonlight",
    title: "달빛 아래서",
    category: "영화",
    year: "2023",
    runtimeLabel: "2시간 08분",
    image: IMAGES.moon,
    demoDuration: 108,
    tracks: [
      { id: "ko", language: "ko", label: "한국어 (CC)", cues: toCues("um-ko", DRAMA_KO) },
      { id: "en", language: "en", label: "English (CC)", cues: toCues("um-en", DRAMA_EN) },
    ],
  },
]

export const findDemoMedia = (id: string) => DEMO_MEDIA.find(media => media.id === id)

/** Short sample used by caption settings previews. */
export const PREVIEW_SAMPLES: Record<"dialogue" | "multi" | "effect" | "music" | "long", Cue[]> = {
  dialogue: [{ id: "p1", start: 0, end: 1, kind: "dialogue", speaker: "지훈", text: "오늘 무슨 일이 있었어?" }],
  multi: [
    { id: "p2", start: 0, end: 1, kind: "dialogue", speaker: "지훈", text: "오늘 무슨 일이 있었어?" },
    { id: "p3", start: 0, end: 1, kind: "dialogue", speaker: "민지", text: "아무것도 아니야." },
  ],
  effect: [
    { id: "p4", start: 0, end: 1, kind: "effect", text: "문이 세게 닫히는 소리" },
    { id: "p5", start: 0, end: 1, kind: "dialogue", speaker: "민지", text: "…무슨 소리야?" },
  ],
  music: [{ id: "p6", start: 0, end: 1, kind: "music", text: "긴장감 있는 배경음악" }],
  long: [{ id: "p7", start: 0, end: 1, kind: "dialogue", speaker: "내레이터", text: "새벽 다섯 시, 도시는 아직 숨을 고르고 있다.\n가장 먼저 불을 켜는 곳은 시장 골목의 작은 빵집이다." }],
}
