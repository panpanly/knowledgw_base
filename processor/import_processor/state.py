"""
    导入流程状态定义模块
    定义完整的状态结构和辅助函数
"""
import copy
from typing import TypedDict, List

class ImportGraphState(TypedDict, total=False):
    """
        导入流程图状态
        包括整个导入流程中传递的所有数据
    """

    # ==================== 任务标识 ====================
    task_id: str  # 任务 ID，用于任务追踪

    # ==================== 控制标志 ====================
    is_md_read_enabled: bool  # 是否启用 MD 读取
    is_pdf_read_enabled: bool  # 是否启用 PDF 读取

    # ==================== 路径信息 ====================
    import_file_path: str  # 导入文件路径（原始输入）
    file_dir: str  # 导入(出)文件目录
    pdf_path: str  # PDF 文件路径
    md_path: str  # 转换后 Markdown 文件路径

    # ==================== 文件信息 ====================
    file_title: str  # 文件标题（不含扩展名）
    item_name: str  # 识别出的商品/产品名称

    # ==================== 处理中间数据 ====================
    md_content: str  # Markdown 文档内容
    chunks: List  # 文档切片列表

GRAPH_DEFAULT_STATE: ImportGraphState = {

    "task_id": "",

    "is_pdf_read_enabled": False,

    "is_md_read_enabled": False,

    "import_file_path": "",

    "file_dir": "",

    "pdf_path": "",

    "md_path": "",

    "file_title": "",

    "item_name": "",

    "md_content": "",

    "chunks": [],
}

def create_default_state(**overrides) -> ImportGraphState:
    # 初始化默认状态,每次都创建独立的状态实例，避免修改全局
    state = copy.deepcopy(GRAPH_DEFAULT_STATE)
    # 新更新状态
    state.update(overrides)
    # 返回新的状态实例
    return state

def get_default_state() -> ImportGraphState:
    # 每次都创建独立的状态实例，避免修改全局
    state = copy.deepcopy(GRAPH_DEFAULT_STATE)
    return state