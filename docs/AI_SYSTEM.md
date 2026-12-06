# AI 시스템

모든 AI 처리는 이 서버(worker 컨테이너) 안에서 실행됩니다. 원본 영상·음성은 외부 AI 서비스로 보내지 않습니다.

- 최종 상태: **v1.0(STEP 09 최종 점검 완료, AI 영역 전체 PASS, 2026-12-05)**. STEP 09에서는 AI 코드·모델·설정을 바꾸지 않았고, 실제 실행으로 다시 확인만 했습니다(아래 "STEP 09 최종 확인").

## 구성 (최종, STEP 07·08 반영)

| 단계 | 구현 | 모델 | 라이선스 | 상태 |
|---|---|---|---|---|
| 음성 추출 | FFmpeg → mono 16 kHz WAV (`app/ai/audio.py`) | - | LGPL/GPL (FFmpeg) | 완료 |
| 음성 인식 | faster-whisper 1.2.1 + CTranslate2 4.9.1 (`app/ai/providers/whisper.py`) | `Systran/faster-whisper-small`, CPU int8 | MIT | 완료 |
| 음성 구간 감지 | faster-whisper 내장 Silero VAD (onnxruntime 1.32) | silero_vad | MIT | 완료 |
| 자막 분할 | 단어 타임스탬프 기반 문장·길이 분할 (`app/ai/captions.py`) | - | - | 완료 |
| 화자 분리 | sherpa-onnx 2.0.3 (`app/ai/diarization.py`, 자식 프로세스에서 실행, 매핑 `app/ai/speakers.py`) | pyannote segmentation-3.0 ONNX + 3D-Speaker ERes2Net base | Apache-2.0 / MIT (CNRS) / Apache-2.0 | 완료 |
| 효과음 | sherpa-onnx 2.0.3 AudioTagging (`app/ai/sound_events.py`) | CED-tiny int8 (AudioSet 527개 소리 종류) | Apache-2.0 (mispeech/ced-tiny) | 완료 |
| 음악 | 효과음과 같은 분석 결과를 재사용 (`app/ai/music.py`) | CED-tiny int8 (새 모델 없음) | Apache-2.0 | 완료 |
| CC 자막 통합 | `app/ai/fusion.py` + 품질 검증 `app/ai/caption_quality.py` | - (모델 실행 없음) | - | 완료 |

## 화자 분리 (STEP 02)

- 같은 파일 안의 목소리를 구분하는 기능입니다. 결과는 `SPEAKER_01`, `SPEAKER_02` …처럼 처음 등장한 순서로 붙고, `caption_cues.speaker`에 저장됩니다.
  음성만으로 신원, 이름, 성별 등을 추정하지 않습니다.
- 화자 수는 자동으로 추정합니다(클러스터링 임계값 `DIARIZATION_THRESHOLD=0.6`). `DIARIZATION_NUM_SPEAKERS`로 고정할 수도 있습니다.
- 매핑은 단어 단위입니다. 단어마다 가장 많이 겹치는 화자 구간을 고르고, 문장 중간에 화자가 바뀌면 자막을 나눕니다(짧은 조각은 나누지 않음).
- 화자가 불확실하거나 화자 구간이 없는 자막은 `speaker_uncertain`으로, 두 사람이 동시에 말하는 자막은 `overlap`으로 표시합니다. 둘 다 `needs_review`가 됩니다.
  어떤 자막도 지우지 않습니다.
- 화자 분리가 실패해도 음성 자막은 그대로 저장합니다. 이때 결과는 `partial: true`가 되고, 화자 분리 사용량만 해제하며 음성 인식 사용량은 정산합니다.
- 결과 형식: `ai_job_results.payload = {"cues": [...], "stages": {"transcription": {...}, "diarization": {...}}}`.
  API(`GET /ai/jobs/{id}/result`)는 `items`, `stages`, `partial`을 돌려줍니다. 이전 형식(배열)도 그대로 읽습니다.

### 모델 비교 (2026-12-02 실측, 테스트 파일 9개)

| 화자 임베딩 | 라이선스 | 평균 DER(collar 0.25s) | 화자 수 정답 | 실제 사람 3인 DER | 메모리(엔진 1개) | RTF |
|---|---|---|---|---|---|---|
| **3D-Speaker ERes2Net base @0.6 (선택)** | Apache-2.0 (상업적 이용 가능) | 0.189 | 7/9 | 0.08 (혼동 0) | 약 390MB | 0.27 |
| WeSpeaker ResNet34 @0.4 | VoxCeleb 연구용 조건 (불명확) | 0.174 | 7/9 | 0.08 (혼동 0) | 약 220MB | 0.26 |

선택 이유: 품질은 거의 같고(차이는 1개 케이스), 라이선스가 명확합니다. WeSpeaker는 비교용으로만 받았고 운영 기본값으로 쓰지 않습니다.
테스트 세트가 작아서 임계값 0.6은 실제 녹음으로 다시 확인해야 합니다.

