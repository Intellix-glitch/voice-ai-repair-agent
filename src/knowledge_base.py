"""Small RAG knowledge base: FAQ + price list written for the mock repair service.

Retrieval is deterministic keyword/token overlap (no external embeddings needed
for this ~15-entry corpus). When an LLM key is configured, the configured
LangChain chat model generates the final grounded answer from the retrieved context; offline, the
retrieved entry's answer is used directly. If the answer is not covered, the
agent says so and hands the customer to a human.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from langchain_core.documents import Document

import src.config as config

STOPWORDS = {
    "a", "an", "and", "are", "at", "be", "can", "could", "do", "does", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "the", "this", "to", "we",
    "what", "when", "where", "which", "who", "will", "with", "would", "you", "your", "have",
    "has", "am", "was", "were", "there", "about", "tell",
}

TOKEN_RE = re.compile(r"[a-z0-9]+|[\u0900-\u097F]+")


def _tokens(text: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1}


@dataclass
class KnowledgeEntry:
    id: str
    title: str
    answer: str
    needs_human: bool = False
    tags: list[str] | None = None

    def to_document(self) -> Document:
        return Document(
            page_content=f"{self.title}\n{self.answer}",
            metadata={"id": self.id, "title": self.title, "needs_human": self.needs_human},
        )


class KnowledgeBase:
    def __init__(self, entries: list[KnowledgeEntry]):
        self.entries = entries
        self._entry_tokens = [
            {"title": _tokens(e.title + " " + " ".join(e.tags or [])), "body": _tokens(e.answer)}
            for e in entries
        ]

    @classmethod
    def load(cls, path: Path | None = None) -> "KnowledgeBase":
        path = path or (config.DATA_DIR / "faq_price_list.json")
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = [
            KnowledgeEntry(
                id=item["id"],
                title=item["title"],
                answer=item["answer"],
                needs_human=bool(item.get("needs_human", False)),
                tags=item.get("tags", []),
            )
            for item in raw["entries"]
        ]
        return cls(entries)

    def retrieve(self, query: str, k: int = 3) -> list[tuple[KnowledgeEntry, float]]:
        q_tokens = _tokens(query)
        if not q_tokens:
            return []
        scored: list[tuple[KnowledgeEntry, float, float]] = []
        for entry, toks in zip(self.entries, self._entry_tokens):
            body_matched = q_tokens & toks["body"]
            title_matched = q_tokens & toks["title"]
            matched = body_matched | title_matched
            coverage = len(matched) / len(q_tokens)
            rank = len(matched) + 0.5 * len(title_matched)
            scored.append((entry, coverage, rank))
        scored.sort(key=lambda x: (x[1], x[2]), reverse=True)
        return [(entry, coverage) for entry, coverage, _ in scored[:k]]

    def answer(self, question: str, use_llm: bool = True) -> dict:
        """Return {answer, grounded, needs_human, source_ids}."""
        retrieved = self.retrieve(question, k=3)
        if not retrieved or retrieved[0][1] < 0.6:
            return {
                "answer": (
                    "I don't have that information in our FAQ or price list. "
                    "I'll pass your question to a human colleague who can help."
                ),
                "grounded": False,
                "needs_human": True,
                "source_ids": [],
                "top_score": retrieved[0][1] if retrieved else 0.0,
            }
        top_entry, score = retrieved[0]
        context_entries = [entry for entry, cov in retrieved if cov >= 0.4] or [top_entry]

        llm_result = None
        if use_llm and config.llm_enabled():
            llm_result = self._llm_answer(question, context_entries)
        if llm_result:
            return {**llm_result, "top_score": score}

        return {
            "answer": top_entry.answer,
            "grounded": True,
            "needs_human": top_entry.needs_human,
            "source_ids": [top_entry.id],
            "top_score": score,
        }

    # ------------------------------------------------------------------ #
    # Optional LangChain LLM path
    # ------------------------------------------------------------------ #
    def _llm_answer(self, question: str, context_entries: list[KnowledgeEntry]) -> dict | None:
        try:
            from langchain_core.prompts import ChatPromptTemplate

            from src.llm import build_chat_model
            from src.models import RAGAnswer

            prompt = ChatPromptTemplate.from_messages(
                [
                    (
                        "system",
                        "You are the voice assistant of a home appliance repair service. "
                        "Answer ONLY from the FAQ/price-list context below. "
                        "If the answer is not in the context, set grounded=false and needs_human=true. "
                        "If the context says a human must handle the request, keep grounded=true and set needs_human=true. "
                        "Keep the answer to at most 2 short spoken sentences.\n\nContext:\n{context}",
                    ),
                    ("human", "{question}"),
                ]
            )
            context_text = "\n\n".join(
                f"[{e.id}] {e.title}: {e.answer}" for e in context_entries
            )
            llm = build_chat_model()
            chain = (prompt | llm.with_structured_output(RAGAnswer)).with_config(
                run_name="rag_answer", tags=["langchain", "rag"]
            )
            result: RAGAnswer = chain.invoke({"context": context_text, "question": question})
            if not result.grounded and not result.source_ids:
                result.source_ids = [e.id for e in context_entries] if result.grounded else []
            return {
                "answer": result.answer,
                "grounded": result.grounded,
                "needs_human": result.needs_human or not result.grounded,
                "source_ids": result.source_ids,
            }
        except Exception as exc:  # pragma: no cover - requires API key / network
            print(f"[warn] LLM RAG answer failed ({exc}); falling back to offline KB answer")
            return None
