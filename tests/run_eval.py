# 测试50道题，对比（向量检索、混合检索、混合检索+重排）的Hit@1和Hit@3
# Hit@1:第一块就得到答案    Hit@3:三块内得到答案


import os
# 镜像地址
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
os.environ["HF_HUB_OFFLINE"] = "1"
# 离线模式：必须在导入 src.retrieval 之前设置
os.environ["TRANSFORMERS_OFFLINE"] = "1"
# 同上
# 解析命令行参数(--show-bad)，可查看失败题
import argparse
import json
# 合并两路检索结果
from langchain_classic.retrievers import EnsembleRetriever
from src.config import EVAL_PATH, VECTOR_K, BM25_K, HYBRID_WEIGHTS, RERANK_CANDIDATE_K
from src.retrieval import split_handbook, build_vector_retriever, build_bm25_retriever, build_reranker, rerank


def load_questions():
    """读测试集"""
    with open(EVAL_PATH, "r", encoding="utf-8") as f:
        # 返回题目列表
        return json.load(f)

def has_keyword(text, keywords):
    """判断一段文字是否出现了任一关键词"""
    for k in keywords:
        # 遍历这道题目的关键词
        if k in text:
            # 只要有一个出现
            return True
    return False

def search_vector(question):
    """向量检索（每次3块）"""
    return vector_retriever_3.invoke(question)

def search_hybrid(question):
    """混合检索(BM25 + 向量)每次3块"""
    return hybrid_retriever_3.invoke(question)

def search_hybrid_rerank(question):
    """混合检索+重排     混合取20块，重排后取前3块"""
    # 宽召回
    candidates = hybrid_retriever_wide.invoke(question)
    return rerank(question, candidates, reranker)

def run(search, name, questions, show_bad=False):
    """
    跑完一个方案并打印指标
    :param search: 检索函数
    :param name: 方案名
    :param question: 用户问题
    :param show_bad: 是否打印失败题
    :return: 返回指标结果
    """
    # 统计Hit@1命中数
    hit1 = 0
    # 统计Hit@3命中数
    hit3 = 0
    # 存Hit@1没命中的题
    misses = []

    for item in questions:
        # 遍历题目
        # 检索
        docs = search(item["question"])
        # 取第一块正文
        first = docs[0].page_content
        if has_keyword(first, item["keywords"]):
            # 如果第一块里有关键词
            hit1 += 1
        else:
            # 否则没有就算失败
            misses.append((item, first))

        # 假设前3块都没命中
        hit_top3 = False
        for d in docs[: 3]:
            # 遍历前3块
            if has_keyword(d.page_content, item["keywords"]):
                # 这一块有关键词
                # 就命中
                hit_top3 = True
        if hit_top3:
            # 前3块命中
            hit3 += 1

    # 总题目数量
    total = len(questions)
    print(name, "Hit@1=", str(hit1) + "/" + str(total), "(" + str(round(hit1 * 100.0 / total, 1)) + ")%", end="")
    print(", Hit@3=", str(hit3) + "/" + str(total), "(" + str(round(hit3 * 100.0 / total, 1)) + "%)")
    if show_bad:
        # 如果要看没命中的题目
        print()
        print("---" + name + "失败题(Hit@1未命中)")
        for item, first in misses:
            print("题号：", item["id"], "| 问题：", item["question"])
            print("关键词：", item["keywords"])
            print("第1块：", first[: 120].replace("\n", " "))
            print()
    return hit1, hit3

if __name__ == '__main__':
    # 测试
    # 创建参数解析器
    parser = argparse.ArgumentParser()
    # 加开关参数action，写上就是True
    parser.add_argument("--show-bad", action="store_true")
    # 解析命令行
    args = parser.parse_args()

    print("测试集数：", len(load_questions()))
    print()

    # 只切1次
    chunks = split_handbook()

    # 窄召回（3块）
    vector_retriever_3 = build_vector_retriever(3)
    bm25_retriever_3 = build_bm25_retriever(chunks, 3)
    hybrid_retriever_3 = EnsembleRetriever(
        retrievers=[bm25_retriever_3, vector_retriever_3],
        weights=HYBRID_WEIGHTS
    )

    # 宽召回（10块）
    vector_retriever_wide = build_vector_retriever(RERANK_CANDIDATE_K)
    bm25_retriever_wide = build_bm25_retriever(chunks, RERANK_CANDIDATE_K)
    hybrid_retriever_wide = EnsembleRetriever(
        retrievers=[bm25_retriever_wide, vector_retriever_wide],
        weights=HYBRID_WEIGHTS
    )

    # 重排模型（只加载1次）
    reranker = build_reranker()
    print()

    # 读题目
    questions = load_questions()
    # 纯向量检索
    run(search_vector, "纯向量检索", questions, args.show_bad)
    # 混合检索
    run(search_hybrid, "混合检索", questions, False)
    # 混合+重排
    run(search_hybrid_rerank, "混合+BGE重排", questions, args.show_bad)