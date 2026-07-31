from processor.query_processor.base import NodeBase
from processor.query_processor.state import QueryGraphState
from tool.logger import logger
from utils.task_utils import push_to_session,set_task_result
from utils.sse_utils import SSEEvent
from typing import List,Dict,Tuple,Set
from processor.query_processor.prompt.answer_out import ANSWER_PROMPT
from utils.llm_utils import get_llm_client
from utils.mongo_history_utils import save_chat_message
from utils.task_utils import add_done_task
import re

# 最大的上下文字符
MAX_CONTEXT_CHARS = 12000

class NodeAnswerOutput(NodeBase):
    """"
    答案输出节点
    流程：检查已有答案 → 构建提示词 → LLM 生成 → 写入历史 → 发送结束事件
    """

    # 节点名称
    name:str = "node_answer_output"

    # 节点执行逻辑
    def process(self, state:QueryGraphState ) -> QueryGraphState:
        """
        答案输出节点核心流程:
        1. 判断state 中的answer是否已经存在，如果存在直接输出answer中的答案，注意判断是否需要流式输出需要则流式输出
        2. 根据state中的问题、重新问题、历史对话、提问商品（item_names）、 重排内容 组织prompt 并调用llm 生成答案
        3. 调用大模型输出答案 注意判断是否需要流式输出需要则流式输出
        4. 把答案写入到mongodb的history中 利用utils/mongo_history_utils.py中的save_chat_message方法
        5. 做最后一次push操作（主要是为了触发前端图片渲染)
        {
                "answer": "HAK 180 烫金机的操作面板位于...（大模型生成的纯文本）...",
                "status": "completed",
                "image_urls": [
                    "http://local-server/images/panel_view.jpg",
                    "http://local-server/images/button_detail.jpg"
                ]
              }
        """

        # 阶段一：检查answer是否存在,如果存在直接输出answer中的答案
        answer_exists = self._step_1_check_answer(state)

        # 如果answer不存在，则重新构建提示词
        if not answer_exists:
            prompt = self._step_2_construct_prompt(state)
            state["prompt"] = prompt

            self._step_3_generate_response(state,prompt)

        # 提取图片URL（用于历史记录和前端展示）
        image_urls = self._extract_images_from_docs(state.get("reranked_docs") or [])

        # 阶段四：把答案写入到mongodb的history中
        if state.get("answer"):
            logger.info("---写入MongoDB历史记录---")
            self._step_4_write_history(state, image_urls=image_urls)

        # 阶段五: 流式输出结束，发送 final 事件 [最后兜底，确保图片都能争取渲染和结束]
        logger.info(f"---发送 final 事件---图片为：{image_urls}")
        if state.get("is_stream"):
            push_to_session(
                state["session_id"],
                SSEEvent.FINAL,
                {
                    "answer":state["answer"],
                    "status":"completed",
                    "image_urls":image_urls
                }
            )
        logger.info("---node_answer_output 节点处理结束---")

        add_done_task(state.get("session_id"), self.name, state.get("is_stream"))
        return state



    def _step_1_check_answer(self,state) -> bool:
        """
        阶段一：检查 state 中是否已有 answer。
        - 若已存在：按需推送流式 delta（用于 SSE），并返回 True
        - 若不存在：返回 False
        """

        answer = state.get("answer")
        is_stream = state.get("is_stream")
        if answer:
            if is_stream:
                logger.info("---Step 1: 发现已有答案，执行流式推送---")
                push_to_session(state["session_id"], SSEEvent.DELTA, {"delta": answer})
            else:
                set_task_result(state["session_id"], "answer", answer)
            return True
        else:
            return False

    def _step_2_construct_prompt(self, state: QueryGraphState) -> str:
        """
        构建提示词
        根据state中的问题、重新问题、历史对话、提问商品（item_names）、 重排内容 组装 LLM 提示词
        """

        # 定义最大的上下文字符
        char_budget = MAX_CONTEXT_CHARS

        # 1. 获取问题和商品名
        # 优先使用重写后的问题
        question = state.get("rewritten_query") or state.get("original_query")
        item_names = state.get("item_names")

        # 2. 格式化上下文文档
        context_str, char_budget= self._format_reranked_docs(
            state.get("reranked_docs") or [],
            char_budget
        )

        # 3. 格式化历史对话
        history_str, char_budget = self._format_chat_history(
            state.get("history"),
            char_budget
        )

        # 4. 格式化 Item Names (提问商品)
        item_names_str = "，".join(item_names) if item_names else "无指定商品"

        # 5. 组装提示词
        prompt = ANSWER_PROMPT.format(
            context=context_str,
            history=history_str,
            item_names=item_names_str,
            question=question
        )
        logger.info(f"组装后的提示词为：{prompt}")
        return prompt

    def _format_reranked_docs(self, reranked_docs:List, char_budget:int) ->Tuple[str,int]:
        """
        格式化上下文文档
        :param reranked_docs:
        :param char_budget:
        :return:
        """
        # 格式化后的行
        formatted_lines = []
        used_chars = 0

        """
        逻辑解释：
        1. 遍历重排序后的文档列表 (reranked_docs)，这些文档已经按相关性从高到低排序。
        2. 对每个文档提取关键信息 (text, source, chunk_id, url, title, score)。
         3. 构造 "元数据头 + 正文" 格式的字符串，例如：
        #    "[1] [local] [chunk_id=123] [score=0.95] [title=操作手册]
        #     这里是文档的正文内容..."
        4. 累加字符长度，如果超过 MAX_CONTEXT_CHARS (如 12000 字符)，则停止添加，
         确保 Prompt 长度在 LLM 的处理范围内，避免 Token 溢出。
        """
        for idx, doc in enumerate(reranked_docs):
            content = doc.get("content")
            meta_tags = [f"{idx}"] # [1]
            # 构建数据格式
            for field , template in [
                ("source","[source={}]"),
                ("chunk_id","[chunk_id={}]"),
                ("score","[score={}]"),
                ("title","[title={}]")
            ]:
                field_value = doc.get(field)

                if field_value is None:
                    continue

                # 处理set类型
                if isinstance(field_value, (set, frozenset)):
                    if not field_value:  # 空set
                        continue
                    field_value = next(iter(field_value))  # 取第一个元素

                if field_value:
                    meta_tags.append(template.format(field_value))

                relevance_score = doc.get("score")
                if relevance_score is not None:
                    meta_tags.append(f"[score={relevance_score:.4f}]")

            doc_entry = " ".join(meta_tags) + "\n" + content

            if used_chars + len(doc_entry) > char_budget:
                break

            formatted_lines.append(doc_entry)
            used_chars += len(doc_entry) + 2

        return "\n\n".join(formatted_lines) , char_budget - used_chars

    def _format_chat_history(self, chat_history:List[Dict], char_budget) -> Tuple[str,int]:
        """格式化历史对话"""

        formatted_liens = []
        used_chars = 0

        # 将英文角色名映射为中文显示名称
        role_label_map = {"user":"用户","assistant":"助手"}

        for message in chat_history:
            text = message.get("text","")
            role = message.get("role","")

            if not text or role not in role_label_map:
                continue

            formatted_line = f"{role_label_map[role]}:{text}"
            used_chars = used_chars + len(formatted_line) + 1

            # 如果提示词文本超出限制，则不拼接后面的内容直接返回
            if used_chars > char_budget :
                return "\n".join(formatted_liens), char_budget - used_chars

            formatted_liens.append(formatted_line)

        return "\n".join(formatted_liens), char_budget-used_chars

    def _step_3_generate_response(self, state: QueryGraphState, prompt:str):
        """ 根据提示词调用大模型生成答案"""

        logger.info("---Step 3: 开始生成回答 (LLM Generation)---")

        # 1. 获取大模型实例
        llm = get_llm_client()

        # 获取session_id 和 是否流式输出（is_stream）
        session_id = state.get("session_id")
        is_stream = state.get("is_stream")

        if is_stream:
            # 流式输出
            final_text = ""
            try:
                response = llm.stream(prompt)
                for chunk in response:
                    delta = getattr(chunk,"content","") or ""
                    if delta:
                        final_text += delta
                        push_to_session(session_id, SSEEvent.DELTA,{"delta":delta})

                logger.info(f"流式输出完成，总长度: {len(final_text)}")

            except Exception as e:
                logger.error(f"流式生成出错: {e}", exc_info=True)
                # 发生错误时，尝试推送到前端
                # push_to_session(session_id, SSEEvent.ERROR,{"error":str(e)})

            state["answer"] = final_text
        else:
            # 非流式输出
            logger.info(f"模式: 非流式输出 (Blocking), Session: {session_id}")
            try:
                response = llm.invoke(prompt)
                content = response.content
                state["answer"] = content
                set_task_result(session_id, "answer", content)
                logger.info(f"生成回答完成，长度：{len(content)}")
            except Exception as e:
                logger.error(f"生成回答出错: {e}", exc_info=True)
                state["answer"] = "抱歉，生成回答时出现错误。"

        return state

    def _extract_images_from_docs(self,docs):
        """
        辅助方法：从文档列表中提取图片URL
        核心逻辑：
         1. 遍历所有相关文档（包括本地知识库切片和联网搜索结果）。
         2. 策略一：直接检查文档的 'url' 字段（常见于联网搜索结果）。
            - 验证后缀名是否为图片格式 (.jpg, .png 等)。
        3. 策略二：使用正则表达式扫描文档 'text' 正文内容（常见于本地 Markdown 文档）。
             匹配 Markdown 图片语法: ![alt text](image_url)。
        4. 对提取到的 URL 进行去重处理，返回唯一图片列表。

        :param docs: 文档列表，每个文档为字典格式
        :return: 图片 URL 字符串列表
        """
        # 最终返回的图片
        images = []
        # 用于判断去重的图片数据
        seen = set()
        # 文档不存在，则直接返回空数据
        if not docs:
            return []

        """
         # ---------------------------------------------------------
        # 正则表达式解释：r'!\[.*?\]\((.*?)\)'
        # 1. !\[   -> 匹配 Markdown 图片语法的开头 "![" (注意 [ 需要转义)
        # 2. .*?   -> 非贪婪匹配图片描述文本 (Alt Text)，即 [] 中间的内容
        # 3. \]    -> 匹配描述文本的结束符 "]"
        # 4. \(    -> 匹配 URL 部分的开始符 "("
        # 5. (.*?) -> 捕获组 (Group 1)：非贪婪匹配括号内的实际 URL 内容
        # 6. \)    -> 匹配 URL 部分的结束符 ")"
        # ( ... ) （不带反斜杠）：这就是 捕获组 。
        # 它的作用是告诉程序：“虽然我匹配了整个 ![...](...) 结构，但我 只要 这括号里的内容”。
        # ---------------------------------------------------------
        """
        md_img_pattern = re.compile(r'!\[.*?\]\((.*?)\)')

        logger.info(f"开始提取图片，待处理文档数: {len(docs)}")

        for i ,doc in enumerate(docs):
            # 1. 优先检查 url 字段 (主要针对 Web Search 结果)
            url = (doc.get("url") or "").strip()
            if url:
                expr = url.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg'))
                if expr:
                    if url not in seen:
                        logger.debug(f"文档[{i}] 发现图片 URL (字段): {url}")
                        images.append(url)
                        seen.add(url)

            # 2. 检查 text 字段中的 Markdown 图片 (主要针对 Local Chunk)
            text = (doc.get("content") or "").strip()
            if text and isinstance(text, str):
                # findall 机制解释：
                # 正则表达式 r'!\[.*?\]\((.*?)\)' 中包含一个捕获组 (.*?)
                # 当存在捕获组时，findall 只返回括号内匹配到的内容（即 URL），而不是整个 ![...](...) 字符串
                # 示例：
                # 输入 text: "参考图片 ![面板图](http://img.com/1.jpg) 如下"
                # 返回 matches: ['http://img.com/1.jpg']
                matches = md_img_pattern.findall(text)

                for img_url in matches:
                    img_url = img_url.strip()
                    if img_url and img_url not in seen:
                        logger.debug(f"文档[{i}] 正文发现 Markdown 图片: {img_url}")
                        images.append(img_url)
                        seen.add(img_url)

        logger.info(f"图片提取完成，共找到 {len(images)} 张唯一图片: {images}")
        return images

    def _step_4_write_history(self, state:QueryGraphState ,image_urls:List[str]):
        """
        阶段四：把本轮答案写入 MongoDB history。
        利用 utils/mongo_history_utils.py 中的 save_chat_messages 方法。
        """

        session_id = state.get("session_id", "default")
        answer = (state.get("answer") or "").strip()
        item_names = state.get("item_names")

        try:
            if answer:
                save_chat_message(
                    session_id=session_id,
                    role="assistant",
                    text=answer,
                    rewritten_query="",
                    item_names=item_names,
                    image_urls=image_urls,
                    message_id=None
                )
        except Exception as e:
            logger.error(f"写入Mongo历史记录失败: {e}")

        return state
