알려진 한계: Windows TTS의 두 목소리(Zira, Heami)는 발화 사이 간격이 0.5초 이하이면 두 모델 모두 한 화자로 합쳤습니다(분할 모델 단계의 한계).
실제 서로 다른 사람(LibriVox 낭독자 3명)은 정확히 구분했습니다.

## 효과음 인식 (STEP 03)

- CED-tiny는 2초 구간을 0.5초씩 옮기며 소리 종류별 점수를 매깁니다. 시간 경계는 각 구간의 가운데 0.5초를 기준으로 정하므로 오차는 약 ±1초입니다.
- `SOUND_CLASSES`에 정의한 36개 효과음만 자막으로 만듭니다. 각 효과음은 AudioSet 소리 이름 1개 이상에 대응하며, 모델의 소리 목록에 있는 이름만 사용합니다.
  말소리, 노래, 음악 종류는 효과음에 연결하지 않습니다(음악은 아래 STEP 04).
- 점수 정책: 0.2 이상이면 감지하고, 0.45 미만이면 `needs_review`로 표시합니다. 점수는 모델 출력값이며 맞을 확률이 아닙니다.
  같은 효과음이 이어지면 합치고(간격 1초, 비·바람처럼 계속되는 소리는 2초), 계속되는 소리는 2초보다 짧으면 버립니다.
- 자막 문구는 들린 소리만 적습니다(예: "문 소리"). 원인은 추측하지 않습니다(예: 경찰 사이렌도 "사이렌 소리").
- 저장 형식: `kind="effect"`, `text`(작업 언어, 대괄호 없음), `labels{ko,en}`, `sound_key`, `source_class`(AudioSet 이름), `confidence`(점수), `needs_review`, `source="sound-event"`, `model`.
- 효과음 분석이 실패해도 음성 자막과 화자 결과는 그대로 저장합니다(부분 성공). 효과음만 요청하면 음성 인식을 실행하지 않습니다.
- AudioSet 소리 이름(ontology)의 라이선스는 CC BY-SA 4.0입니다. 자막 문구는 직접 작성했습니다.

### 모델 비교 (2026-12-02 실측, 테스트 파일 22개, 기준 이벤트 26개)

| 모델 | 라이선스 | 런타임 | 최고 F1 (임계값) | 정밀도/재현율 | 오탐 | 메모리 | 속도(재생 시간 대비) |
|---|---|---|---|---|---|---|---|
| **CED-tiny (선택)** | Apache-2.0 | 기존 sherpa-onnx | **0.81 (0.2)** | 0.81 / 0.81 | 6 | 프로세스 93MB | 0.03배 |
| CED-mini | Apache-2.0 | 기존 sherpa-onnx | 0.78 (0.3) | 0.83 / 0.73 | 5 | 100MB | 0.05배 |
| YAMNet TFLite | Apache-2.0 (파일에 내장) | 새 패키지 ai-edge-litert (설치 후 134MB) | 0.66 (0.3) | 0.64 / 0.69 | 12 | 75MB | 0.01배 |

음성만 있는 파일, 배경 소음, 무음에서는 세 모델 모두 효과음을 만들지 않았습니다(오탐 0).
감지하지 못한 것: 합성 전화벨 2개, 실제 문 소리 1개(연속 재생 파일 안의 같은 문 소리 1개 포함), 말소리 아래에 섞인 웃음소리 1개.

## 음악 인식 (STEP 04)

- 새 모델을 설치하지 않았습니다. CED-tiny가 효과음용으로 매기는 점수에 AudioSet `Music`과 악기 점수가 이미 들어 있어,
  작업 하나에서 모델을 **한 번만** 실행하고(`Tagging`) 효과음과 음악을 각각 뽑습니다. 둘 다 요청해도 추론 시간·메모리는 늘지 않습니다.
- 판정: 2초 구간의 `Music` 점수가 0.3 이상이면 음악 구간입니다. 1.5초 이하의 끊김은 이어 붙이고(말소리 아래 배경음악의 점수 흔들림),
  3초보다 짧은 구간은 버립니다(버저·사이렌 등의 한 구간짜리 튐). 구간 평균 점수가 0.5 미만이면 `needs_review`입니다.
- 시간 정확도: 시작·종료는 구간(0.5초 간격, 2초 길이) 단위라 약 ±1초입니다. 샘플 단위로 정확하다고 표시하지 않습니다.
- 자막 문구: 기본은 "음악이 흐름 / Music playing"입니다. 악기는 피아노·기타·바이올린·드럼만, 구간 전체에서 해당 악기 점수 평균이
  0.4 이상이고 다른 악기보다 0.2 이상 높을 때만 "피아노 연주"처럼 바꿉니다. 시작·종료 문구("음악 시작/종료")는 `markers`에 함께 저장하고,
  자막에 어떻게 쓸지는 STEP 05에서 정합니다.
