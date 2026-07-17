# from dataclasses import dataclass
# import os
# from dotenv import load_dotenv
#
# load_dotenv()
#
# @dataclass
# class EmbeddingConfig:
#     bge_m3_path: str
#     bge_m3: str
#     bge_device: str
#     bge_fp16: bool
#
# embedding_config = EmbeddingConfig(
#     bge_m3_path=os.getenv("BGE_M3_PATH"),
#     bge_m3=os.getenv("BGE_M3"),
#     bge_device=os.getenv("BGE_DEVICE"),
#     # 特殊处理：将.env中的1/0转为布尔值，兼容常见的数字/字符串格式
#     bge_fp16=os.getenv("BGE_FP16") in ("1", "True", "true", 1)
# )

from dataclasses import dataclass
import os
from dotenv import load_dotenv

# 初始化环境变量
load_dotenv()

@dataclass
class EmbeddingConfig:
    bge_m3_base_url:str
    bge_m3_api_key:str
    bge_m3_model:str
    bge_m3_verify_ssl:str

embedding_config = EmbeddingConfig(
    bge_m3_base_url=os.getenv("BGE_M3_BASE_URL"),
    bge_m3_api_key=os.getenv("BGE_M3_API_KEY"),
    bge_m3_model=os.getenv("BGE_M3_MODEL"),
    bge_m3_verify_ssl=os.getenv("BGE_M3_VERIFY_SSL")
)

