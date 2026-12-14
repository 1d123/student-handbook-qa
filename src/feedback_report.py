# -*- coding: utf-8 -*-
"""命令行查看反馈：python -m src.feedback_report --limit 20"""

import argparse

from src.db import list_feedback


def main():
    """读取并打印最近反馈。"""
    parser = argparse.ArgumentParser(description="查看学生手册问答反馈")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    rows = list_feedback(args.limit)
    if not rows:
        print("暂无反馈")
        return

    for row in rows:
        # 把 rating 转成可读文字
        if row["rating"] == 1:
            rating = "👍 有用"
        else:
            rating = "👎 没用"
        print("=" * 60)
        print("id:", row["id"], "| 时间:", row["created_at"], "| 评价:", rating)
        print("会话:", row["session_id"], "| 模式:", row["mode"])
        print("问题:", row["question"])
        # 没填原因时显示占位符
        reason = row["reason"]
        if not reason:
            reason = "（未填写）"
        print("原因:", reason)
        # 回答只展示前 200 字，避免刷屏
        answer = row["answer"]
        if not answer:
            answer = ""
        print("回答:", answer[:200].replace("\n", " "))
        print()


if __name__ == "__main__":
    main()