- 배경음악: 같은 구간의 30% 이상에서 말소리 점수가 0.3 이상이면 `background_candidate`로 표시만 합니다. 자막 문구는 바꾸지 않습니다
  (배경음악인지는 편집자가 정합니다). AudioSet `Background music` 클래스는 실제 음원에서 0.04 이하라 쓰지 않습니다.
- 쓰지 않는 것: 오케스트라·전자음악(점수 0.18~0.42로 불안정), 노래·보컬(실제 노래 파일에서 0.14~0.26), 곡 제목·가수·장르·분위기.
- 저장 형식: `kind="music"`, `text`, `labels{ko,en}`, `markers{start,end}`, `music_key`, `source_class="Music"`, `instrument_class`,
  `instrument_score`, `background_candidate`, `background_labels`, `confidence`(구간 평균 점수), `peak_score`, `needs_review`,
  `source="music-detection"`, `model`, `model_version`(sherpa-onnx 변환본 날짜). DB 구조는 바꾸지 않았습니다(`music-description` 기능,
  `caption_cues.kind='music'`은 처음부터 있음).
- 실패 처리: 모델 실행 자체가 실패하면 효과음·음악 단계가 함께 실패하고, 점수에서 음악을 뽑는 단계만 실패하면 음악만 실패합니다.
  어느 경우든 음성·화자·(가능하면) 효과음 결과는 저장되고 실패한 기능의 사용량만 해제됩니다. 음악만 요청하면 음성 인식을 실행하지 않습니다.
- 설정: `MUSIC_THRESHOLD`(0.3), `MUSIC_REVIEW_BELOW`(0.5), `MUSIC_MIN_SECONDS`(3), `MUSIC_MERGE_GAP`(1.5). `SOUND_PROVIDER=none`이면 음악도 꺼집니다.

### 검증 (2026-12-02 실측, 테스트 파일 31개, 정답 음악 구간 21개)

음원: Wikimedia Commons CC0·퍼블릭 도메인 12곡(피아노 2, 기타 2, 바이올린, 드럼, 오케스트라, 미 해군 군악대, 신시사이저, 8비트 게임 음악,
노래 2). 말소리는 STEP 01 Windows TTS, 효과음·음성·무음·소음은 STEP 03 파일을 재사용했습니다. 합성 파일은 사인파 멜로디 1개뿐입니다.

| 설정 | 찾은 구간 | 오탐 | 정밀도/재현율/F1 | 프레임 IoU | 시작 오차 평균/최대 | 종료 오차 평균/최대 |
|---|---|---|---|---|---|---|
| 0.2~0.3, 최소 2~4초 | 21/21 | 0 | 1.00/1.00/1.00 | 0.89 | 0.70 / 1.00초 | 0.71 / 1.01초 |
| 0.4 | 21/21 (구간이 쪼개짐) | 0 | 1.00/1.00/1.00 | 0.85 | 0.83 / 2.25초 | 0.95 / 5.75초 |
| 0.5 | 21/21 (더 쪼개짐) | 0 | 1.00/1.00/1.00 | 0.78 | 0.85 / 3.25초 | 1.24 / 5.75초 |

- 악기 이름이 붙은 6구간(피아노, 기타 2, 바이올린 2, 드럼)은 모두 맞았습니다. 두 번째 피아노 곡(점수 0.29)은 "음악이 흐름"으로 남았습니다.
- 말소리 + 배경음악 3개 파일은 모두 `background_candidate`, 음악만 있는 파일은 0개였습니다. 그중 2개는 점수가 낮아 `needs_review`입니다.
- 무음·소음·말소리·빗소리·새소리·사이렌·박수·타자·버저·전화벨·경보음 13개 파일에서 음악 자막 0개.
- 테스트 세트가 작고 대부분 깨끗한 음원입니다. 실제 영상(낮은 음량의 배경음악, 잡음)에서는 다시 확인해야 합니다.

## CC 자막 통합 (STEP 05)

모든 단계가 끝나면 워커가 단계별 결과(`payload.cues`, API의 `items`)를 하나의 CC 자막 제안(`payload.captions`)으로
합치고 품질을 검사합니다. 모델은 다시 실행하지 않습니다. 단계별 원본은 그대로 남기므로 통합에 실패해도 잃는 것이 없고,
저장된 원본으로 언제든 같은 결과를 다시 만들 수 있습니다(자막 id는 내용에서 계산: 같은 입력 → 같은 id).

- 시간: 초 단위 밀리초 반올림(`start`, `end`, `start_ms`, `end_ms`), 0~미디어 길이로 자르고(`clamped` 표시) 정렬은
  (시작, 종류, 끝, id) 순서로 고정합니다.
