# Estonian Text-to-Speech

Estonian speech synthesis for [gaile.ee](https://gaile.ee/): [Supertonic 3](https://huggingface.co/Supertone/supertonic-3)
on the CPU behind a small FastAPI service (`supertonic/`). The CV application calls it at
`http://estonian-tts-supertonic-1:8380/api/tts` over the shared Docker network `kokoro-net`.

Until 2026-11 the voices came from the [TartuNLP text-to-speech worker](https://github.com/TartuNLP/text-to-speech-worker)
behind a Spring Boot app (`src/`, `docker/`). That stack is still here, stopped, as the fallback: see
[TartuNLP fallback](#tartunlp-fallback). The new service keeps its API, so CV sends the same requests with the same
voice names.

## How it works

```
CV (cv-app) ── POST /api/tts ──▶ supertonic: sentences ─▶ numbers in words ─▶ Supertonic 3 (ONNX, CPU) ─▶ WAV
```

1. The text is split into sentences by the tokenizer of estnltk.
2. Numbers, dates, times, symbols and abbreviations become words in the right case ("kell 8.15" → "kell kaheksa
   viisteist", "1.–3. mail" → "esimesel kuni kolmandal mail"): the converter of TartuNLP,
   `supertonic/tts_preprocess_et` (MIT, a vendored copy with one change for estnltk 1.7), the front end of the old
   worker. Characters Supertonic does not know become spaces.
3. The sentences are synthesized in parallel and joined with pauses; the audio gets the gain `TTS_GAIN` and is
   resampled to 22 050 Hz, 16-bit mono: the format and the size of the old answers.

## Technologies

- **Python 3.11**, **FastAPI** + **uvicorn**
- **Supertonic 3** (`supertonic` 1.3.1, ONNX Runtime on the CPU): weights under the BigScience OpenRAIL-M license
  (commercial use allowed, with use restrictions; it asks to disclose that the speech is synthesized), code MIT
- **estnltk** 1.7 (Vabamorf morphology for the number converter, sentence tokenizer)
- **Prometheus client**: the requests as `http_server_requests_seconds`, like the Micrometer metric of the Spring apps
- **Docker Compose**

## Project structure

```
├── supertonic/              the service (Dockerfile, app/, tests/, tts_preprocess_et/)
├── src/, docker/, models/   the old TartuNLP stack: Spring Boot API, worker, RabbitMQ (profile tartunlp)
└── docker-compose.yml       supertonic; rabbitmq + tts-worker + spring-app with the profile tartunlp
```

## Running

```bash
# build and start the service (also a deploy after a change)
docker compose up -d --build supertonic

# logs
docker compose logs -f supertonic
```

The API listens on `127.0.0.1:8380` of the host and on `estonian-tts-supertonic-1:8380` in `kokoro-net`. The image
carries the model (about 400 MB, the revision pinned by the `supertonic` package): the container starts in a few
seconds and never downloads anything.

### Tests

```bash
docker build -t estonian-tts-supertonic supertonic
docker run --rm --network none -v "$PWD/supertonic/tests:/app/tests:ro" estonian-tts-supertonic \
       python -m unittest discover -s tests
```

## API

### `POST /api/tts`

| Field         | Type             | Required | Description                                                       |
|---------------|------------------|----------|-------------------------------------------------------------------|
| `text`        | string           | yes      | Estonian text, at most 20 000 chars                               |
| `speakerName` | string           | yes      | a voice below, in any case                                        |
| `speed`       | number or string | no       | tempo of CV: `0.6` very slow … `1.0` normal … `1.4` very fast     |

```bash
curl -o tere.wav -H "Content-Type: application/json" \
     -d '{"text": "Tere! Kuidas läheb?", "speakerName": "kylli", "speed": "1.0"}' \
     http://127.0.0.1:8380/api/tts
```

The answer is a WAV file (`audio/wav`). The errors are `application/problem+json` with the reason in `detail`:
400 for a blank text or speaker, an unknown speaker, a speed that is not a number or a text with nothing to say;
500 when the synthesis fails.

### Voices

The names of the TartuNLP voices (CV still sends them) and the styles of Supertonic themselves (`F1`…`F5`,
`M1`…`M5`) are accepted. The old names, as agreed on 2026-11-14:

| Old name | kylli | mari | liivika | vesta | albert | meelis | kalev | indrek | peeter | tambet |
|----------|-------|------|---------|-------|--------|--------|-------|--------|--------|--------|
| Style    | F5    | F1   | F3      | F4    | M2     | M1     | M5    | M4     | M3     | M2     |

### Speed

The speed of CV times `TTS_NORMAL_SPEED` (1.05, the default of Supertonic) is the speed of the model, kept within
0.7–1.35: below about 0.8 Supertonic says words twice, above 1.4 it swallows them (checked with the Estonian
Whisper of TalTech). The slow speeds get 16 steps instead of 8 and longer pauses between the sentences. The tempos
relative to the normal one stay close to the old voices: 1.59 / 1.31 / 1 / 0.83 / 0.79 (TartuNLP 1.60 / 1.22 / 1 /
0.84 / 0.77).

## Configuration

Environment variables of the `supertonic` service:

| Variable           | Default | Description                                                                 |
|--------------------|---------|-----------------------------------------------------------------------------|
| `TTS_GAIN`         | `1.0`   | gain of the audio: the voices are at −25 LUFS, as Kokoro (chosen on 2026-11-14); 1.4 would give the −22 LUFS of the old kylli; the peaks are rounded off above 0.8 |
| `TTS_NORMAL_SPEED` | `1.05`  | the model speed for the speed 1.0 of CV                                     |
| `TTS_WORKERS`      | `4`     | sentences synthesized at once                                               |
| `TTS_THREADS`      | `3`     | ONNX Runtime threads of each                                                |
| `TTS_STEPS`        | `8`     | steps of the synthesis at the normal and fast speeds                        |
| `TTS_SAMPLE_RATE`  | `22050` | rate of the WAV                                                             |

The image sets `ORT_DISABLE_TELEMETRY=1`: ONNX Runtime 1.32 would start the telemetry of Microsoft at its import.

## Monitoring

Prometheus of the observability project scrapes `estonian-tts-supertonic-1:8380/metrics` (job `estonian-tts`):
`http_server_requests_seconds` with the labels of Micrometer (`application="estonian-tts"`, `uri`, `status`,
`outcome`), so the Grafana panels of the requests show the service as they showed the Spring app. Health:
`GET /health`. A log line of a synthesis carries the traceId of the request of CV (the `traceparent` header).

## Latency

On the i9-10900K, after the start: 41 chars (3 sentences) 0.8 s, 126 chars (2 sentences) 1.7 s, 244 chars
(4 sentences) 2.4 s; the old worker on the GPU took 0.65 / 0.66 / 1.3 s. A long sentence takes the longest, the
sentences of a text run in parallel. ONNX Runtime with CUDA could bring it down if the conversation needs it.

## TartuNLP fallback

The old stack (RabbitMQ, the TartuNLP worker 3.0.0 on the GPU, the Spring Boot API with `tts.volume` 0.5) is kept
stopped. Back to it:

```bash
docker compose stop supertonic                 # it holds the host port 8380
docker compose --profile tartunlp up -d        # rabbitmq, tts-worker, spring-app
```

then in CV `ESTONIAN_TTS_URL=http://estonian-tts-spring-app-1:8380` (or the variable removed: that is the default
of `estonian-tts.url`) and `docker compose up -d --no-deps cv-app`; in observability the target
`estonian-tts-spring-app-1:8081` of the job `spring` and the job `rabbitmq` back in `prometheus/prometheus.yml`.

The worker needs the models of its release
[v3.0.0](https://github.com/TartuNLP/text-to-speech-worker/releases/tag/v3.0.0) in `models/`:

```
models
├── hifigan
│   ├── ljspeech
│   │   ├── config.json
│   │   └── model.pt
│   ├── vctk
│   │   ├── config.json
│   │   └── model.pt
└── tts
    └── multispeaker
        ├── config.yaml
        └── model_weights.hdf5
```

```bash
release=https://github.com/TartuNLP/text-to-speech-worker/releases/download/v3.0.0
wget -P models/tts/ $release/multispeaker.zip
wget -P models/hifigan/ $release/ljspeech.zip $release/vctk.zip
unzip -d models/tts/ models/tts/multispeaker.zip
unzip -d models/hifigan/ models/hifigan/ljspeech.zip
unzip -d models/hifigan/ models/hifigan/vctk.zip
```

The Spring app: Java 25, Spring Boot 4.1, Spring AMQP; `./mvnw verify` runs its tests. `pom.xml` overrides Tomcat,
Jackson and the RabbitMQ Java client for their advisories; RabbitMQ 4.3 needs `docker/rabbitmq/20-tts-worker.conf`
for the non-durable queue of the worker; the worker stays on 3.0.0 (3.1.0 has another layout of the models).

## License

MIT, see [LICENSE](LICENSE). Supertonic 3 is by [Supertone](https://huggingface.co/Supertone) (weights OpenRAIL-M,
code MIT); the number converter and the old worker and models are by [TartuNLP](https://github.com/TartuNLP)
(University of Tartu).
