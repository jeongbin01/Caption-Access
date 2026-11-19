"use client"

import { useCallback, useEffect, useRef, useState } from "react"

export type PlaybackSource = { kind: "video"; src: string } | { kind: "demo"; duration: number }

export type PlaybackState = {
  time: number
  duration: number
  playing: boolean
  rate: number
  volume: number
  muted: boolean
  buffering: boolean
  error: string | null
}

const MEDIA_ERRORS: Record<number, string> = {
  1: "재생이 중단되었어요.",
  2: "네트워크 문제로 영상을 불러오지 못했어요.",
  3: "영상을 해석하지 못했어요. 파일이 손상되었을 수 있어요.",
  4: "이 브라우저에서 지원하지 않는 영상 형식이에요. MP4(H.264) 또는 WebM 파일을 사용해 주세요.",
}

/**
 * Unified playback clock for a real <video> element or a simulated demo timeline.
 * Time updates every animation frame while playing so captions stay in sync.
 */
export function usePlayback(source: PlaybackSource, initial: { time: number; rate: number; volume: number; muted: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [state, setState] = useState<PlaybackState>({
    time: initial.time,
    duration: source.kind === "demo" ? source.duration : 0,
    playing: false,
    rate: initial.rate,
    volume: initial.volume,
    muted: initial.muted,
    buffering: false,
    error: null,
  })
  const stateRef = useRef(state)
  useEffect(() => {
    stateRef.current = state
  })
  const patch = useCallback((next: Partial<PlaybackState>) => setState(previous => ({ ...previous, ...next })), [])

  // Frame loop while playing.
  useEffect(() => {
    if (!state.playing) return
    let frame = 0
    let last = performance.now()
    const tick = (now: number) => {
      if (source.kind === "demo") {
        const dt = ((now - last) / 1000) * stateRef.current.rate
        const next = Math.min(stateRef.current.time + dt, source.duration)
        setState(previous => ({ ...previous, time: next, playing: next < source.duration }))
      } else if (videoRef.current) {
        const t = videoRef.current.currentTime
        setState(previous => (Math.abs(previous.time - t) > 0.01 ? { ...previous, time: t } : previous))
      }
      last = now
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [state.playing, source])

  // Wire <video> events.
  useEffect(() => {
    if (source.kind !== "video") return
    const video = videoRef.current
    if (!video) return
    const s = stateRef.current
    video.playbackRate = s.rate
    video.volume = s.volume
    video.muted = s.muted
    const onMeta = () => {
      const duration = Number.isFinite(video.duration) ? video.duration : 0
      if (s.time > 0 && s.time < duration - 1) video.currentTime = s.time
      patch({ duration, error: null })
    }
    const handlers: [keyof HTMLMediaElementEventMap, () => void][] = [
      ["loadedmetadata", onMeta],
      ["durationchange", () => patch({ duration: Number.isFinite(video.duration) ? video.duration : 0 })],
      ["play", () => patch({ playing: true })],
      ["pause", () => patch({ playing: false, time: video.currentTime })],
      ["ended", () => patch({ playing: false, time: video.duration })],
      ["seeked", () => patch({ time: video.currentTime })],
      ["waiting", () => patch({ buffering: true })],
      ["playing", () => patch({ buffering: false })],
      ["canplay", () => patch({ buffering: false })],
      ["ratechange", () => patch({ rate: video.playbackRate })],
      ["volumechange", () => patch({ volume: video.volume, muted: video.muted })],
      ["error", () => patch({ error: MEDIA_ERRORS[video.error?.code ?? 0] ?? "영상을 재생할 수 없어요.", playing: false })],
    ]
    handlers.forEach(([event, handler]) => video.addEventListener(event, handler))
    return () => handlers.forEach(([event, handler]) => video.removeEventListener(event, handler))
  }, [source, patch])

  const play = useCallback(() => {
    if (source.kind === "video") {
      videoRef.current?.play().catch(() => patch({ error: "브라우저가 재생을 막았어요. 재생 버튼을 다시 눌러 주세요." }))
      return
    }
    setState(previous => ({ ...previous, playing: true, time: previous.time >= source.duration ? 0 : previous.time }))
  }, [source, patch])

  const pause = useCallback(() => {
    if (source.kind === "video") videoRef.current?.pause()
    else patch({ playing: false })
  }, [source, patch])

  const toggle = useCallback(() => (stateRef.current.playing ? pause() : play()), [play, pause])

  const seek = useCallback((time: number) => {
    const duration = stateRef.current.duration || (source.kind === "demo" ? source.duration : 0)
    const next = Math.min(Math.max(0, time), duration || 0)
    if (source.kind === "video" && videoRef.current) videoRef.current.currentTime = next
    patch({ time: next })
  }, [source, patch])

  const setRate = useCallback((rate: number) => {
    if (source.kind === "video" && videoRef.current) videoRef.current.playbackRate = rate
    patch({ rate })
  }, [source, patch])

  const setVolume = useCallback((volume: number) => {
    const v = Math.min(1, Math.max(0, volume))
    if (source.kind === "video" && videoRef.current) { videoRef.current.volume = v; videoRef.current.muted = v === 0 }
    patch({ volume: v, muted: v === 0 })
  }, [source, patch])

  const setMuted = useCallback((muted: boolean) => {
    if (source.kind === "video" && videoRef.current) videoRef.current.muted = muted
    patch({ muted })
  }, [source, patch])

  return { state, videoRef, play, pause, toggle, seek, setRate, setVolume, setMuted, clearError: () => patch({ error: null }) }
}