- 화자: `SPEAKER_01` → "화자 1" / "Speaker 1". 목소리를 구분할 뿐 누구인지는 추정하지 않습니다. 화자 전환에서의 분리는 STEP 02가 이미 합니다.
- 동시 발생: 음성·효과음·음악·겹친 발화를 모두 별도 자막으로 유지합니다. 대사와 소리 자막의 겹침은 의도된 것(`overlap_intentional`, info)입니다.
- 효과음: 같은 효과음이 1초 안에 다시 나오면 하나로 합치고(`merged_events`), 화면 표시는 1~6초로 맞춥니다.
  감지된 실제 구간은 `event_start`/`event_end`에 남깁니다(짧은 효과음 보존, 긴 빗소리는 한 번만 표시).
- 음악: 6초 미만 구간은 "[음악이 흐름]" 하나, 그 이상은 시작 자막("[음악 시작]" 또는 "[피아노 연주]" 같은 악기)과
  "[음악 종료]"를 2.5초씩 만듭니다. 중간에 같은 문구를 반복하지 않습니다. 같은 구간은 `segment_id`로 묶입니다.
- 표시 문구(`display_text`): `[화자 1] 안녕하세요.`, `[박수 소리]`, `[음악 시작]`. `text`는 괄호·화자 없이 저장합니다(`caption_cues.text` 규칙).
- 점수: 모델마다 따로 둡니다(`confidence` + `score_type`: `word_probability`, `tagging_score`). 서로 다른 모델 점수를 평균하지 않습니다.
- 자막 항목: `id`, `track_id`(적용 전 null, STEP 06에서 채움), 시간, `kind`(`dialogue`/`effect`/`music` = 요청서의 speech/sound/music),
  `text`, `display_text`, `speaker`, `confidence`, `score_type`, `source`, `model`, `model_version`, `review_status`(`auto`/`needs_review`),
  `review_reasons`, `issues`. DB 구조는 바꾸지 않았습니다. 사용자 자막(`caption_cues`)은 건드리지 않습니다.

### 품질 검증

스튜디오(`lib/studio/quality.ts`)와 같은 기준입니다. 언어별 기준은 설정으로 바꿀 수 있습니다.

| 수준 | 항목 |
|---|---|
| error (적용 불가) | 빈 자막, 잘못된 시간(음수, 역전, 미디어 길이 초과) |
| warning | 너무 짧음(0.7초 미만), 너무 김(7초 초과), 읽기 속도(한국어 12자/초, 영어 17자/초), 글자 수(32 / 84자), 같은 화자 자막 겹침, 1초 안의 같은 내용 반복, 화자 분리를 했는데 화자 없음 |
| review | 음성 점수 낮음(0.6 미만), 화자 불확실, 다른 화자와 동시 발화, 불확실한 효과음, 불확실한 음악 |
| info | 대사와 소리 자막의 의도된 겹침, 다른 화자의 겹친 발화, 미디어 길이에 맞춘 시간 조정 |

### 결과와 실패

- `summary.result`: `complete`(모든 단계 성공), `partial`(일부 단계 실패, `failed_stages`), `empty`(모두 성공했지만 감지 결과 없음).
- 요청한 단계가 **모두** 실패하면 작업 자체를 `failed`로 끝냅니다(빈 제안을 만들지 않음).
- 통합 엔진 오류는 `stages.captions`에 `caption_fusion_failed`로 남기고 단계별 원본은 저장합니다.
- 실패한 기능만 다시 돌리는 재시도는 아직 없습니다(작업 전체 재시도). 원본이 단계별로 저장되어 있어 나중에 단계 단위 재시도로 넓힐 수 있습니다.
- API: `GET /ai/jobs/{id}`에 `stage`(preparing, extracting, 각 기능, captions, saving; 실제 진행률로 계산),
  `GET /ai/jobs/{id}/result`에 `captions`, `quality`, `summary`(종류별 수, 화자 수, 검토 수, 오류·경고 수)가 추가됐습니다.
  기존 필드(`items`, `stages`, `partial` …)는 그대로입니다.

## 처리 흐름

`POST /api/v1/projects/{id}/ai/jobs`(권한·동의·활성 작업 1개 확인) → Redis 큐 → Celery `ai.process_job`(Worker 1개, 동시 처리 1개):

