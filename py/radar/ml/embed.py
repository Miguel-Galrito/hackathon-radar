"""Embeddings locais em CPU (Fase 4, D65 e D66).

Dois modelos pequenos do Hugging Face, fixados por revisão (como os ids da LLM na D37:
nada de "latest"). Os pesos vão para a cache do Hugging Face no perfil do utilizador
(`~/.cache/huggingface`), nunca para o repo.

- `bge-small`: BAAI/bge-small-en-v1.5, só inglês, 33 M de parâmetros, 384 dimensões.
- `e5-small`: intfloat/multilingual-e5-small, ~100 línguas (português incluído),
  118 M de parâmetros (a maior parte é o vocabulário), 384 dimensões. Pede o prefixo
  "query: " nas tarefas simétricas (texto contra texto).

Só este módulo importa o `sentence_transformers` (e o torch), e só quando se chama
`load`: o resto do pacote e o CI não precisam do grupo `ml`.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    repo: str
    revision: str
    prefix: str = ""  # o que se põe à frente de cada texto (o e5 pede "query: ")


MODELS = {
    "bge-small": ModelSpec(
        "bge-small", "BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    ),
    "e5-small": ModelSpec(
        "e5-small",
        "intfloat/multilingual-e5-small",
        "614241f622f53c4eeff9890bdc4f31cfecc418b3",
        prefix="query: ",
    ),
}

CHUNK_WORDS = 300  # ~400 tokens: cabe nos 512 dos dois modelos
MAX_CHUNKS = 8  # 2 400 palavras, mais do que os 12 000 caracteres do texto da extração


def chunks(text: str, words: int = CHUNK_WORDS, max_chunks: int = MAX_CHUNKS) -> list[str]:
    """Corta um texto em pedaços de `words` palavras (no máximo `max_chunks`).

    Os dois modelos leem só 512 tokens; um texto do Unstop tem ~3 000 caracteres e a
    elegibilidade aparece muitas vezes a meio. Por isso o documento é a média dos
    embeddings dos pedaços, e não só o início."""
    toks = re.findall(r"\S+", text or "")
    if not toks:
        return [""]
    out = [" ".join(toks[i : i + words]) for i in range(0, len(toks), words)]
    return out[:max_chunks]


class MissingML(RuntimeError):
    """O grupo opcional `ml` não está instalado."""


class Embedder:
    """Um modelo carregado. `encode` devolve vetores L2-normalizados (numpy)."""

    def __init__(self, spec: ModelSpec, threads: int | None = None):
        try:
            import torch
            from sentence_transformers import SentenceTransformer
        except ImportError as e:  # pragma: no cover - depende do ambiente
            raise MissingML("falta o grupo ml: corre `uv sync --group ml` em py/") from e
        if threads:
            torch.set_num_threads(threads)
        self.spec = spec
        t0 = time.perf_counter()
        self.model = SentenceTransformer(spec.repo, revision=spec.revision, device="cpu")
        self.load_seconds = time.perf_counter() - t0

    def encode(self, texts: list[str], batch_size: int = 32):
        return self.model.encode(
            [self.spec.prefix + t for t in texts],
            batch_size=batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

    def encode_docs(self, docs: list[str], batch_size: int = 32):
        """Um vetor por documento: a média (renormalizada) dos pedaços."""
        import numpy as np

        parts: list[str] = []
        owner: list[int] = []
        for i, d in enumerate(docs):
            for c in chunks(d):
                parts.append(c)
                owner.append(i)
        vecs = self.encode(parts, batch_size=batch_size)
        out = np.zeros((len(docs), vecs.shape[1]), dtype=np.float32)
        np.add.at(out, np.array(owner), vecs)
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)


def load(name: str, threads: int | None = None) -> Embedder:
    if name not in MODELS:
        raise KeyError(f"modelo {name!r} desconhecido; escolhe entre {sorted(MODELS)}")
    return Embedder(MODELS[name], threads=threads)
