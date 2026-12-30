# Layout and run command as in the organizers' Docker guideline: /code/predict.sh, run as
#   docker run --rm --gpus '"device=0,1"' --network none --shm-size=16g --entrypoint bash -v <split>:/data:ro -v <out>:/result \
#     zaic2026_datamate_<team>:final /code/predict.sh
# Base: CUDA 12.8 runtime (Blackwell / RTX 5090, compute capability 12.0) with vLLM 0.32.0 + torch cu129 wheels below, the
# engine of every measured run (the guideline's recommended vllm-openai image is an alternative, not a requirement). torch/vLLM
# bring their own CUDA libraries (cu129: CUDA 12.x minor-version compatibility runs them on any driver that supports 12.8).
# One engine per GPU (tensor parallel 1): no NCCL / P2P between the GPUs.
ARG BASE_IMAGE=nvidia/cuda:12.8.1-runtime-ubuntu24.04
FROM ${BASE_IMAGE} AS env
# same uv as the one that wrote uv.lock (lock revision 3)
COPY --from=ghcr.io/astral-sh/uv:0.9.11 /uv /usr/local/bin/uv
# the environment and the weights are built under /app (layers cached from earlier builds); /code links to them
WORKDIR /app
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy PATH=/app/.venv/bin:$PATH \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONUNBUFFERED=1 VLLM_USE_FLASHINFER_SAMPLER=0 \
    UV_PYTHON=3.12 PYTHONPATH=/app/src UV_NO_CACHE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
# vLLM 0.32.0 = the engine of the measured runs; skip with --build-arg VLLM_SPEC= if the base image ships a matching vLLM
ARG VLLM_SPEC=https://github.com/vllm-project/vllm/releases/download/v0.32.0/vllm-0.32.0+cu129-cp38-abi3-manylinux_2_28_x86_64.whl
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu129
RUN if [ -n "$VLLM_SPEC" ]; then UV_HTTP_TIMEOUT=600 uv pip install "$VLLM_SPEC" --extra-index-url "$TORCH_INDEX" --index-strategy unsafe-best-match \
    && (uv pip uninstall torchaudio || true); fi

FROM env
# Ornith-1.5-9B (ornith-ai/Ornith-1.5-9B, MIT), pinned revision; fetched at build time (the run itself is offline). Fetching
# here instead of COPY keeps the 19 GB of weights out of the build context.
ARG ORNITH_REV=489cb97981b8654bcfcf30ce1f94ed1b62e07b53
RUN HF_HUB_OFFLINE=0 hf download ornith-ai/Ornith-1.5-9B --revision "$ORNITH_REV" --local-dir /app/models/Ornith-1.5-9B \
    && rm -rf /app/models/Ornith-1.5-9B/.cache /root/.cache/huggingface
# Found on a rented 2 x RTX 5090 (the CUDA runtime base has neither): vLLM 0.32 imports torchcodec at start-up and tolerates
# only ImportError / RuntimeError, but this torchcodec build needs CUDA 13 and FFmpeg libraries (OSError), so it is removed
# (audio decoding, unused here); Triton compiles its CUDA launcher with a C compiler when the engine starts: gcc.
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/* && uv pip uninstall --python /app/.venv/bin/python torchcodec
# /code: the solution (guideline layout); models/ and .venv/ are the layers above
WORKDIR /code
# The scoring host runs driver 570 (CUDA 12.8; guideline figure 1). Triton's default sm_120 assembler is CUDA 13.1, so its
# kernels are assembled with the CUDA 12.8 ptxas Triton also ships; attention runs on Triton (configs: TRITON_ATTN) because
# the FlashAttention-2 library has no sm_120 code, only PTX 8.8 that a CUDA 12.8 driver cannot compile.
ENV PYTHONPATH=/code/src \
    TRITON_PTXAS_PATH=/app/.venv/lib/python3.12/site-packages/triton/backends/nvidia/bin/ptxas \
    TRITON_PTXAS_BLACKWELL_PATH=/app/.venv/lib/python3.12/site-packages/triton/backends/nvidia/bin/ptxas
RUN ln -s /app/models /code/models && ln -s /app/.venv /code/.venv && uv pip freeze --python /app/.venv/bin/python > /code/requirements.txt
COPY pyproject.toml uv.lock ./
COPY training_code ./training_code
COPY docs/research/c_dsl_exec_extras.md docs/research/c_dsl_reparse.md docs/research/c_dsl.md ./docs/research/
COPY docs/experiments/2026-10-29-c-oracle/specs.jsonl ./docs/experiments/2026-10-29-c-oracle/
COPY scripts ./scripts
COPY tests/fixtures ./tests/fixtures
COPY configs/prod_c7.json configs/loop_c7.json ./configs/
COPY assets ./assets
# the prompt examples are rebuilt from the training split first: scripts/prepare_assets.py (README, step 3)
RUN test -s assets/pool_0.jsonl || { echo "run scripts/prepare_assets.py before the build"; exit 1; }
COPY src ./src
COPY predict.sh ./
COPY docker/README.md ./README.md
RUN chmod +x /code/predict.sh
ENTRYPOINT []
CMD ["bash", "/code/predict.sh"]