1. 작업 점유: `claim()`이 행 잠금으로 `queued → processing`(attempts +1). 이미 다른 상태면 `skipped`(중복 메시지 무시).
2. Storage에서 원본을 임시 폴더(`/tmp/ai-{작업 id}-*`)로 받기 → FFmpeg로 mono 16kHz WAV 추출. 입력 형식은 검증된 확장자로 고정하고(`-f`, `-protocol_whitelist file`), 최대 길이는 **실제 디코딩된 길이**로 검사합니다(STEP 08).
3. 사용량 예약(기능별 `reserved`).
4. 음성 인식(faster-whisper small, Silero VAD, 단어 타임스탬프) → `malloc_trim`
5. 화자 분리(**자식 프로세스**, pyannote seg 3.0 + 3D-Speaker) → `malloc_trim`
6. 태깅 1회(CED-tiny) → 효과음·음악을 같은 점수에서 추출
7. CC 자막 통합(`fusion.py`)과 품질 검증(`caption_quality.py`)
8. `ai_job_results`에 **검토용 제안** 저장(`needs-review`) → 사용량 정산(`settled`) → 임시 폴더 삭제 → `malloc_trim`

제안은 사용자가 적용하기 전까지 `caption_cues`를 바꾸지 않습니다. 결과 조회: `GET /api/v1/ai/jobs/{id}/result`.

- 진행률: 실제 디코딩·처리 위치입니다. 타이머로 만든 값이 아닙니다. 진행률을 저장할 때 heartbeat도 함께 갱신합니다.
- 무음: VAD가 음성을 찾지 못하면 자막 0개로 끝납니다. 자막을 지어내지 않습니다.
- 점수: `confidence`는 단어 확률의 평균인 **모델 점수**이며 정확도가 아닙니다. 0.6 미만이면 `needs_review`로 표시합니다.
- 단계별 처리 시간은 Worker 로그에 `AI job id=… timings download=… transcription=… total=…` 한 줄로 남습니다(결과에는 넣지 않음).

## 화자 분리 자식 프로세스 (STEP 07)

- sherpa-onnx는 진행 콜백에서 중단을 요청해도 추론을 멈추지 않고, 세그멘테이션 중에는 콜백도 오지 않습니다. 그래서 실행 중 취소가 16분 51초 동안 반영되지 않았습니다.
- 지금은 Worker가 `python -m app.ai.diarization`을 자식으로 띄우고, 자식이 진행률·결과를 표준 출력으로 보냅니다.
  부모는 최소 1초마다 취소·시간 초과를 확인하고, 해당되면 자식을 `kill`합니다.
- 결과는 같은 프로세스에서 실행할 때와 같습니다(해시 일치). 비용은 작업당 모델 로딩 약 1~2초입니다.
- 취소 반응: 단독 0.02~0.05초, 전체 시스템 0.9초. 남는 자식 프로세스 0개(`tests/test_diarization_process.py`).

## 취소와 시간 제한

- 취소(`POST /ai/jobs/{id}/cancel`): 상태를 `canceled`로 바꾸고 예약을 해제합니다. Worker는 다음 진행률 보고(화자 분리 중에는 1초 이내)에서 알아채고 멈춥니다. 결과는 저장하지 않습니다.
  대기 중에 취소한 작업은 Worker가 메시지를 받아도 `skipped`입니다.
- 재시도(`POST /ai/jobs/{id}/retry`): 실패·취소된 작업만, `max_attempts`(3) 안에서. 사용량 행은 기능별 1개로 유지됩니다.
- 시간 제한: `AI_JOB_TIMEOUT_SECONDS`(기본 2시간). 점유 시점부터 재며 첫 작업의 모델 로딩(약 66초)도 포함됩니다. 넘으면 `ai_timeout` 실패, 예약 해제, 화자 분리 자식 종료.
- 일시적 오류(`retryable`)는 30초 / 120초 / 600초 뒤 자동 재시도합니다.

## Worker 메모리 관리

- 상한 `mem_limit: 2560m`, 동시 처리 1개. 모델(Whisper small, CED-tiny)은 Worker 프로세스가 한 번 로드해 계속 씁니다. 화자 분리 모델은 작업마다 자식이 로드합니다.
- 단계 사이와 작업 뒤에 `malloc_trim(0)`으로 해제된 힙을 OS에 돌려줍니다(glibc가 아니면 아무것도 안 함).
  A/B 실측(60초, 2회씩): 작업 후 잔류 876 → 711MiB, 최대 907 → 863MiB, 결과 동일. 처리 시간 개선은 확정하지 않음.
- 효과음 태깅은 WAV를 직접 읽습니다(최대 메모리 209 → 170MiB).
- 실측 최대 메모리: 10분 1,860MiB(최적화 전), 30분 1,874MiB, 60분 2,386MiB(상한의 93%). 동시 사용자 5명(10초 파일)에서도 975MiB로 같음(모델 한 벌, 순차 처리).

## 장애 복구 (STEP 07)

