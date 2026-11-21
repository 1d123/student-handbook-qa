# -*- coding: utf-8 -*-
"""检索评测：对比 A 纯向量 / B 混合 / C 混合+重排。

统一口径（三种策略都先宽召回 10 块）：
- 命中：候选集（宽召回结果）里任意一块包含答案关键词
- Hit@1：最终返回的第 1 块包含关键词
- Hit@3：最终返回的前 3 块包含关键词
  （A/B 的"最终返回"= 宽召回前 3；C = 重排后的前 3）

运行：
    python tests/run_eval.py
    python tests/run_eval.py --show-bad

输出：
    终端表格 + data/eval/eval_result.json
前置：
    需要 DashScope embedding 额度；重排模型本地加载。
"""

import os

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
# 默认允许联网下载模型；显式 HF_OFFLINE=1 时才强制离线
if os.getenv("HF_OFFLINE") == "1":
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

# 允许直接运行：python tests/run_eval.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chromadb
from langchain_classic.retrievers import EnsembleRetriever

from src.config import (
    CHROMA_DIR,
    COLLECTION_NAME,
    EVAL_PATH,
    EVAL_DIR,
    HYBRID_WEIGHTS,
    RERANK_CANDIDATE_K,
    RERANK_TOP_K,
)
from src.retrieval import (
    build_bm25_retriever,
    build_reranker,
    build_vector_retriever,
    rerank,
    split_handbook,
)


def load_questions():
    """读评测集。"""
    with open(EVAL_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def has_keyword(text, keywords):
    """文本里是否出现任一关键词。"""
    for k in keywords:
        if k and k in text:
            return True
    return False


def calc_metrics(candidates, top_docs, keywords):
    """命中在候选集上算；Hit@1 / Hit@3 在最终 top_docs 上算。"""
    hit_any = any(has_keyword(d.page_content, keywords) for d in candidates)
    hit1 = bool(top_docs) and has_keyword(top_docs[0].page_content, keywords)
    hit3 = any(has_keyword(d.page_content, keywords) for d in top_docs[:3])
    return hit_any, hit1, hit3


def run(name, search_fn, questions, show_bad=False):
    """跑一种策略并返回指标 + 失败样本。"""
    hit_any_n = 0
    hit1_n = 0
    hit3_n = 0
    bad_any = []
    bad_hit3 = []

    for item in questions:
        candidates, top_docs = search_fn(item["question"])
        hit_any, hit1, hit3 = calc_metrics(candidates, top_docs, item["keywords"])
        if hit_any:
            hit_any_n += 1
        else:
            bad_any.append(item["id"])
        if hit1:
            hit1_n += 1
        if hit3:
            hit3_n += 1
        else:
            bad_hit3.append(item["id"])

    total = len(questions)
    print(
        name,
        "命中=", str(hit_any_n) + "/" + str(total),
        ", Hit@1=", str(hit1_n) + "/" + str(total),
        ", Hit@3=", str(hit3_n) + "/" + str(total),
    )
    if show_bad:
        if bad_any:
            print("  命中失败题 id：", bad_any)
        if bad_hit3:
            print("  Hit@3 失败题 id：", bad_hit3)

    return {
        "strategy": name,
        "total": total,
        "hit_any": hit_any_n,
        "hit1": hit1_n,
        "hit3": hit3_n,
        "bad_any_ids": bad_any,
        "bad_hit3_ids": bad_hit3,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--show-bad", action="store_true")
    args = parser.parse_args()

    questions = load_questions()
    print("测试集数：", len(questions))

    chunks = split_handbook()

    # 索引一致性校验
    try:
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        collection = client.get_collection(COLLECTION_NAME)
        chroma_count = collection.count()
    except Exception:
        chroma_count = 0
    print("索引校验：切分块数 =", len(chunks), "，Chroma 块数 =", chroma_count)
    if chroma_count != len(chunks):
        print("警告：两者不一致，请先重跑 python -m src.ingestion 重建索引")

    # 三种策略共用的宽召回（各取 10 块）
    vector_wide = build_vector_retriever(RERANK_CANDIDATE_K)
    bm25_wide = build_bm25_retriever(chunks, RERANK_CANDIDATE_K)
    hybrid_wide = EnsembleRetriever(
        retrievers=[bm25_wide, vector_wide],
        weights=HYBRID_WEIGHTS,
    )
    reranker = build_reranker()

    def search_a(question):
        # A：纯向量宽召回；最终前 3 = 宽召回前 3
        candidates = vector_wide.invoke(question)
        return candidates, candidates[:RERANK_TOP_K]

    def search_b(question):
        # B：混合宽召回，统一截到 10 块；最终前 3 = 候选前 3
        candidates = hybrid_wide.invoke(question)[:RERANK_CANDIDATE_K]
        return candidates, candidates[:RERANK_TOP_K]

    def search_c(question):
        # C：与 B 相同的 10 块候选集；重排后取前 3
        candidates = hybrid_wide.invoke(question)[:RERANK_CANDIDATE_K]
        return candidates, rerank(question, candidates, reranker)

    results = []
    results.append(run("A 纯向量", search_a, questions, args.show_bad))
    results.append(run("B 混合", search_b, questions, False))
    results.append(run("C 混合+重排", search_c, questions, args.show_bad))

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    output = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "question_count": len(questions),
        "chunk_count": len(chunks),
        "chroma_count": chroma_count,
        "candidate_k": RERANK_CANDIDATE_K,
        "metrics": results,
    }
    out_path = EVAL_DIR / "eval_result.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print("结果已保存：", out_path)


if __name__ == "__main__":
    main()
