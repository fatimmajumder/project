from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, ClassVar

from app.evals.base import BenchmarkCase, BenchmarkSuite

TOKEN_RE = re.compile(r"[a-z0-9]+")


def normalize_tokens(value: str) -> list[str]:
    return TOKEN_RE.findall(value.lower())


class RetrievalSuite(BenchmarkSuite):
    name = "retrieval_seed"
    version = "2026.04"
    description = (
        "Seed retrieval benchmark with single-hop, multi-hop, "
        "long-context, and disambiguation cases."
    )
    primary_metric = "exact_match"
    executor_name = "keyword_retriever"
    executor_versions: ClassVar[dict[str, str]] = {
        "1.0.0": "Stable keyword retriever with link expansion for multi-hop queries.",
        "1.1.0": "Candidate retriever with a long-context optimization that regresses some slices.",
    }
    benchmark_file = "retrieval_seed_v1.json"

    async def execute_case(
        self,
        executor_version: str,
        case: BenchmarkCase,
        parameters: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, float]]:
        question = case.input["question"]
        documents = case.input["documents"]
        top_k = int(parameters.get("top_k", 2))

        question_tokens = set(normalize_tokens(question))
        scores: dict[str, float] = {}
        document_lookup = {document["id"]: document for document in documents}
        link_boosts: dict[str, float] = defaultdict(float)

        for document in documents:
            doc_tokens = set(normalize_tokens(document["title"] + " " + document["text"]))
            overlap = len(question_tokens & doc_tokens)
            score = float(overlap)

            if executor_version == "1.0.0":
                if overlap and document.get("links"):
                    for linked_doc_id in document["links"]:
                        link_boosts[linked_doc_id] += 1.5
            else:
                word_count = len(normalize_tokens(document["text"]))
                if word_count > 28:
                    score -= 3.0

            scores[document["id"]] = score

        if executor_version == "1.0.0":
            for doc_id, bonus in link_boosts.items():
                scores[doc_id] = scores.get(doc_id, 0.0) + bonus

        ranked_doc_ids = sorted(scores, key=lambda doc_id: (-scores[doc_id], doc_id))[:top_k]
        supporting_docs = case.expected["supporting_docs"]

        if executor_version == "1.0.0" and set(supporting_docs).issubset(ranked_doc_ids):
            answer = case.expected["answer"]
        elif (
            executor_version != "1.0.0"
            and len(supporting_docs) == 1
            and ranked_doc_ids[0] in supporting_docs
        ):
            answer = case.expected["answer"]
        else:
            answer = document_lookup[ranked_doc_ids[0]]["text"].split(".")[0]

        output = {
            "doc_ids": ranked_doc_ids,
            "answer": answer,
        }

        metrics = {
            "hit_at_k": 1.0 if set(supporting_docs).issubset(ranked_doc_ids) else 0.0,
            "support_coverage": round(
                len(set(supporting_docs) & set(ranked_doc_ids)) / len(supporting_docs),
                4,
            ),
            "exact_match": 1.0 if answer.lower() == case.expected["answer"].lower() else 0.0,
        }
        return output, metrics