| 상황 | 동작 |
|---|---|
| Worker가 작업 중 죽음(재시작, OOM, SIGKILL) | 작업은 `processing`으로 남고 heartbeat가 멈춥니다. `ai.recover_stale`(beat, 5분마다)이 `AI_STALE_AFTER_SECONDS`(900초) 지난 작업의 예약을 해제하고 다시 큐에 넣습니다. attempts를 모두 썼으면 `worker_lost` 실패 |
| 같은 메시지가 두 번 옴(acks_late 재전달, 수동 재전송) | `claim()` 행 잠금으로 한 번만 실행. 나머지는 `skipped` |
| 대기 메시지 유실(Redis가 데이터 없이 재시작 등) | `AI_QUEUED_STALE_AFTER_SECONDS`(900초) 넘게 `queued`인 작업을 Redis 대기 목록·`unacked`와 대조해 **메시지가 없을 때만** 다시 보냄. 정상 대기 작업은 건드리지 않음. 브로커를 못 읽으면 보내지 않음 |
| Redis 중단 중 새 요청 | 503, 작업은 `queue_unavailable` 실패(예약 없음). Readiness 503 |
| 원본 파일 없음 | `media_unreadable` 실패, 예약 없음 |
| 강제 종료 뒤 임시 폴더 | Worker 시작 시(`worker_ready`) `/tmp/ai-*` 정리 |

- 동시 복구 경합: Redis 잠금(`lock:ai.recover_stale`) + `SKIP LOCKED` + 점검 시각(`queued`일 때 `heartbeat_at`).
- 검증: [STEP_07_REPORT.md](STEP_07_REPORT.md) 6장(실제 Worker·Redis로 7가지 장애).

## 사용자 미디어 보호 (STEP 08)

- **입력 형식 고정**: 업로드는 확장자·MIME·앞부분 바이트로 검사하지만, FFmpeg는 원래 내용을 보고 형식을 추측합니다. 그래서 `ID3` 헤더 뒤에 재생목록(ffconcat·HLS·SDP)을 넣은 파일이 다른 파일이나 네트워크를 열 수 있었습니다. 지금은 확장자별 demuxer(`mp3`, `wav`, `aac`, `mov`, `ogg`, `flac`, `matroska`)와 `file` 프로토콜만 허용합니다. 알 수 없는 확장자는 FFmpeg에 넘기지 않습니다.
- **실제 길이 기준**: 추출은 `AI_MAX_MEDIA_SECONDS + 1`초까지만 하고, 길이 제한과 정산은 디코딩된 WAV의 샘플 수로 판단합니다.
- **외부 연결 차단**: onnxruntime 1.32(faster-whisper VAD)는 import만 해도 Microsoft 1DS 텔레메트리로 외부 HTTPS에 연결했습니다. `app/ai/__init__.py`가 AI 모듈보다 먼저 `ORT_DISABLE_TELEMETRY=1`을 설정합니다(자식 프로세스 상속). 모델은 `local_files_only`, Hugging Face 텔레메트리는 `HF_HUB_DISABLE_TELEMETRY=1`.
- **로그**: API와 Celery Worker·Beat 로그 모두 이메일·Bearer 토큰·JWT·DSN 비밀번호를 가립니다(`app/core/logging.py`). Worker 로그에는 작업 id와 수치, 예외 이름만 남깁니다.
- 검증: [STEP_08_REPORT.md](STEP_08_REPORT.md).

## 사용량 예약과 정산

- FFmpeg 추출 직후 기능별로 `reserved`(청구 초 = 헤더 길이와 실제 디코딩 길이 중 긴 값의 올림. 헤더 길이 위조로 정산을 줄일 수 없음, STEP 08). 월 한도 `AI_MONTHLY_LIMIT_SECONDS`를 넘으면 `quota_exceeded`.
- 성공: `settled`. 실패·취소·Timeout·복구: `released`. 부분 실패: 실패한 기능만 `released`.
- 행은 작업·기능마다 1개라서 재시도·재전송해도 늘지 않고, 정산은 상태 확인 후 한 번만 합니다.
- 검증한 경로 모두 중복 정산 0, 남은 `reserved` 0(보고서 9장).

## 설정

