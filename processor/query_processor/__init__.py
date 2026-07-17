# from processor.query_processor.nodes.node_item_name_confirm import NodeItemNameConfirm
# from processor.query_processor.nodes.node_search_embedding import NodeSearchEmbedding
# from processor.query_processor.nodes.node_search_embedding_hyde import NodeSearchEmbeddingHyde
# from processor.query_processor.nodes.node_web_search_mcp import NodeWebSearchMcp
# from processor.query_processor.nodes.node_rrf import NodeRrf
# from processor.query_processor.nodes.node_rerank import NodeRerank
# from processor.query_processor.nodes.node_answer_output import NodeAnswerOutput
# from tool.logger import logger
# from utils.json_format_utils import format_json
# import uuid
#
#
# if __name__ == "__main__":
#     # 初始化图状态
#     # "HAK 180 烫金机怎么用？"
#     # "怎么用呢？"
#     init_state = {
#         "original_query": "HAK 180 烫金机怎么用?",
#         "session_id": str(uuid.uuid4()),
#         "is_stream":True
#     }
#
#     # 创建节点对象-获取item_names集合以及改写后的问题
#     node_item_name_confirm = NodeItemNameConfirm()
#     # 执行节点的单元测试
#     state = node_item_name_confirm(init_state)
#
#     # 创建分支节点对象- 将获取到的item_names以及改写后的问题进行向量化，并对Milvus向量库中根据items_names进行过滤调用BGE-M3模型进行混合检索
#     node_search_embedding = NodeSearchEmbedding()
#     node_search_embedding(state)
#
#     # 创建分支节点-假设性答案向量化检索
#     """
#     1. 获取改写后的问题和item_names信息
#     2. 根据改写后的问题调用大模型生成假设性的答案（其目的是，获取更多关键词便于检索）
#     3. 整合改写后的问题和假设性回答，然后向量化，调用BGE-M3模型以item_names为过滤条件过滤从Milvus向量库中过滤答案
#     4. 将获取到的切片保存到hyde_embedding_chunks中
#     """
#     node_search_embedding_hyde = NodeSearchEmbeddingHyde()
#     node_search_embedding_hyde(state)
#
#     # 创建分支节点 - 调用MCP联网搜索
#     node_web_search_mcp = NodeWebSearchMcp()
#     node_web_search_mcp(state)
#
#     # 创建节点 - 将混合检索以及假设性回答的混合检索切片整合，然后调用根据不同的权重按照归一然后进行分数倒序排序
#     node_rrf = NodeRrf()
#     state = node_rrf(state)
#
#     # 创建节点 - 将rrf排序后的切片结合联网搜索的信息进行一个重排，然后再断崖切分
#     node_rerank = NodeRerank()
#     state = node_rerank(state)
#
#     # 创建节点- 答案输出
#     node_answer_output = NodeAnswerOutput()
#     result = node_answer_output(state)
#
#
#     # 将返回的图状态进行json序列化
#     # json_state = json.dumps(result, ensure_ascii=False, indent=4)
#     # 输出
#     logger.info(format_json(result))