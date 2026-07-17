import json

from processor.query_processor.base import NodeBase
from processor.query_processor.state import QueryGraphState
import asyncio
from agents.mcp import MCPServerStreamableHttp
from config.bailian_mcp_config import mcp_config
from tool.logger import logger
from utils.task_utils import add_done_task

class NodeWebSearchMcp(NodeBase):
    """
    节点功能，调用外部搜索引擎补充信息
    """

    # 节点名称
    name: str = 'node_web_search_mcp',

    # 节点执行的核心逻辑
    def process(self, state:QueryGraphState ) -> QueryGraphState:

        # 从全局工作流中获取改写后的问题（rewritten_query）
        query = state.get('rewritten_query','')
        docs = []

        # 如果没有查询内容，直接返回
        if query:
            result = asyncio.run(self._mcp_call(query))
            if result:
                pages = json.loads(result.content[0].text).get("pages") or []
                # 统一输出结构化结果，供后续 rerank/引用使用
                # 每条：{title, url, snippet}
                for item in pages:
                    snippet = (item.get("snippet") or "").strip()
                    url = (item.get("url") or "").strip()
                    title = (item.get("title") or "").strip()
                    if not snippet:
                        continue
                    docs.append({"title": title, "url": url, "snippet": snippet})
                # logger.info("MCP 搜索结果:", docs)

        add_done_task(state.get("session_id"), self.name, state.get("is_stream"))

        if docs:
            state["web_search_docs"] = docs
            return state
            # return {"web_search_docs":docs}
        else:
            return []


    async def _mcp_call(self,query):
        """
        mcp调用
        :param query: 改写后的用户问题
        :return: 返回mcp的调用结果
        """
        search_mcp = MCPServerStreamableHttp(
            name="search_mcp",
            params = {
                "url": mcp_config.mcp_base_url,
                "headers": {"Authorization": f"Bearer {mcp_config.api_key}"},
                "timeout": 10,
            },
            cache_tools_list=True,
            max_retry_attempts=3,
        )

        try:
            await search_mcp.connect()
            result  = await search_mcp.call_tool(
                tool_name="bailian_web_search",
                arguments={"query": query, "count": 5},
            )

            return result
        finally:
            await search_mcp.cleanup()



