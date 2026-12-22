FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SUPERTONIC_CACHE_DIR=/opt/supertonic3 \
    NLTK_DATA=/opt/nltk_data \
    MPLCONFIGDIR=/tmp/matplotlib \
    ORT_DISABLE_TELEMETRY=1 \
    CUDA_CACHE_PATH=/var/cache/cuda

# Voikko (MPL/GPL/LGPL) and its Finnish dictionary (GPL): the cases of the words after the numbers, see app/finnish.py
RUN apt-get update && apt-get install -y --no-install-recommends libvoikko1 voikko-fi && rm -rf /var/lib/apt/lists/*

# supertonic asks for onnxruntime, the CPU build: next to onnxruntime-gpu it would replace the files of the GPU
# build, so the package goes in without its dependencies (the others are in requirements.txt)
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip install --no-cache-dir --no-deps supertonic==1.3.1

# The model (Supertone/supertonic-3 at the revision pinned by the package, about 400 MB) and the sentence tokenizer
# of NLTK that estnltk uses go into the image: the container starts without the network and always with the same
# files. MPLCONFIGDIR: estnltk imports matplotlib, and the user has no home. ORT_DISABLE_TELEMETRY: onnxruntime
# 1.32 starts the telemetry of Microsoft (1DS, uploads over HTTPS) at its import; this variable is the only switch
# that comes before it (onnxruntime.disable_telemetry_events() is too late)
RUN python -c "from supertonic import TTS; TTS(auto_download=True)" \
    && python -m nltk.downloader -d /opt/nltk_data punkt_tab

# CUDA_CACHE_PATH: the kernels CUDA compiles for the GPU at the first synthesis (about 50 MB, 7 s) stay in the
# volume of the compose file; a new volume takes the owner of this folder
RUN useradd --system --no-create-home app \
    && mkdir -p /var/cache/cuda && chown app /var/cache/cuda
WORKDIR /app
COPY tts_preprocess_et ./tts_preprocess_et
COPY app ./app
USER app

EXPOSE 8380
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8380/health', timeout=4)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8380", "--no-access-log"]
