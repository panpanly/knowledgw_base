from processor.import_processor.base import BaseNode, setup_logging
from processor.import_processor.state import ImportGraphState
from config.mineru_config import mineru_config
from processor.import_processor.exceptions import StateFieldError,FileProcessingError,ConfigurationError,PdfConversionError

from pathlib import Path
import requests
import time
import shutil
import zipfile

class NodePDFToMD(BaseNode):

    """
        pdf转md节点
        继承基础接口类：
        1. 必须定义节点名称
        2. 必须实现process方法
    """
    name = 'node_pdf_to_md'

    def process(self, state: ImportGraphState) -> ImportGraphState:
        """
        1. 校验PDF路径和输出目录
        :param state:
        :return:
        """

        # 1. 校验PDF路径和输出目录
        pdf_path_obj,file_dir_obj = self._step_1_validate_paths(state)

        # 2. 解析上传地址->上传文件->轮询文件状态
        zip_url = self._step_2_upload_and_poll(pdf_path_obj)

        # 3. 下载zip包并提取md文件
        md_path = self._step_3_download_and_extract(zip_url, file_dir_obj, pdf_path_obj.stem)

        # 4.读取md的内容
        with open(md_path ,'r', encoding="utf-8") as f:
            md_content = f.read()

        # 5. 更新state状态
        state['md_path'] = md_path
        state['md_content'] = md_content

        return state

    # 1. 校验PDF路径和输出目录
    def _step_1_validate_paths(self, state: ImportGraphState):
        """
        校验PDF路径和输出目录
        边界校验：
        1. pdf文件和输出目录非空校验，校验错误则报StateFieldError错误
        2. pdf文件有效性校验，校验错误则报FileProcessingError错误
        3. 输出目录的有效性校验，没有则递归创建
        :param state: 初始化状态
        :return: 返回pdf目录Path对象和输出目录的Path对象
        """

        # 1. pdf文件和输出目录非空校验，校验错误则报StateFieldError错误
        pdf_path = state.get('pdf_path')
        if not pdf_path:
            raise StateFieldError(field_name="pdf_path", expected_type=str)

        file_dir = state.get('file_dir')
        if not file_dir:
            raise StateFieldError(field_name="file_dir", expected_type=str)

        # 2. pdf文件有效性校验，校验错误则报FileProcessingError错误
        pdf_path_obj = Path(pdf_path)
        file_dir_obj = Path(file_dir)

        if not pdf_path_obj.exists():
            raise FileProcessingError(message=f"PDF文件{pdf_path_obj.name}不存在")

        # 3. 输出目录的有效性校验，没有则递归创建
        if not file_dir_obj.exists():
            self.logger.info(f"输出目录不存在，自动创建：{file_dir_obj.absolute()}")
            file_dir_obj.mkdir(parents=True,exist_ok=True)

        return pdf_path_obj, file_dir_obj

    # 2. 上传PDF文件到MinerU并轮训解析任务状态
    def _step_2_upload_and_poll(self, pdf_path_obj:Path):
        """
        上传PDF文件到MinerU并轮训解析任务状态
        核心流程: 获取上传链接 -> 上传文件 -> 轮询上传状态（完成/失败/超时）
        :param pdf_path_obj: 参数：pdf的Path对象
        :return: 解析结果ZIP下载包链接full_zip_url
        异常处理：配置解析错误（ConfigurationError），pdf获取上传链接以及上传失败（PdfConversionError），超时（TimeoutError）
        """

        # 1. 获取上传链接
        mineru_api_token = mineru_config.api_token
        mineru_base_url = mineru_config.base_url
        url = f"{mineru_base_url}/file-urls/batch"

        header = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {mineru_api_token}"
        }
        data = {
            "files": [
                {"name": pdf_path_obj.name}
            ],
            "model_version": "vlm"
        }

        # 获取上传链接和batch_id
        response = requests.post(url, headers = header, json = data)

        # 对响应结果进行校验
        if response.status_code != 200:
            raise PdfConversionError(message=f"获取上传链接失败：状态码：{response.status_code}，响应结果：{response}")

        result = response.json()
        if result.get('code') != 0:
            raise PdfConversionError(message=f"获取上传链接失败：返回数据：{result}")

        # 获取响应结果
        self.logger.info(f"响应结果：{result}")
        signed_url = result['data']['file_urls'][0]
        batch_id = result['data']['batch_id']

        # 2. 文件上传
        with open(pdf_path_obj, 'rb') as f:
            res_upload = requests.put(signed_url,data=f)
            if res_upload.status_code != 200:
                raise PdfConversionError(message=f"文件上传失败，状态码：{res_upload.status_code}，响应结果：{res_upload}")

            self.logger.info(f"文件上传成功！")

        # 3. 批量获取任务结果
        poll_url = f"{mineru_base_url}/extract-results/batch/{batch_id}"

        # 记录开始时间
        start_time = time.time()
        # 最大超时时间
        timeout_seconds = 600
        # 轮询间隔时间
        poll_interval = 3

        self.logger.info(f"【任务轮询】最大超时时间：{timeout_seconds}s, batch_id：{batch_id}")

        # 根据batch_id轮询任务状态，直到成功done
        while True:
            # 判断是否超出最大超时时间
            elapsed_time = time.time() - start_time
            if elapsed_time > timeout_seconds :
                raise TimeoutError(f"【任务轮询】超时，任务处理超{timeout_seconds}s，batch_id：{batch_id}")

            try:
                res_poll = requests.get(url = poll_url, headers = header, timeout=10)
            except Exception as e:
                self.logger.warning(f"【任务轮询】网络请求异常，{poll_interval}s后重试：{str(e)}，batch_id：{batch_id}")
                time.sleep(poll_interval)
                continue # 跳过后面的代码，直接进行下一轮循环

            # 处理http响应错误
            if res_poll.status_code != 200:
                raise PdfConversionError(message=f"【任务轮询】http请求失败，状态码：{res_poll.status_code}，响应内容：{res_poll}")

            # 解析轮询结果，校验轮询状态
            poll_data = res_poll.json()
            if poll_data['code'] != 0:
                raise PdfConversionError(message=f"【任务轮询】业务错误，返回数据：{poll_data}")

            extract_results = poll_data["data"]["extract_result"]

            # 获取结果
            result_item = extract_results[0]
            data_state = result_item['state']

            if data_state == "done":
                self.logger.info(f"【任务轮询】结束，总耗时：{int(elapsed_time)}s，batch_id={batch_id}")

                full_zip_url = result_item['full_zip_url']
                self.logger.info(f"【任务轮询】返回ZIP包下载链接：{full_zip_url}，bactch_id：{batch_id}")

                return full_zip_url

            elif data_state == 'failed':
                err_msg = result_item.get("err_msg", "未知错误，无具体信息")
                raise PdfConversionError(f"【任务轮询】解析任务失败！batch_id：{batch_id}，错误信息：{err_msg}")
            else:
                self.logger.info(
                    f"【任务轮询】处理中... 已耗时{int(elapsed_time)}s，状态：{data_state}， batch_id：{batch_id}")
                time.sleep(poll_interval)

    # 3. 下载zip包并提取md文件
    def _step_3_download_and_extract(self,zip_url: str, output_dir_obj: Path , pdf_stem:str) -> str:
        """
        下载zip文件并解压，然后提取目标md文件
        核心流程：下载zip -> 清理旧目录并解压 -> 查找md文件 -> 重命名统一与pdf同名
        :param zip_url: zip下载链接
        :param output_dir_obj: 目标文件目录
        :param pdf_stem: pdf文件名
        :return: 返回重新命名的与pdf文件同名的md文件
        异常：runtimeError(下载失败)
        """

        # 1. 下载zip包
        self.logger.info(f"【ZIP下载】开始下载zip包：{zip_url}...")
        response = requests.get(zip_url)

        # 对响应结果进行校验
        if response.status_code != 200:
            raise RuntimeError(f"【ZIP下载】zip包下载失败，状态码：{response.status_code}，响应信息：{response}")

        # 拼接zip包保存路径并保存
        zip_save_path = output_dir_obj / f"{pdf_stem}_result.zip"
        with open(zip_save_path, 'wb') as f:
            f.write(response.content)
        self.logger.info(f"【ZIP下载】zip下载成功，保存路径：{zip_save_path}")

        # 2. 查看目标文件夹是否存在，如果存在则删除重新创建（确保环境干净）
        extract_target_dir = output_dir_obj / pdf_stem
        if extract_target_dir.exists():
            shutil.rmtree(extract_target_dir)
        self.logger.info(f"【ZIP解压】已清空旧的解压目录：{extract_target_dir}")

        # 3. 创建解压目录
        extract_target_dir.mkdir(parents=True,exist_ok=True)

        # 4. 解压文件
        self.logger.info(f"【ZIP解压】开始解压ZIP包：{output_dir_obj} ...")
        with zipfile.ZipFile(zip_save_path , 'r') as zip_file_obj:
            zip_file_obj.extractall(extract_target_dir)
        self.logger.info(f"【ZIP解压】ZIP解压完成，解压目录：{extract_target_dir}")

        # 5. 重命名
        self.logger.info(f"【MD重命名】找到MinerU生成的full.md文件")
        target_md_file = extract_target_dir / "full.md"
        self.logger.info(f"【MD重命名】开始将full.md文件进行重命名")
        new_md_path = target_md_file.with_name(f"{pdf_stem}.md")
        target_md_file.rename(new_md_path)
        self.logger.info(f"【MD重命名】重命名成功，文件名：{pdf_stem}.md")

        return str(new_md_path.absolute())
