import time

from minio import Minio

from processor.import_processor.base import BaseNode
from processor.import_processor.state import ImportGraphState
from processor.import_processor.exceptions import StateFieldError,FileProcessingError
from pathlib import Path
from typing import Tuple,Dict, List, Deque
from collections import deque
import os
import re
import base64
from langchain_openai import ChatOpenAI
from openai import OpenAI
from config.lm_config import lm_config
from utils.minio_utils import get_minio_client
from config.minio_config import minio_config
from minio.deleteobjects import DeleteObject

class NodeMDImg(BaseNode):
    """
    MarkDown图片处理节点：多模态图片理解
    """

    name = "node_md_img"

    def process(self, state: ImportGraphState):
        """
        MD文件处理的核心逻辑
        核心流程：
        1. 获取MD文件内容、文件路径，文件图片路径
        2. 扫描图片文件夹，筛选出在md文件中被实际用到的图片
        3. 调用多模态大模型为图片生成图片摘要
        4. 将图片上传至minIO,图片md文件中的本地图片路径为minIO存储的url，并填充图片摘要
        5. 备份原md文件，更新保存处理之后的新的md文件到state.md_content中
        :param state: 原始状态
        :return: 返回新的md_path和md_content
        """

        # 1. 初始化信息，获取md文件核心信息
        md_content, md_path_obj, images_dir = self._step_1_get_content(state)
        if not images_dir.exists():
            self.logger.info(f"无图片文件夹，跳过图片处理")
            return state

        # 2. 扫描并筛选md中应用的图片
        target_images = self._step_2_scan_images(md_content, images_dir)
        if not target_images:
            self.logger.info(f"未检测到文件中引用了图片，跳过图片处理")
            return state

        # 3. 调用多模态大模型生成图片摘要
        summaries = self._step_3_generate_summaries(md_path_obj.stem, target_images)

        # 4. 长传图片至minIO，替换md图片路径并填充摘要
        new_md_content = self._step_4_upload_and_replace(md_path_obj.stem, target_images, summaries, md_content)

        # 步骤5：备份并保存新MD文件
        new_md_file_name = self._step_5_backup_new_md_file(state['md_path'], new_md_content)

        state['md_path'] = new_md_file_name
        state['md_content'] = new_md_content

        return state

    def _step_1_get_content(self, state:ImportGraphState) -> Tuple[str,Path,Path]:
        """
        从全局状态中获取md_content和md_path信息
        :param state: 全局状态
        :return: 返回md_content, md_path_obj, images_dir
        """
        # 获取md_content信息
        md_path = state.get('md_path')
        if not md_path:
            raise StateFieldError(field_name='md_path',expected_type=str)

        md_path_obj = Path(md_path)
        if not md_path_obj.exists():
            raise FileProcessingError(message=f"md文件{md_path_obj.name}不存在")

        # 获取图片内容
        md_content = state['md_content']

        # 组装图片文件夹：图片文件夹固定为md文件同级的images目录
        images_dir = md_path_obj.parent / "images"

        return md_content, md_path_obj, images_dir

    def _step_2_scan_images(self, md_content:str, images_dir: Path) -> List[Tuple[str,str,Tuple[str,str]]]:
        """
        扫描md文件并获取md文件中引用的图片信息
        :param md_content: md文件内容
        :param images_dir: 图片文件夹
        :return:
        """

        # 定义待处理文件列表
        target_images = []

        # 遍历图片文件夹
        for image_file in os.listdir(images_dir):
            # 2.1 过滤无效后缀
            file_ext = os.path.splitext(image_file)[1].lower()
            if file_ext not in self.config.image_extensions:
                self.logger.warning(f"图片格式不支持，跳过{image_file}")
                continue

            # 2.2 组装图片完整路径并转成字符串
            img_path = str(images_dir / image_file)

            # 2.3 查找图片在MD中的引用上下文
            context = self._find_image_in_md(md_content, image_file)

            # 过滤md文件中未引用图片
            if not context:
                self.logger.warning(f"图片未在md文件中引用，跳过处理：{image_file}")
                continue

            # 2.4 组装待处理图片元数据，取第一个匹配的图片上下文
            target_images.append((image_file, img_path, context))

        return target_images

    def _find_image_in_md(self, md_content:str, image_file:str , content_len: int = 100) -> Tuple[str, str]:
        """
        查找MD内容中指定图片的所有引用位置，并返回每个位置的上下文文本
        :param md_content: MD文件的完整内容
        :param images_file: MD文件引用图片的文件名
        :param content_len: 上下文长度
        :return: 每个图片的(上文, 下文)元组，无匹配则返回None
        """

        # 1、定义正则表达式
        # ![描述](images/文件名.扩展名)
        # r"字符串"：不要将其中的特殊符号进行转义
        # re.escape 转义图片文件名中的特殊字符，避免正则语法错误
        # .* 贪婪匹配 .*? 非贪婪匹配
        pattern = re.compile(r"!\[.*?\]\(.*?" + re.escape(image_file) + r".*?\)")

        # 2、找到1个匹配项即返回
        match = pattern.search(md_content)
        if not match:
            return None

        # 3、截取匹配位置的上文和下文（防止索引越界）
        start, end = match.span()
        pre_text = md_content[max(0,start - content_len):start]
        post_text = md_content[end:min(len(md_content), end + content_len)]

        # 4、返回上下文元组
        return pre_text,post_text

    def _step_3_generate_summaries(self, md_path_obj:str, target_images: List[Tuple[str,str,Tuple[str,str]]]) -> Dict[str,str]:
        """
        批量为待处理图片处理图片摘要，带API速率限制防止触发大模型限流
        :param md_path_obj:md文档文件名（不含后缀）
        :param target_images: md文档中待处理的图片合集（包含图片文件名，图片地址，图片上下文）
        :return: 图片摘要字典（key：图片文件名，value: 图片内容摘要）
        """
        # 图片摘要字典
        summaries = {}

        # 初始化外部双端队列,用于API速率限制，跨循环复用
        request_deque = deque()

        # 循环处理图片
        for img_file,image_path, context in target_images:
            # 速率限制，在规定时间内只能存在一定的请求，超出请求则等待请求释放后再继续执行
            self._apply_api_rate_limit(request_deque, max_requests = 10)

            # 调用大模型，获取图片内容摘要
            summaries[img_file] = self._summarize_image(image_path, root_folder = md_path_obj, image_content=context)

        return summaries

    # 速率限制，在规定时间内只能存在一定的请求，超出请求则等待请求释放后再继续执行
    def _apply_api_rate_limit(self, request_deque: Deque[float], max_requests: int, window_seconds: int = 60) -> None:
        """
        通过滑动窗口API速率限制器
        核心逻辑：维护时间戳双端队列，窗口内请求数超出上限则自动等待，防止触发第三方API限流
        :param request_deque: 请求时间戳双端队列
        :param max_requests: 窗口内最大API请求数
        :param window_seconds: 窗口时间，默认60s
        :return: 返回None
        """

        # 当前时间
        current_time = time.time()

        # 当双端队列存在且双端队列中的第一个api请求时间超出了窗口范围，则移除超出的的api请求时间戳，依次循环直到所有超时请求都被移除
        while request_deque and current_time - request_deque[0] >= window_seconds:
            request_deque.popleft()

        # 如果双端队列中的数据超出最大请求数量之后，则等待
        if len(request_deque) >= max_requests:
            # 等待时间: 窗口时间 - 第一个请求已经存在的时间
            sleep_duration = window_seconds - (current_time - request_deque[0])
            if sleep_duration > 0 :
                self.logger.info(f"触发api速率限制，窗口{window_seconds}秒内最多{max_requests}次请求，需等待{sleep_duration:.2f}秒")
                time.sleep(sleep_duration)
            # 等待后更新当前时间，重新清理过期请求（防止在等待期间，有请求过期）
            current_time = time.time()
            while request_deque and current_time - request_deque[0] >= window_seconds:
                request_deque.popleft()

        # 正常加入请求时间戳
        request_deque.append(current_time)
        self.logger.info(f"API请求时间戳已记录，当前{window_seconds}秒窗口内请求数：{len(request_deque)}")

    # 调用大模型获取图片内容摘要
    def _summarize_image(self,image_path:str, root_folder: str,image_content:Tuple[str,str]  ):
        """
        调用大模型解析图片内容
        :param image_path: 图片本地路径
        :param root_folder: 文档所属的文件夹名
        :param image_content: 图片的上下文
        :return: 解析后的图片描述摘要
        """

        # 本地图片转换为base64格式
        with open(image_path , 'rb') as img_file :
            base64_image = base64.b64encode(img_file.read()).decode('utf-8')

        prompt_text = f"""这是"{root_folder}"文件中的一张图片，图片上文部分为"{image_content[0]}"，下文部分为"{image_content[1]}",请用中文简要总结这张图片的内容，用于 Markdown 图片标题。"""

        try:
            chat_model = ChatOpenAI(
                model= lm_config.vl_model,
                api_key = lm_config.api_key,
                base_url = lm_config.base_url,
                temperature = lm_config.llm_temperature
            )
            messages = [
                {
                    "role": 'user',
                    "content": [
                        {
                            "type":"text",
                            "text": prompt_text,
                        },
                        {
                            "type": "image_url",
                            "image_url":{
                                "url": f"data:images/jpeg;base64,{base64_image}"
                            }
                        }
                    ]
                }
            ]
            response = chat_model.invoke(messages)
            return response.content.strip().replace("\n","")
        except Exception as e:
            self.logger.error(f"图像总结失败：{image_path}, 错误{e}")
            return '图片描述'

    # 上传图片至minIO，并且替换md文件路径并填充图片摘要
    def _step_4_upload_and_replace(self, doc_stem: str, target_images: List[Tuple[str, str, Tuple[str, str]]], summaries: Dict[str, str], md_content: str) -> str:
        """
        上传图片并合并信息，并替换md文档中的图片地址
        核心步骤：
        1. 确定minIO的上传目录
        2. 清理该目录下的数据（确保环境干净）
        3. 批量上传图片
        4. 合并图片摘要和图片url
        5. 替换markdown文档中的图片引用
        :param doc_stem: md文档本地路径，不包含后缀
        :param target_images: md文档中的图片信息
        :param summaries: 图片摘要集合
        :param md_content: markdown文档内容
        :return: 新的markdwn文档
        """

        # 获取MinIO客户端
        minio_client = get_minio_client()

        # 构造上传目录，去掉目录中的空格
        minio_img_dir = minio_config.img_dir
        upload_dir = f"{minio_img_dir}/{doc_stem}".replace(" ", "")

        # 步骤1：清理该文档对应的MinIO旧目录
        self._clean_minio_directory(minio_client, upload_dir)

        # 步骤2：批量上传图片至MinIO，获取URL映射
        urls = self._upload_images_batch(minio_client, upload_dir, target_images)

        # 步骤3：合并图片摘要和URL，过滤上传失败的图片
        image_info = self._merge_summary_and_url(summaries, urls)

        # 步骤4：替换MD内容中的本地图片引用为MinIO远程引用
        md_content = self._process_md_file(md_content,image_info)

        return md_content

    def _clean_minio_directory(self, minio_client:Minio, prefix:str) -> None:
        """
        幂等性清理：上传前先删除 MinIO 中指定目录下的旧文件。
        防止重名文件导致的内容混淆或垃圾堆积。
        :param minio_client: 初始化完成的MinIO客户端对象
        :param prefix: MinIO目录前缀（要清理的目录路径）
        """

        try:
            #  列出所有待删除对象
            objects_to_delete = minio_client.list_objects(minio_config.bucket_name, prefix=prefix, recursive=True)
            # 构造删除列表
            delete_list = [DeleteObject(obj.object_name) for obj in objects_to_delete]
            if delete_list:
                errors = minio_client.remove_objects(minio_config.bucket_name,delete_list)
                for error in errors:
                    self.logger.error(f"删除失败：{error}")
        except Exception as e:
            self.logger.error(f"清理minio目录失败：{e}")

    def _upload_images_batch(self, minio_client:Minio, upload_dir:str, target_images:List[Tuple]) ->Dict[str,str]:
        """
        批量上传待处理图片至MinIO，返回图片文件名与访问URL的映射关系
        :param minio_client: minIO客户端
        :param upload_dir: 上传到minIO的存储路径
        :param target_images: 待上传的图片信息
        :return: 图片URL字典，键：图片文件名，值：MinIO访问URL
        """
        urls = {}

        for img_file, img_path, _ in target_images:
            object_name = f"{upload_dir}/{img_file}"
            urls[img_file] = self._upload_to_minio(minio_client, img_path,object_name)

        return urls

    def _upload_to_minio(self, minio_client:Minio,img_path:str, object_name:str):
        """
        将单张本地图片上传至MinIO对象存储，并返回公网可访问URL
        :param minio_client: 初始化完成的MinIO客户端对象
        :param local_path: 图片本地完整路径
        :param object_name: MinIO中要存储的对象名称
        :return: 图片MinIO访问URL（上传失败返回None）
        """
        try:
            # 上传本地文件至MinIO（fput_object：文件流上传，适合大文件）
            minio_client.fput_object(
                bucket_name=minio_config.bucket_name,  # MinIO存储桶名（从配置读取）
                object_name=object_name,  # MinIO对象名称
                file_path=img_path,  # 本地文件路径
                # 关键规则：多后缀文件仅拆分最后一个，如test.tar.gz拆分为("test.tar", ".gz")。
                content_type=f"image/{os.path.splitext(img_path)[1][1:]}"
            )

            # 构造MinIO基础访问URL
            base_url = f"http://{minio_config.endpoint}/{minio_config.bucket_name}"

            return f"{base_url}/{object_name}"
        except Exception as e:
            self.logger.error(f"图片上传MinIO失败：{img_path}，错误信息：{str(e)}")

    def _merge_summary_and_url(self, summaries: Dict[str,str], urls:Dict[str,str]) -> Dict[str, Tuple[str,str]]:
        """
        合并图片摘要字典和URL字典，过滤掉上传失败无URL的图片
        :param summaries: 图片摘要字典，键：图片文件名，值：内容摘要
        :param urls: 图片URL字典，键：图片文件名，值：MinIO访问URL
        :return: 合并后的图片信息字典，键：图片文件名，值：(摘要, URL)元组
        """

        image_info = {}
        for img_file, summary in summaries.items():
            if url := urls.get(img_file):
                image_info[img_file] = (summary,url)

        return image_info

    def _process_md_file(self, md_content:str, image_info:Dict[str,Tuple[str,str]]) -> str:
        """
        核心功能：替换MD内容中的本地图片引用为MinIO远程引用
        替换规则：![原描述](本地路径) → ![图片摘要](MinIO访问URL)
        :param md_content: 原始MD文件内容
        :param image_info: 合并后的图片信息字典，键：图片文件名，值：(摘要, URL)
        :return: 替换后的新MD内容
        """
        # 遍历 image_info 字典的每一项：key=图片文件名，value=(摘要, 新URL)
        for img_file, (summary,new_url) in image_info.items():
            # 正则匹配MD图片标签，忽略大小写
            # 正则规则：![任意描述](任意路径+图片文件名+任意后缀)
            # re.escape: 转义图片文件名中的特殊字符，避免正则语法错误
            pattern = re.compile(r"!\[.*?\]\(.*?" + re.escape(img_file) + r".*?\)")

            # 匹配和替换
            md_content = pattern.sub(lambda m: f"![{summary}]({new_url})", md_content)

        self.logger.info(f"MD文件图片引用替换完成，共替换{len(image_info)}处图片引用")
        return md_content

    def _step_5_backup_new_md_file(self, origin_md_path:str, md_content:str) -> str:
        """
        步骤5：将处理后的MD内容保存为新文件（原文件不变，避免数据丢失）
        新文件命名规则：原文件名 + _new.md（如test.md → test_new.md）
        :param origin_md_path: 原始MD文件完整路径
        :param md_content: 处理后的新MD内容
        :return: 新MD文件的完整路径
        """
        # 构造新文件路径：替换原后缀为 _new.md
        new_md_file_name = os.path.splitext(origin_md_path)[0] + "_new.md"

        with open(new_md_file_name , 'w', encoding='utf-8') as f:
            f.write(md_content)

        self.logger.info(f"处理后MD文件已保存，新文件路径：{new_md_file_name}")

        return new_md_file_name