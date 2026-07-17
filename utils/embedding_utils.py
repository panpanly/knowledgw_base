import requests
from typing import List, Dict, Union, Optional
from config.embedding_config import embedding_config
from urllib3.exceptions import InsecureRequestWarning

# ============================================================
# 禁用 SSL 警告（全局）
# ============================================================
requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

# ============================================================
# BGE-M3 公网服务配置（从环境变量或配置文件读取）
# ============================================================

BGE_M3_BASE_URL = embedding_config.bge_m3_base_url
BGE_M3_API_KEY = embedding_config.bge_m3_api_key
BGE_M3_MODEL = embedding_config.bge_m3_model
BGE_M3_VERIFY_SSL = embedding_config.bge_m3_verify_ssl


# ============================================================
# 核心：通过公网服务生成向量
# ============================================================

# 创建一个全局 Session 对象，复用连接
_session = None

def _get_session():
    """获取一个禁用 SSL 验证的 Session"""
    global _session
    if _session is None:
        _session = requests.Session()
        _session.verify = False
        # 禁用 SSL 警告
        _session.trust_env = False  # 忽略环境变量中的 CA 配置
    return _session

def generate_embeddings(texts: Union[str, List[str]]) -> Dict:
    """
    通过 AutoDL 公网 BGE-M3 服务生成稠密 + 稀疏双向量

    :param texts: 单个文本或文本列表
    :return: {
        "dense": [[0.1, 0.2, ...], ...],  # 稠密向量列表
        "sparse": [{1: 0.5, 2: 0.3}, ...] # 稀疏向量列表
    }
    """
    if isinstance(texts, str):
        texts = [texts]

    if not texts:
        return {"dense": [], "sparse": []}

    url = f"{BGE_M3_BASE_URL.rstrip('/')}/embeddings"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {BGE_M3_API_KEY}"
    }

    payload = {
        "model": BGE_M3_MODEL,
        "input": texts,
        "encoding_format": "float"
    }

    try:
        session = _get_session()
        response = session.post(
            url,
            headers=headers,
            json=payload,
            timeout=120
        )
        response.raise_for_status()

        result = response.json()

        # 解析响应
        dense_vectors = []
        sparse_vectors = []

        data_items = sorted(result.get("data", []), key=lambda x: x.get("index", 0))

        for item in data_items:
            dense_embedding = item.get("dense_embedding", [])
            sparse_embedding = item.get("sparse_embedding", [])
            dense_vectors.append(dense_embedding)
            sparse_vectors.append(sparse_embedding)

        return {
            "dense": dense_vectors,
            "sparse": sparse_vectors
        }

    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"BGE-M3 公网服务调用失败: {str(e)}")


# ============================================================
# 便捷函数
# ============================================================

def generate_embedding(text: str) -> Dict:
    """为单条文本生成向量"""
    result = generate_embeddings([text])
    return {
        "dense": result["dense"][0] if result["dense"] else [],
        "sparse": result["sparse"][0] if result["sparse"] else {}
    }


def check_service_health() -> bool:
    """检查公网服务是否可用"""
    try:
        url = f"{BGE_M3_BASE_URL.rstrip('/')}/models"
        headers = {"Authorization": f"Bearer {BGE_M3_API_KEY}"}
        response = requests.get(url, headers=headers, verify=BGE_M3_VERIFY_SSL, timeout=10)
        return response.status_code == 200
    except Exception:
        return False