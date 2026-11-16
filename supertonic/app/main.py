"""POST /api/tts {text, speakerName, speed} -> audio/wav: the API CV calls, the same as the old Spring app in front of
TartuNLP had."""
import logging
import os
import re
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import Gauge, Histogram, make_asgi_app
from pydantic import BaseModel

from app.synthesizer import Synthesizer
from app.voices import style_of

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)-5s [%(threadName)s] %(name)s : %(message)s')
log = logging.getLogger('app')

DEFAULT_SPEED = 1.0
# CV sends a chat answer or a listening text; a longer text would hold the CPU for minutes
MAX_TEXT_CHARS = 20_000
# the traceId of CV in the log lines: traceparent = version-traceId-spanId-flags
TRACEPARENT = re.compile('^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$')

# Named and labelled like the metric of Spring (Micrometer), so the Grafana panels of the requests show this
# service as they showed the Spring app
REQUESTS = Histogram('http_server_requests_seconds', 'HTTP requests', ['application', 'method', 'uri', 'status', 'outcome'],
                     buckets=(0.25, 0.5, 1, 1.5, 2, 3, 5, 7.5, 10, 15, 20, 30, 60, 120))
# 0 when CUDA did not start and the voice is synthesized on the CPU, several times slower
ON_GPU = Gauge('estonian_tts_on_gpu', 'The voice is synthesized on the GPU (1) or on the CPU (0)')


class TtsRequest(BaseModel):
    text: str | None = None
    speakerName: str | None = None
    # CV sends it as a string ("0.8"): pydantic converts it
    speed: float | None = None


synthesizer: Synthesizer | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global synthesizer
    synthesizer = Synthesizer(gpu=os.getenv('TTS_GPU', 'true').lower() == 'true',
                              # the chunks of a text synthesized at once on the CPU; on the GPU always one
                              workers=int(os.getenv('TTS_WORKERS', '4')),
                              threads=int(os.getenv('TTS_THREADS', '3')),
                              steps=int(os.getenv('TTS_STEPS', '8')),
                              # the rate of the old worker: the same size of the answers for CV and the browsers
                              rate=int(os.getenv('TTS_SAMPLE_RATE', '22050')),
                              # the voices of Supertonic are at -25 LUFS, as Kokoro, the English voice of the same
                              # chat; the owner chose that over the -21.7 of the old kylli (after its volume 0.5),
                              # which 1.4 would give
                              gain=float(os.getenv('TTS_GAIN', '1.0')),
                              # the default speed of Supertonic, the pace the voices were chosen at; the old voices
                              # spoke 15-25% faster at 1.0
                              normal_speed=float(os.getenv('TTS_NORMAL_SPEED', '1.05')))
    ON_GPU.set(1 if synthesizer.on_gpu else 0)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/metrics', make_asgi_app())


def problem(status: int, title: str, detail: str, request: Request) -> JSONResponse:
    """The error body of Spring (application/problem+json) with the reason in detail."""
    return JSONResponse({'type': 'about:blank', 'title': title, 'status': status, 'detail': detail,
                         'instance': request.url.path}, status_code=status, media_type='application/problem+json')


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    return problem(400, 'Bad Request', f'Invalid request: {error.errors()[0].get("msg")}', request)


@app.middleware('http')
async def measure(request: Request, call_next):
    if request.url.path.startswith('/metrics'):
        return await call_next(request)
    started = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get('route')
    status = response.status_code
    outcome = 'SUCCESS' if status < 400 else 'CLIENT_ERROR' if status < 500 else 'SERVER_ERROR'
    REQUESTS.labels('estonian-tts', request.method, route.path if route else 'UNKNOWN', str(status), outcome) \
        .observe(time.perf_counter() - started)
    return response


@app.get('/health')
def health():
    return {'status': 'UP', 'device': 'GPU' if synthesizer and synthesizer.on_gpu else 'CPU'}


@app.post('/api/tts')
def tts(body: TtsRequest, request: Request):
    if not body.text or not body.text.strip():
        return problem(400, 'Bad Request', 'text must not be blank', request)
    if not body.speakerName or not body.speakerName.strip():
        return problem(400, 'Bad Request', 'speakerName must not be blank', request)
    if len(body.text) > MAX_TEXT_CHARS:
        return problem(400, 'Bad Request', f'text is longer than {MAX_TEXT_CHARS} chars', request)
    style = style_of(body.speakerName)
    if style is None:
        return problem(400, 'Bad Request', f"Unknown speaker '{body.speakerName}'", request)
    speed = body.speed if body.speed is not None and body.speed > 0 else DEFAULT_SPEED

    trace = TRACEPARENT.match(request.headers.get('traceparent', ''))
    trace_id = trace.group(1) if trace else '-'
    started = time.perf_counter()
    try:
        wav = synthesizer.wav(body.text, style, speed)
    except Exception:
        log.exception('[%s] The synthesis of a text of %d chars with the speaker %s failed', trace_id,
                      len(body.text), body.speakerName)
        return problem(500, 'Internal Server Error', 'Synthesis failed', request)
    millis = (time.perf_counter() - started) * 1000
    if wav is None:
        log.warning('[%s] Nothing to say in a text of %d chars', trace_id, len(body.text))
        return problem(400, 'Bad Request', 'text has nothing to say', request)
    log.info('[%s] Synthesized a text of %d chars with the speaker %s (%s, speed %.2f) in %.0f ms', trace_id,
             len(body.text), body.speakerName, style, speed, millis)
    return Response(wav, media_type='audio/wav')
