"""
    导入流程节点基类
    优点：定义统一的节点接口规范，提供通用功能
"""
import logging
from abc import ABC, abstractmethod
from typing import Optional, TypeVar
import colorlog

from processor.import_processor.config import get_config, ImportConfig
from processor.import_processor.exceptions import ImportProcessError

T = TypeVar("T") # 泛型状态类型


class BaseNode(ABC):
    """
        导入流程节点基类
        所有节点继承这个基类节点，每个节点都要实现process方法
        基类节点提供统一的节点日志，任务追踪和错误处理
    """
    name: str = "base_node"  # 节点名称，子类应该覆盖这个名称

    def __init__(self, config: Optional[ImportConfig] = None):
        # 初始化接口，后去配置信息
        self.config = config or get_config()

        # 日志记录器
        self.logger = logging.getLogger(f"import.{self.name}")


    def __call__(self, state: T) -> T:
        """
            节点执行入口
            processor 方法是每个子类需要实现的具体业务逻辑
            提供统一的日志输入，任务追踪和异常处理
        :param state: 图状态字典
        :return: 返回一个新的图状态实例
        """
        try:
            # 1. 开始准备执行节点
            self.logger.info(f"---- {self.name}开始啦 ----")

            # 2. 执行节点
            result = self.process(state)

            # 3. 节点结束
            self.logger.info(f"---- {self.name}结束啦 ----")

            return result
        except Exception as e:
            self.logger.error(f"{self.name}执行失败: {e}")
            raise ImportProcessError(
                message= "节点失败",
                node_name= self.name,
                cause= e
            )


    @abstractmethod
    def process(self, state: T) -> T:
        """
        子类的节点执行核心逻辑
        所有继承了节点基类的子类必须实现这个方法
        """
        pass

    def log_step(self, step_name: str = '', message: str = ''):
        """
        记录步骤日志:
            [步骤名称]传递进来的消息
        :param step_name: 步骤名称
        :param message: 传递进来的消息
        :return: 返回组合之后的消息： [步骤名称]传递进来的消息
        """
        log_msg = f"[{step_name}]"
        if message:
            log_msg += f"{message}"
        self.logger.info(log_msg)

# 配置日志格式
def setup_logging(level: int = logging.INFO):
    """
    配置日志格式
    :param level: 日志级别
    :return:
    """
    logger = logging.getLogger()
    logger.setLevel(level)

    handler = colorlog.StreamHandler()
    handler.setFormatter(colorlog.ColoredFormatter(
        '%(log_color)s%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        log_colors={
            'DEBUG': 'cyan',
            'INFO': 'green',  # INFO 显示为绿色
            'WARNING': 'yellow',
            'ERROR': 'red',
            'CRITICAL': 'bold_red',
        }
    ))
    logger.handlers.clear()
    logger.addHandler(handler)


