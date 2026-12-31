FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FASTEMBED_CACHE_PATH=/opt/fastembed

RUN useradd --create-home app && install -d -o app -g app /opt/fastembed

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
# Editable install: the code finds sql/, data/ and docs/knowledge/ next to src/.
RUN pip install -e .

USER app
# Download the embedding model now, so that no container needs to do it.
RUN python -c "from f1_agent.rag.store import Embedder; Embedder()"
ENV HF_HUB_OFFLINE=1

COPY sql ./sql
COPY data ./data
COPY docs/knowledge ./docs/knowledge

EXPOSE 8000
CMD ["uvicorn", "--factory", "f1_agent.api:create_app", "--host", "0.0.0.0", "--port", "8000"]
