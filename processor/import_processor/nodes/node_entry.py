from processor.import_processor.base import BaseNode
from processor.import_processor.state import ImportGraphState
from processor.import_processor.exceptions import FileProcessingError, StateFieldError, ValidationError
from pathlib import Path


class NodeEntry(BaseNode):
    """
        入口节点
        继承基础节点:
        1. 必须定义节点名称
        2. 必须实现process方法

    """
    name = "node_entry"
    def process(self, state: ImportGraphState) -> ImportGraphState:
        """
        1. 获取状态：state.get('import_file_path')
        2. 判断路径是否为空，为空则报StateFieldError错误
        3. 解析文件，获取后缀名等信息，然后判断文件是否存在，文件不存在，则报FileProcessingError错误
        4. 解析出是md或pdf的文件之后，设置状态标记即state.is_md_read_enabled、state.md_path或state.is_pdf_read_enabled、state.pdf_path
        5. 提取标题作为元数据，更新state.file_title
        :param state: 初始化节点状态
        :return: 返回更新之后的节点状态
        """
        # 1. 获取状态，判断路径是否为空
        import_file_path = state.get('import_file_path')
        if not import_file_path:
            raise StateFieldError(field_name=import_file_path, expected_type=str)

        # 2. 解析文件，判断文件是否存在
        import_file_path_obj = Path(import_file_path)

        if not import_file_path_obj.exists():
            raise FileProcessingError(message=f"文件{import_file_path_obj.name}不存在")

        # 3. 解析文件，判断后缀，更新state
        if import_file_path_obj.suffix == '.pdf':
            state['is_pdf_read_enabled'] = True
            state['pdf_path'] = import_file_path
        elif import_file_path_obj.suffix == '.md':
            state['is_md_read_enabled'] = True
            state['md_path'] = import_file_path
        else:
            raise ValidationError(message=f"该文件的后缀格式{import_file_path_obj.suffix}不支持")

        # 4. 提取文件标题，作为元数据，更新到state中
        file_title = import_file_path_obj.stem
        state['file_title'] = file_title

        # 5. 返回更新后的state
        return state

