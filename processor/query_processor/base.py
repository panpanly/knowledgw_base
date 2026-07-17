"""
    查询流程统一的基类
    定义统一的接口规范，提供通用的功能
"""
from typing import TypeVar
from abc import ABC, abstractmethod
from tool.logger import logger
from utils.task_utils import add_running_task

T = TypeVar("T") # 泛型状态类型
class NodeBase(ABC):
    """
    定义统一的接口规范，所有几点统一定义节点名称和节点的process方法
    """

    # 节点名称，所有节点必须定义，要覆盖基类的“node_base”
    name:str = 'node_base'

    def __call__(self, state: T) -> T:
        """
        节点执行入口
        :param start:
        :return:
        """
        try:
            # 1. 开始准备执行接口
            logger.info(f"---- {self.name} 开始执行啦 ----")

            add_running_task(state['session_id'], self.name, state.get("is_stream"))

            # 2. 执行逻辑节点
            result = self.process(state)

            # 3. 执行节点成功
            logger.info(f"---- {self.name} 完成啦 ----")

            return result
        except Exception as e:
            logger.error(f"{self.name}执行失败：{e}")

    @abstractmethod
    def process(self, state:T ) -> T:
        """
        节点核心处理逻辑
        子类必须实现此方法
        :param state: 工作流状态对象
        :return: 更新后的状态对象
        """
        pass
