# docx-清洗文本-切分-向量化-入库



# 打开word文件
from docx import Document
# 把word表格包装成可读对象
from docx.table import Table
# 把word段落包装成可读对象
from docx.text.paragraph import Paragraph
# 写索引元数据
import json
from datetime import datetime
# 直接操作 chroma 客户端，用于删除旧集合（幂等重建）
import chromadb
# 字符切分器
from langchain_text_splitters import RecursiveCharacterTextSplitter
# 读txt文件
from langchain_community.document_loaders import TextLoader
# 向量模型
from langchain_community.embeddings import DashScopeEmbeddings
# 向量库
from langchain_chroma import Chroma
# 从config引入所有配置
from src.config import (
    DOCX_PATH, CLEAN_TXT_PATH, CHROMA_DIR, INDEX_META_PATH,
    EMBEDDING_MODEL, COLLECTION_NAME, CHUNK_SIZE,
    CHUNK_OVERLAP, CHUNK_SEPARATORS, BATCH_SIZE
)

def is_page_noise(text):
    """判断这段文字是不是纯页码（如：-65  -66等）"""

    # 去掉首尾空白
    t = text.strip()
    if len(t) == 0:
        # 如果去掉后是空字符串
        # 就不算页码
        return False

    # 计数器：统计：数字、横线、点、空格等
    digits_dashes = 0
    for ch in t:
        # 逐字符遍历
        if ch.isdigit() or ch in "- -- .":
            # 如果是数字 or 横线、破折号、点、空格
            digits_dashes += 1
    if digits_dashes / len(t) > 0.7:
        # 如果这类字符占比超70%
        # 判定为纯页码
        return True
    # 否则是正常文字
    return False

def table_to_lines(table, caption):
    """
    把一张表格转成若干行（表头: 值）的句子
    :param table: word表格对象
    :param caption: 表格前最近的一段文字（用来当标题）
    :return: 返回这张表的所有句子
    """
    # 存整张表转换后的文本
    data = []
    # 逐行遍历，table.rows:此表格的所有行
    for row in table.rows:
        # 存这行的单元格文字
        cells = []
        # 逐单元格遍历，row.cells:此行的所有单元格
        for c in row.cells:
            # c.text.strip()：去掉文字的首尾空白，.replace("\n", " ")：把换行变成空格
            # 完成后添加进cells列表
            cells.append(c.text.strip().replace("\n", " "))
        # 把这行放进列表
        data.append(cells)

    if len(data) == 0:
        # 如果表格里没有任何行
        return []

    # 第一行当表头
    header = data[0]

    # 存转换出的句子
    lines = []
    for r in data[1:]:
        # 从第2行开始遍历
        # 存（表头： 值）片段
        pairs = []
        # 遍历这一行每个单元格下标
        for i in range(len(r)):
            # 取单元格值
            v = r[i]
            if v == "":
                # 如果是空单元格
                continue
            if i < len(header) and header[i] != "":
                # 如果表头有对应列且不为空
                # 就用表头文字当前缀
                h = header[i]
            else:
                # 用第n列当临时前缀
                h = "第" + str(i + 1) + "列"
            # 结果：国家级：10
            pairs.append(h + ": " + v)
        if len(pairs) > 0:
            # 这一行至少有一个非空单元格
            # 用;号连成一句
            body = "; ".join(pairs)
            if caption != "":
                # 有表格标题
                # 句子前拼标题，检索时带上下文
                lines.append("【表格】" + caption + " | " + body)
            else:
                # 没有标题
                # 只拼普通前缀
                lines.append("【表格】" + body)
    return lines

def parse_docx(docx_path):
    """
    解析docx，返回清洗后的文本行列表
    :param docx_path: 文档路径
    :return: 清洗后的所有文本行
    """
    # 打开word文件
    doc = Document(docx_path)
    # 按顺序存输出的每一行
    out_lines = []
    # 记住上一段文字（给后面的表格当标题）
    last_para = ""
    # 统计表格数量
    table_count = 0

    for child in doc.element.body.iterchildren():
        # 按文档原顺序遍历段落和表格
        # 如果是段落
        if child.tag.endswith("}p"):
            # 包装成段落对象
            p = Paragraph(child, doc)
            # 取文字并去首尾空白
            text = p.text.strip()
            if text == "":
                # 如果是空的
                continue
            if is_page_noise(text):
                # 如果是纯页码
                continue
            # 正常段落加入列表
            out_lines.append(text)
            # 更新上一段（每加入一次，上一段就更新一次）
            last_para = text
        elif child.tag.endswith("}tbl"):
            # 如果是表格
            # 表格计数+1
            table_count += 1
            # 包装成表格对象
            t = Table(child, doc)
            # 默认无标题
            caption = ""
            if len(last_para) <= 40:
                # 如果上一段比较短（像标题）
                # 就当标题用
                caption = last_para
            for ln in table_to_lines(t, caption):
                # 遍历表格转换出的句子
                # 加入文本列表
                out_lines.append(ln)
    print("段落+表格行数：", len(out_lines))
    print("表格数：", table_count)
    return out_lines

def build_index():
    """建库（幂等：每次先删除旧集合再重建，避免重复块）。"""
    print("开始：")
    # 解析docx
    lines = parse_docx(DOCX_PATH)
    if len(lines) == 0:
        # 解析结果为空，直接失败，避免写入空索引
        raise RuntimeError("解析后没有任何文本，请检查 docx 路径与内容")
    # 拼成整篇文本
    text = "\n".join(lines)
    # 确保data/processed目录存在
    CLEAN_TXT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with open(CLEAN_TXT_PATH, "w", encoding="utf-8") as f:
        f.write(text)
    print("已写出清洗后的文本：", CLEAN_TXT_PATH)
    print("总字符数：", len(text))

    print("切分开始：")
    loader = TextLoader(str(CLEAN_TXT_PATH), encoding="utf-8")
    documents = loader.load()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=CHUNK_SEPARATORS
    )
    chunks = splitter.split_documents(documents)
    print("总块数：", len(chunks))
    if len(chunks) == 0:
        # 切分结果为空，直接失败
        raise RuntimeError("切分后没有文本块，请检查切分参数")

    print("清空旧索引（幂等重建）：")
    # 每次重建前删除旧集合，避免重跑后出现重复块
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION_NAME)
        print("已删除旧集合：", COLLECTION_NAME)
    except Exception:
        # 首次建库时集合不存在，忽略
        print("旧集合不存在，跳过删除")

    print("向量化并写入：")
    embedding_model = DashScopeEmbeddings(model=EMBEDDING_MODEL)
    vector_store = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedding_model,
        persist_directory=str(CHROMA_DIR)
    )
    total = len(chunks)
    for i in range(0, total, BATCH_SIZE):
        # 每批20条
        vector_store.add_documents(chunks[i: i + BATCH_SIZE])
        print("已入库：", min(i + BATCH_SIZE, total), "/", total)
    print("建库完成", CHROMA_DIR)

    # 写索引元数据：记录本次建库的规模与参数，便于排查"索引是哪一版"
    meta = {
        "source": str(DOCX_PATH),
        "clean_txt": str(CLEAN_TXT_PATH),
        "char_count": len(text),
        "line_count": len(lines),
        "chunk_count": len(chunks),
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
        "embedding_model": EMBEDDING_MODEL,
        "collection": COLLECTION_NAME,
        "built_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    INDEX_META_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INDEX_META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("索引元数据：", INDEX_META_PATH)

if __name__ == '__main__':
    build_index()