| 변수 | 기본값 | 설명 |
|---|---|---|
| `AI_PROVIDER` | `whisper` (compose) | `none`이면 AI 요청에 503을 반환합니다 |
| `WHISPER_MODEL` | `small` | tiny/base/small/medium/large-v3/large-v3-turbo |
| `WHISPER_DEVICE` / `WHISPER_COMPUTE_TYPE` | `cpu` / `int8` | GPU가 없는 환경 기준 |
| `WHISPER_CPU_THREADS` | `4` | |
| `AI_MODEL_DIR` | `/models` | `model-cache` 볼륨 (api는 읽기 전용) |
| `DIARIZATION_PROVIDER` | `sherpa-onnx` (compose) | `none`이면 화자 분리를 제공하지 않습니다 |
| `DIARIZATION_EMBEDDING` | `3dspeaker-eres2net-base` | `wespeaker-resnet34`는 비교용(라이선스 불명확) |
| `DIARIZATION_THRESHOLD` | `0.6` | 낮을수록 화자를 더 많이 나눕니다 |
| `SOUND_PROVIDER` | `ced-tiny` (compose) | `none`이면 효과음 자막을 제공하지 않습니다 |
| `SOUND_THRESHOLD` / `SOUND_REVIEW_BELOW` | `0.2` / `0.45` | 감지 기준 점수 / 이 점수 미만은 검토 필요 |
| `MUSIC_THRESHOLD` / `MUSIC_REVIEW_BELOW` | `0.3` / `0.5` | 음악 감지 점수 / 구간 평균이 이 점수 미만이면 검토 필요 |
| `MUSIC_MIN_SECONDS` / `MUSIC_MERGE_GAP` | `3` / `1.5` | 최소 음악 길이 / 이어 붙일 최대 끊김(초) |
| `CAPTION_MIN_DURATION` / `CAPTION_MAX_DURATION` | `0.7` / `7` | 자막 표시 시간 권장 범위(초) |
| `CAPTION_MAX_CPS_KO` / `CAPTION_MAX_CPS_EN` | `12` / `17` | 읽기 속도 기준(공백·문장부호 제외 글자/초) |
| `CAPTION_MAX_CHARS_KO` / `CAPTION_MAX_CHARS_EN` | `32` / `84` | 자막 하나의 권장 글자 수(두 줄) |
| `AI_JOB_TIMEOUT_SECONDS` | `7200` | 작업 1개의 처리 시간 상한 |
| `AI_MAX_MEDIA_SECONDS` | `1800` | 분석할 수 있는 최대 길이(30분, 2026-12-05 승인). 넘으면 `media_too_long`, 사용량 예약 없음. 업로드 용량 500MB와는 별개 |
| `AI_STALE_AFTER_SECONDS` | `900` | heartbeat가 이만큼 멈춘 `processing` 작업을 복구 |
| `AI_QUEUED_STALE_AFTER_SECONDS` | `900` | 이만큼 `queued`인 작업의 브로커 메시지를 확인(STEP 07 추가) |
| `AI_MONTHLY_LIMIT_SECONDS` | 없음 | 사용자별 월 처리 한도(초). 없으면 한도 검사 안 함 |

모델은 한 번만 내려받습니다. 작업 처리 중에는 내려받지 않습니다(`local_files_only`). 모델 파일이 없으면 서비스가 "준비 중"으로 표시됩니다.

```powershell
docker compose exec worker python -m app.ai.models download   # 최초 1회: whisper 464MB + 화자 분리 약 46MB + 효과음 6MB
docker compose exec worker python -m app.ai.models status
```

## 자원 (이 PC: i5-1135G7 8스레드, RAM 7.8GB, GPU 없음, Docker 메모리 3.7GiB)

- 이미지 증가: 1.11GB → 1.68GB(STEP 01), sherpa-onnx 추가분 포함 최종 크기는 보고서 참고. 모델 볼륨: whisper 464MB + 화자 분리 71MB(비교용 WeSpeaker 26.5MB 포함).
- Whisper와 화자 분리를 함께 실행할 때 worker 컨테이너 최대 메모리는 1,467MiB, 효과음 E2E에서는 1,453MiB였습니다(상한 2,560MiB, 실측).
- 단계별 처리 시간(21.3초 한국어 음성, 모델 로드 후): 음성 인식 6.2초, 화자 분리 5.1초, 효과음 0.8초. 효과음만 분석하면 10초 파일에 0.2~0.6초가 걸립니다.
- 음악 E2E(31개 파일 + STEP 01~03 회귀를 이어서 실행)에서 worker 컨테이너 최대 2,110MiB였습니다. 이 값은 개발 worker와 테스트 API·worker가 같은 컨테이너에서 함께 돈 수치입니다. 효과음+음악 분석만 하는 프로세스는 93MB, 재생 시간의 0.04배, CPU 약 1.5코어입니다.
- worker 메모리 상한 `mem_limit: 2560m`, 동시 처리 1개. Whisper small 로드 시 최대 RSS는 약 857MB.
- 처리 시간(모델이 이미 로드된 상태): 한국어 21.3초 음성은 4.4초, 영어 18.8초 음성은 6~7초. 첫 작업에는 모델 로드 시간이 더해집니다.

## 검증

실제 E2E(`backend/tests/e2e_ai.py`)는 별도 테스트 DB, 별도 Redis DB(5), 임시 Storage에서 테스트 API와 worker를 띄워 실행합니다.
개발 DB와 개발 worker는 이 작업을 보지 못합니다. 실행 방법은 스크립트 상단 주석에 있습니다.
통합 자막은 `tests/e2e_captions.py`, 효과음·음악은 `tests/e2e_sound.py`·`tests/e2e_music.py`에 정답 구간 파일(`/tmp/se`, `/tmp/ms`)을 넘겨 실행합니다.

