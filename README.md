# Estonian Text-to-Speech

Estonian, Finnish and Latvian speech synthesis for [gaile.ee](https://gaile.ee/): [Supertonic 3](https://huggingface.co/Supertone/supertonic-3)
on the GPU behind a small FastAPI service (`supertonic/`). The CV application calls it at
`http://estonian-tts-supertonic-1:8380/api/tts` over the shared Docker network `kokoro-net`.

Until 2026-11 the voices came from the [TartuNLP text-to-speech worker](https://github.com/TartuNLP/text-to-speech-worker)
behind a Spring Boot app; that stack was removed on 2026-11-16 (it is in the history of the repository before the
merge of `supertonic-gpu`). The service kept its API, so the requests of CV stayed the same.

## How it works

```
CV (cv-app) ── POST /api/tts ──▶ supertonic: sentences ─▶ numbers in words ─▶ chunks ─▶ Supertonic 3 (ONNX, GPU) ─▶ WAV
```

1. The text is split into sentences by the tokenizer of estnltk.
2. Numbers, dates, times, symbols and abbreviations become words in the right case ("kell 8.15" → "kell kaheksa
   viisteist", "1.–3. mail" → "esimesel kuni kolmandal mail"): the converter of TartuNLP,
   `supertonic/tts_preprocess_et` (MIT, a vendored copy with one change for estnltk 1.7), the front end of the old
   worker. A Finnish text gets the same from `app/finnish.py`: a number takes the case of the word after it
   ("5 talossa" → "viidessä talossa"), found by Voikko. A Latvian text gets it from `app/latvian.py`: the number takes
   the gender and the case of its word ("5 minūtēs" → "piecās minūtēs"), told by the ending of that word, by the words
   before it when the ending says too little ("maksā 2 €" → "maksā divus eiro"). Characters Supertonic does not know
   become spaces.
3. The sentences are joined into chunks of up to 300 characters, the chunk size of Supertonic itself, and each chunk
   is synthesized in one call: the sentences of a chunk get their intonation from each other. Synthesized one by
   one, as before 2026-11-16, the answers of two sentences sounded worse (UTMOS 4.23 instead of 4.32). The texts
   take turns on the GPU chunk by chunk: a chat answer waits for one chunk of a long listening text or clip, not
   for all of them.
4. The chunks are joined with pauses; the audio gets the gain `TTS_GAIN` and is resampled to 22 050 Hz, 16-bit
   mono: the format and the size of the old answers.

## Technologies

- **Python 3.11**, **FastAPI** + **uvicorn**
- **Supertonic 3** (`supertonic` 1.3.1, ONNX Runtime 1.32 with CUDA 13 and cuDNN 9 from the pip wheels of NVIDIA):
  weights under the BigScience OpenRAIL-M license (commercial use allowed, with use restrictions; it asks to disclose
  that the speech is synthesized: CV says it in the footer of its chat pages), code MIT
- **estnltk** 1.7 (Vabamorf morphology for the number converter, sentence tokenizer)
- **Voikko** (`libvoikko`, the dictionary `voikko-fi` of Debian): the cases of the Finnish words; the sentences of a
  Finnish text are split by NLTK
- Latvian needs no library: the rules of the endings and the sentences are in `app/latvian.py`
- **Prometheus client**: the requests as `http_server_requests_seconds`, like the Micrometer metric of the Spring apps
- **Docker Compose** with the NVIDIA runtime

## Project structure

```
├── supertonic/              the service (Dockerfile, app/, tests/, tts_preprocess_et/)
└── docker-compose.yml       the service with the GPU and the volume of the CUDA kernels
```

## Running

```bash
# build and start the service (also a deploy after a change)
docker compose up -d --build supertonic

# logs
docker compose logs -f supertonic
```

The API listens on `127.0.0.1:8380` of the host and on `estonian-tts-supertonic-1:8380` in `kokoro-net`. The image
carries the model (about 400 MB, the revision pinned by the `supertonic` package): the container never downloads
anything. CUDA compiles its kernels for the GPU at the first synthesis (about 7 s); they stay in the volume
`cuda-cache`, so the next starts take a second or two.

`GET /health` says where the voice is synthesized (`"device": "GPU"` or `"CPU"`). When CUDA does not start, ONNX
Runtime runs on the CPU by itself: the voice still works, several times slower, and the metric `estonian_tts_on_gpu`
is 0.

### Tests

```bash
docker build -t estonian-tts-supertonic supertonic
MSYS_NO_PATHCONV=1 docker run --rm --network none -v "$PWD/supertonic/tests:/app/tests:ro" \
       estonian-tts-supertonic python -m unittest discover -s tests
```

`MSYS_NO_PATHCONV=1` is for Git Bash on Windows, which otherwise rewrites `/app/tests` into a Windows path and leaves
a folder `tests;C` behind; other shells ignore it.

## API

### `POST /api/tts`

| Field         | Type             | Required | Description                                                       |
|---------------|------------------|----------|-------------------------------------------------------------------|
| `text`        | string           | yes      | the text, at most 20 000 chars                                    |
| `speakerName` | string           | yes      | a voice below, in any case                                        |
| `speed`       | number or string | no       | tempo of CV: `0.6` very slow … `1.0` normal … `1.4` very fast     |
| `language`    | string           | no       | `et` (without it), `fi` or `lv`                                   |

```bash
curl -o tere.wav -H "Content-Type: application/json" \
     -d '{"text": "Tere! Kuidas läheb?", "speakerName": "F5", "speed": "1.0"}' \
     http://127.0.0.1:8380/api/tts
```

The answer is a WAV file (`audio/wav`). The errors are `application/problem+json` with the reason in `detail`:
400 for a blank text or speaker, an unknown speaker or language, a speed that is not a number or a text with nothing to say;
500 when the synthesis fails.

### `POST /api/clip`

A listening clip of the mock exam of CV: the lines read by their voices one after the other with a pause between them,
one MP3 file (mono, `kbps` 48 by default, the rate of `TTS_SAMPLE_RATE`).

| Field          | Type   | Required | Description                                                   |
|----------------|--------|----------|---------------------------------------------------------------|
| `lines`        | array  | yes      | 1 to 80 objects `{voice, text}`, a voice as in `/api/tts`; a text of at most 5 000 chars, 20 000 chars in all |
| `pauseSeconds` | number | no       | between two lines, 0 to 5, `0.6` by default                   |
| `kbps`         | number | no       | 16 to 128, `48` by default                                    |
| `language`     | string | no       | of all the lines: `et` (without it), `fi` or `lv`             |

The answer is `audio/mpeg`; its length in seconds is in the header `X-Seconds`. The errors are as of `/api/tts`,
and 413 for a line or a clip above its size (CV sends lines of up to 1 300 chars and clips of up to 1 700).

### Voices

The styles of Supertonic: `F1`…`F5` (women), `M1`…`M5` (men); CV gives them names in its settings. The names of the
old TartuNLP voices are still accepted, for the pages opened before the switch, as agreed on 2026-11-14:

| Old name | kylli | mari | liivika | vesta | albert | meelis | kalev | indrek | peeter | tambet |
|----------|-------|------|---------|-------|--------|--------|-------|--------|--------|--------|
| Style    | F5    | F1   | F3      | F4    | M2     | M1     | M5    | M4     | M3     | M2     |

### Finnish

Checked on 2026-12-22: 8 everyday sentences by F3, F5, M2 and M4 heard back by Whisper large-v3, one wrong word of 200;
22 sentences with numbers, dates, times and prices in F5 came back with the right values.

### Latvian

`app/latvian.py`, 2026-12-24. The readings are the table `supertonic/tests/latvian.tsv` (written, read), a test of the
image: checked with the dictionary of AiLab (Tēzaurs) and by a second reader. All of them spoken by F5 and heard back by
the Latvian Whisper of AiLab together with 6 everyday sentences in F5 and M2: 8 wrong words of 819, none of them a wrong
number. The loudness is that of the other languages (−24.7 LUFS in F5, Estonian −25.0, Finnish −25.7) and so is
`TTS_NORMAL_SPEED`: 17 letters a second in F5, 18.5 in Estonian and Finnish.

An hour is read as the clock shows it, not as people say it: "8.30" is "astoņos trīsdesmit", not "pusdeviņos". What the
rules cannot know: a noun with an ending of two cases takes the likelier one, and a foreign word after a number is
counted as a masculine one.

### Speed

The speed of CV times `TTS_NORMAL_SPEED` (1.05, the default of Supertonic) is the speed of the model, kept within
0.7–1.35: below about 0.8 Supertonic says words twice, above 1.4 it swallows them (checked with the Estonian
Whisper of TalTech). The slow speeds get 16 steps instead of 8 and longer pauses between the chunks. The tempos
relative to the normal one stay close to the old voices: 1.59 / 1.31 / 1 / 0.83 / 0.79 (TartuNLP 1.60 / 1.22 / 1 /
0.84 / 0.77).

## Configuration

Environment variables of the `supertonic` service:

| Variable           | Default | Description                                                                 |
|--------------------|---------|-----------------------------------------------------------------------------|
| `TTS_GPU`          | `true`  | synthesize on the GPU; `false` keeps the service on the CPU                 |
| `TTS_GAIN`         | `1.0`   | gain of the audio: the voices are at −25 LUFS, as Kokoro (chosen on 2026-11-14); the peaks are rounded off above 0.8 |
| `TTS_NORMAL_SPEED` | `1.05`  | the model speed for the speed 1.0 of CV                                     |
| `TTS_WORKERS`      | `4`     | chunks synthesized at once on the CPU; on the GPU always one: more at once took as long with twice the memory |
| `TTS_THREADS`      | `3`     | ONNX Runtime threads of each                                                |
| `TTS_STEPS`        | `8`     | steps of the synthesis at the normal and fast speeds                        |
| `TTS_SAMPLE_RATE`  | `22050` | rate of the WAV                                                             |

The image sets `ORT_DISABLE_TELEMETRY=1`: ONNX Runtime 1.32 would start the telemetry of Microsoft at its import.

## Monitoring

Prometheus of the observability project scrapes `estonian-tts-supertonic-1:8380/metrics` (job `estonian-tts`):
`http_server_requests_seconds` with the labels of Micrometer (`application="estonian-tts"`, `uri`, `status`,
`outcome`), so the Grafana panels of the requests show the service as they showed the Spring app, and
`estonian_tts_on_gpu`. A log line of a synthesis carries the traceId of the request of CV (the `traceparent`
header).

## Latency and memory

RTX 5060 Ti, 2026-11-16, texts the service had not seen before: a chat answer of 90–290 chars 0.25 s (p90 0.30 s),
a listening text of 1 069 chars 0.6 s, 2 196 chars 3.1 s. On the CPU (i9-10900K) the same answers took 1.9 s
(p90 2.8 s). The service holds about 1.3–1.6 GB of video memory and 1.8 GB of RAM. cv-app pauses the jobs of ComfyUI
while it waits for the voice, as for Whisper and Kokoro.

## License

MIT, see [LICENSE](LICENSE). Supertonic 3 is by [Supertone](https://huggingface.co/Supertone) (weights OpenRAIL-M,
code MIT); the number converter is by [TartuNLP](https://github.com/TartuNLP) (University of Tartu).
