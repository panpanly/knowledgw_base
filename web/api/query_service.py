import uuid
import uvicorn
from fastapi import FastAPI, HTTPException,BackgroundTasks,Request
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from fastapi.responses import FileResponse,StreamingResponse
from pydantic import BaseModel,Field
from utils.sse_utils import create_sse_queue, SSEEvent, push_to_session,sse_generator
from utils.task_utils import update_task_status,TASK_STATUS_PROCESSING,get_task_result,TASK_STATUS_FAILED,TASK_STATUS_COMPLETED
from processor.query_processor.main_graph import KBQueryWorkflow
from utils.mongo_history_utils import clear_history,get_recent_messages
from tool.logger import logger




# 创建FastApi实例
app = FastAPI(
    title="掌柜智库-查询API",
    description="此文档是掌柜智库查询流程的API接口说明",
    debug=True
)

# 跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

# 定义页面访问呢数据
@app.get('/chat.html')
async def chat():
    current_dir_parent_path = Path(__file__).absolute().parent.parent
    html_path = current_dir_parent_path / "page" / "chat.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="没有查询到页面，地址为：{html_path}")
    else :
        return FileResponse(html_path)


# 定义数据模型
class QueryRequest(BaseModel):
    """
    查询数据请求结构
    """
    query:str = Field(... ,description="查询内容")
    session_id:str = Field(..., description="会话ID")
    is_stream:bool = Field(False, description="是否流式输出")


@app.post("/query")
async def query(background_tasks: BackgroundTasks, request:QueryRequest):
    """
    1 解析参数s
    2 更新任务状态
    3 调用处理流程图
    4 返回结果
    """
    user_query = request.query
    session_id = request.session_id if request.session_id else str(uuid.uuid4())

    is_stream = request.is_stream
    if is_stream:
        # 如果是流式输出，创建一个字典 存储对一个session_id : queue 结果队列
        create_sse_queue(session_id)

    # 更新任务状态
    update_task_status(session_id, TASK_STATUS_PROCESSING, is_stream)

    print("开始处理流程... 是否流式:", is_stream, f"其他参数:{user_query}, session_id:{session_id}")

    if is_stream:
        # 如果是流式输出，则将langgraph图状态节点流程加入后台执行
        background_tasks.add_task(run_graph_query, session_id,user_query,is_stream)
        # 返回结果
        print("开始处理结果....")
        return {
            "message": "结果正在处理中...",
            "session_id": session_id
        }
    else:
        # 非流式输出，直接运行graph节点流程，等待等待最终返回结果
        run_graph_query(session_id,user_query,is_stream)
        answer = get_task_result(session_id,"answer","")
        return {
            "message": "处理完成！",
            "session_id": session_id,
            answer:answer,
            "done_list": []
        }


def run_graph_query(session_id:str, user_query:str, is_stream:bool):
    """ 问答graph节点流程 """
    print(f"开始流程图处理...{session_id} {user_query} {is_stream}")

    init_state = {
        "original_query": user_query,
        "session_id": session_id,
        "is_stream": is_stream
    }

    try:
        workflow = KBQueryWorkflow()
        # workflow.run(init_state, stream=is_stream)
        for chunk in workflow.run(init_state, stream=is_stream):
             logger.info(chunk)
        update_task_status(session_id, TASK_STATUS_COMPLETED, is_stream)
    except Exception as e:
        print(f"流程执行异常: {e}")
        update_task_status(session_id, TASK_STATUS_FAILED,is_stream)
        # if is_stream:
        #     push_to_session(session_id,SSEEvent.ERROR,{"error":str(e)})

# 定义查询接口
@app.get("/stream/{session_id}")
async def stream(session_id:str,request:Request):
    print("调用流式/stream...")
    """
    sse 实时返回结果
    """
    return StreamingResponse(
        sse_generator(session_id,request=request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@app.delete("/history/{session_id}")
async def clear_chat_history(session_id:str):
    """ 清空指定会话的历史记录 """

    count = clear_history(session_id)
    return {"message": "历史会话已清空", "deleted_count": count}

@app.get("/history/{session_id}")
async def history(session_id:str, limit:int = 10):
    """ 查询当前会话历史记录 """
    try:
        records = get_recent_messages(session_id,limit)
        items = []
        for r in records:
            items.append({
                "_id": str(r.get("_id")) if r.get("_id") is not None else "",
                "session_id": r.get("session_id", ""),
                "role": r.get("role", ""),
                "text": r.get("text", ""),
                "rewritten_query": r.get("rewritten_query", ""),
                "item_names": r.get("item_names", []),
                "ts": r.get("ts")
            })
        return {"session_id": session_id, "items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"history error: {e}")

# 证明服务器启动即可
@app.get("/health")
async def health():
    """
    检查服务是否正常
    """
    return {"ok": True}

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8001)


