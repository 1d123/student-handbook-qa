# 连接MySQL、建表



# python的mysql驱动
import pymysql
# 库名、读取并校验数据库配置
from src.config import DB_NAME, get_db_config


def get_connection():
    """创建一个MySQL连接"""
    # 拿到并校验配置
    cfg = get_db_config()
    # 建立连接
    conn = pymysql.connect(
        # host:数据库地址
        host=cfg["host"],
        # port：端口int
        port = cfg["port"],
        # user：用户名
        user = cfg["user"],
        # password：密码
        password=cfg["password"],
        # database:连哪个库
        database=cfg["database"],
        # charset:连接字符集，保证中文不乱码
        charset="utf8mb4",
        # autocommit:False表示手动提交，自己conn.commit()
        # 不要自动提交，手动提交方便出错回滚
        autocommit=False,
        # 查询结果返回字典
        cursorclass=pymysql.cursors.DictCursor
    )
    return conn

def init_tables():
    """创建项目需要的两张表"""
    # 拿连接
    conn = get_connection()
    try:
        # try/finally:无论成败都关闭连接
        with conn.cursor() as cur:
            # 游标：执行SQL的工具

            # 会话表：
            # id:自增主键
            # session_id:会话标识(唯一、必填)
            # created_at:创建时间(默认当前时间)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    session_id VARCHAR(32) NOT NULL UNIQUE,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)

            # 消息表:
            # id:自增主键(BIGINT,消息多)
            # session_id:属于哪个会话
            # role:human/ai
            # content:正文（长文本）
            # created_at:消息时间
            cur.execute("""
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id BIGINT AUTO_INCREMENT PRIMARY KEY,
                    session_id VARCHAR(32) NOT NULL,
                    role VARCHAR(16) NOT NULL,
                    content MEDIUMTEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_session (session_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)

        # 提交
        conn.commit()
        print("建表完成")
    finally:
        # 无论如何都执行关闭连接
        conn.close()

if __name__ == '__main__':
    # 测试
    print("连接测试")
    # 建表
    init_tables()

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # 列出当前库的表
            cur.execute("SHOW TABLES")
            # 取全部结果
            rows = cur.fetchall()
        # 准备表名列表
        names = []
        for r in rows:
            # 每行是字典（DictCursor），值是表名
            # 取字典第一个值
            names.append(list(r.values())[0])
        # 打印表名列表
        print("当前库：", DB_NAME, "的表：", names)
    finally:
        conn.close()
    print("连接验证通过")

























