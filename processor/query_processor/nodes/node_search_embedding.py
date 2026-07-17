"""
将上一个节点获取的确认商品名和改写后的问题转换成向量进行（稠密/稀疏）加权向量匹配
"""
from processor.query_processor.base import NodeBase
from processor.query_processor.state import QueryGraphState
from utils.embedding_utils import generate_embeddings
from config.milvus_config import milvus_config
from tool.logger import logger
from utils.milvus_utils import create_hybrid_search_requests,get_milvus_client,hybrid_search
from utils.task_utils import add_done_task

class NodeSearchEmbedding(NodeBase):
    """
    节点功能：基于已确认主体名+改写后的用户问题，执行Milvus向量数据库混合检索
    """

    # 覆盖基类的 name 属性，标识节点名称
    name: str = "node_search_embedding",

    # 核心逻辑
    def process(self, state: QueryGraphState ):
        """
        核心流程：
        1. 获取工作流中的改写问题（rewritten_query）和确认的商品名(item_nams)
        2. 将改写后的问题（rewritten_query）向量化
        3. 然后将确认的商品名（item_names）作为过滤条件，和改写后的问题调用BGE-M3向量模型进行(稠密/稀疏)加权搜索，增加召回率
        4. 返回检索结果
        :param state: 全局状态
        :return: 返回检索结果
        """

        # 获取rewritten_query 和 item_nams
        query = state.get("rewritten_query")
        item_names = state.get("item_names")

        # 2、生成向量 (Dense + Sparse)
        embeddings = generate_embeddings([query])
        dense_vec = embeddings.get("dense")[0]
        sparse_vec = embeddings.get("sparse")[0]

        # 3. 获取Milvus的集合
        collection_name = milvus_config.chunks_collection

        # 4、处理 item_names 中的引号，防止注入或语法错误
        expr = None
        if item_names:
            expr = f"item_name in {item_names}"
            logger.info(f"过滤条件: {expr}")
        else:
            logger.info("未指定商品名过滤，将全库检索")

        # 5、构造Milvus混合搜索请求对象
        reqs = create_hybrid_search_requests(
            dense_vector = dense_vec,
            sparse_vector = sparse_vec,
            expr = expr,
            limit=10  # 底层检索返回数量（后续会再过滤为5，预留更多结果做重排序）
        )

        # 6、执行混合向量检索
        logger.info("开始执行 Milvus 混合检索...")
        milvus_client = get_milvus_client()
        res = hybrid_search(
            milvus_client,
            collection_name=collection_name,  # 检索的目标集合名（文本片段向量集合）
            reqs=reqs, # 构造好的混合搜索请求对象（稠密+稀疏）
            ranker_weights=(0.8,0.2),  # 稠/稀疏向量评分权重配比，各占50%（可按业务调优）
            norm_score=True,
            output_fields=["chunk_id", "content", "item_name"]  # 指定返回的业务字段
        )

        embedding_chunks = res[0] if res else []
        state["embedding_chunks"] = embedding_chunks

        add_done_task(state.get("session_id"), self.name, state.get("is_stream"))

        return state

        # 7、构造并返回结果：若检索结果非空，取res[0]，否则返回空列表
        # return {"embedding_chunks": res[0] if res else []}

