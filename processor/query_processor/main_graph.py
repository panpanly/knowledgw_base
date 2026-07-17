from langgraph.graph import StateGraph, END
from processor.query_processor.state import QueryGraphState
from processor.query_processor.nodes.node_rrf import NodeRrf
from processor.query_processor.nodes.node_rerank import NodeRerank
from processor.query_processor.nodes.node_web_search_mcp import NodeWebSearchMcp
from processor.query_processor.nodes.node_search_embedding import NodeSearchEmbedding
from processor.query_processor.nodes.node_answer_output import NodeAnswerOutput
from processor.query_processor.nodes.node_item_name_confirm import NodeItemNameConfirm
from processor.query_processor.nodes.node_search_embedding_hyde import NodeSearchEmbeddingHyde
from dotenv import load_dotenv
from tool.logger import logger
import uuid
# 初始化环境变量（类加载前执行，保证全局生效）
load_dotenv()


class KBQueryWorkflow:

    def __init__(self):

        # 初始化LangGraph状态图
        self.workflow = StateGraph(QueryGraphState)
        # 初始化所有业务节点
        self._init_nodes()
        # 3. 注册节点到工作流
        self._register_nodes()
        # 4. 设置入口和路由规则
        self._setup_routes()
        # 5. 编译工作流（懒加载，首次执行时编译）
        self._compiled_app = None

    def _init_nodes(self):
        self.node_item_name_confirm = NodeItemNameConfirm()
        self.node_search_embedding = NodeSearchEmbedding()
        self.node_search_embedding_hyde = NodeSearchEmbeddingHyde()
        self.node_web_search_mcp = NodeWebSearchMcp()
        self.node_rrf = NodeRrf()
        self.node_rerank = NodeRerank()
        self.node_answer_output = NodeAnswerOutput()

    def _register_nodes(self):
        # 初始化所有业务节点
        self.workflow.add_node("node_item_name_confirm", self.node_item_name_confirm) # 用户询问商品主体确认
        self.workflow.add_node("node_multi_search",lambda x:x) # 虚拟节点，多路逻辑分叉点，没有实际逻辑
        self.workflow.add_node("node_search_embedding", self.node_search_embedding) # 向量搜索
        self.workflow.add_node("node_search_embedding_hyde", self.node_search_embedding_hyde) # 假设性回答向量搜索
        self.workflow.add_node("node_web_search_mcp",self.node_web_search_mcp) # 联网搜搜
        self.workflow.add_node("node_join",lambda x:x)  # 虚拟节点，多路逻辑汇总，没有实际逻辑
        self.workflow.add_node("node_rrf", self.node_rrf) # 多路加权融合
        self.workflow.add_node("node_rerank",self.node_rerank) # 重排
        self.workflow.add_node("node_answer_output",self.node_answer_output) # 答案输出

        # 虚拟节点的作用：作为流程的「分叉 / 合并中转站」，解决多分支流程的组织问题，本身无业务逻辑；
        # lambda x:x 含义：接收 state 并原样返回，是最轻便的 “无逻辑传递” 方式；
        # 普通函数替换：定义 def 函数名(state): return state 即可完全等价，优势是易扩展、易调试；

    def _route_after_item_name_confirm(self,state):
        """ 主体确认之后的分支逻辑函数  """
        if state.get("answer"):
            """
            这主要发生在 node_item_name_confirm 节点无法直接确定唯一的商品型号，从而需要“反问用户”或“拒绝回答”的场景。
            具体来说，有以下两种情况会导致 state 中直接出现 answer ，从而跳过后续的检索流程，直接输出：
            1. 多选一（反问用户） ：
            - 场景 ：用户问得太模糊（比如“华为P60”），系统发现数据库里有“华为P60 128G”和“华为P60 Art”两个型号，不足以直接确认。
            - 处理 ：节点会生成一条反问句作为 answer ，例如：“您是想问以下哪个产品：华为P60 128G、华为P60 Art？请明确一下型号。”
            - 结果 ：此时不需要去检索文档了，直接把这句话发给用户让他选。

            2. 查无此人（拒绝回答） ：
            - 场景 ：用户问了一个系统里压根没有的商品（比如“小米15”，库里只有华为的数据）。
            - 处理 ：节点会生成一条拒绝句作为 answer ，例如：“抱歉，未找到相关产品，请提供准确型号以便我为您查询。”
            - 结果 ：同样不需要后续检索，直接结束流程。
            """
            return "node_answer_output"
        else:
            return "node_multi_search"

    def _setup_routes(self):
        """
        设置工作路由规则
        """

        # 1. 设置入口点
        self.workflow.set_entry_point("node_item_name_confirm")

        # 2、注册条件路由边
        self.workflow.add_conditional_edges(
            "node_item_name_confirm",
            self._route_after_item_name_confirm,
            {
                "node_answer_output": "node_answer_output",
                "node_multi_search": "node_multi_search"
            }
        )

        # 3. 并发执行搜索
        self.workflow.add_edge("node_multi_search","node_search_embedding")
        self.workflow.add_edge("node_multi_search", "node_search_embedding_hyde")
        self.workflow.add_edge("node_multi_search", "node_web_search_mcp")

        # 4. 多路搜索结果合并
        self.workflow.add_edge("node_search_embedding","node_join")
        self.workflow.add_edge("node_search_embedding_hyde", "node_join")
        self.workflow.add_edge("node_web_search_mcp", "node_join")

        # 5. 合并 -> 排序 -> 重排 -> 生成 -> 结束
        self.workflow.add_edge("node_join","node_rrf")
        self.workflow.add_edge("node_rrf", "node_rerank")
        self.workflow.add_edge("node_rerank", "node_answer_output")
        self.workflow.add_edge("node_answer_output", END)

    def compile(self):
        """ 采用单例模式初始化self._compiled_app实例对象 """
        if not self._compiled_app:
            self._compiled_app = self.workflow.compile()
        return self._compiled_app

    def run(self,init_state:QueryGraphState,stream:bool = False) -> QueryGraphState:
        """ 定义执行方法 """
        if not self._compiled_app:
            self.compile()
        if stream:
            return self._compiled_app.stream(init_state)
        else:
            return self._compiled_app.invoke(init_state)



# if __name__ == "__main__":
#
#     # 定义初始状态
#     init_state = { "original_query": "如何使用万用表测量电压？" , "session_id": str(uuid.uuid4()),}
#
#     workflow = KBQueryWorkflow()
#     # final_state = workflow.run(init_state)
#     # logger.info(final_state)
#     # 流式输出
#     for chunk in workflow.run(init_state, stream=True):
#         logger.info(chunk)
#
#     # 打印编译后的图结构
#     logger.info(workflow.compile().get_graph().draw_ascii())