## STEP 09 최종 확인 (2026-12-05)

격리 환경(테스트 DB, Redis DB 5, 컨테이너 `ca-pw`)에서 실제 모델로 확인했습니다. 자세한 내용: [STEP_09_REPORT.md](STEP_09_REPORT.md) 5·8장.

| 항목 | 결과 |
|---|---|
| 브라우저 전체 흐름(업로드 → 동의 → 요청 → 대기 → 단계 처리 → 저장 → 검토 화면) | Playwright A 통과(최종 3회 실행) |
| 결과 구조 | 잘못된 시간·미디어 길이 초과·빈 자막·중복 0, 시간순, 같은 화자·같은 줄 겹침 0 |
| 한국어·영어 음성 인식 | 대사 인식. 영어 TTS 3문장은 대본과 같음, 한국어는 고유명사 등 일부 다름("캡션 악세스") |
| 화자 분리 | 피치를 낮춘 두 번째 화자: 2명 검출, 대본 기준 7개 중 6개 맞음(불확실 2개·겹침 1개는 검토 필요 표시) |
| 효과음·음악 | 박수·웃음소리, "음악이 흐름" 구간 생성 |
| 취소·재시도·손상 미디어·월 한도·중복 요청 | Playwright 통과 |
| 외부 연결 | 전체 파이프라인 3회 실행(375초 + 576초 감시) 동안 외부 0건. 첫 모델 로딩(onnxruntime import 포함)이 감시 구간 안 |
| 메모리·임시 파일 | E2E 컨테이너 최대 982MiB, 실행 뒤 `/tmp/ai-*` 0개 |
| 실제 작업 취소(272초 음성) | 17/17 PASS. 화자 분리 중: Worker 감지 0.95초, 자식 프로세스 1.07초 안에 종료. 음성 인식 중: 감지 13.8초(Whisper 구간 단위 보고). 두 경우 모두 좀비·고아 0, 결과 저장 0, 사용량 `released` |
| 모델 무결성 | 사용 모델 4종 SHA-256을 기록하고 이전 기록·Hugging Face 내용 주소와 대조해 일치(STEP_09_REPORT 5.5장) |
| 의존성(Python) | AI 라이브러리(faster-whisper, sherpa-onnx, onnxruntime 등) 취약점 0건(OSV 조회). 이미지의 `pip`·`setuptools`만 해당(실행 중 사용 안 함) |
| 단계 시간(24초 영상, 메모리 부족 상태 참고값) | 음성 인식 13.6~27.7초, 화자 분리 14.1~20.5초, 태깅 0.9~1.4초, 전체 36~48초 |

정답 자막 데이터가 없어서 정확도 수치(WER·DER)는 새로 내지 않았습니다. STEP 02~04의 수치는 각 장의 작은 테스트 세트 기준입니다.

## 현재 제한사항

- 최대 분석 길이는 30분입니다(60분까지 실측, 60분에서 Worker 메모리 상한의 93%). 3시간 미디어와 긴 파일 분할 처리는 개발 범위에서 제외했습니다.
- 동시 처리 1개, 도착 순서대로 처리합니다. 긴 파일 하나가 다른 사용자의 짧은 작업을 오래 기다리게 할 수 있습니다.
- GPU를 쓰지 않습니다. 10분 파일 RTF 약 0.58(이 PC 기준), 가장 느린 단계는 화자 분리입니다.
- Worker가 죽은 작업은 heartbeat 기준(15분) + beat 주기(5분)만큼 늦게 복구됩니다. 메시지 유실도 같은 지연이 있습니다.
- 음성 인식 중 취소는 Whisper가 현재 구간을 끝낼 때 감지됩니다(STEP 09 실측 13.8초). 그동안 화면은 이미 취소 상태이고 결과 저장·정산은 없습니다.
- Redis 장애 중 AI 요청은 약 20초 뒤에 503으로 끝납니다(빠른 실패는 정책 결정 대기, STEP 08 보고서 9장).
- 실제 컨테이너 OOM은 실험하지 않았습니다(SIGKILL 모의로 복구 경로만 확인).
- 비슷한 TTS 목소리 두 명이 0.5초 이내로 이어 말하면 한 명으로 합쳐질 수 있습니다(STEP 02). STEP 09에서도 Windows TTS 두 목소리(Zira·Heami)를 번갈아 넣은 파일이 한 화자로 합쳐졌습니다.
- 음성 언어를 한국어로 고정하면 섞여 있는 영어 구간은 자막이 만들어지지 않을 수 있습니다(STEP 09 실측). 자동 언어 감지(`auto`)로 섞인 파일을 처리했을 때의 결과는 확인하지 않았습니다.
- 실제 사람 여러 명이 녹음한 한국어 대화, 개 짖는 소리·발걸음·실제 전화벨은 허가된 음원이 없어 확인하지 못했습니다.
