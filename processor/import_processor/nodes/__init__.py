# from processor.import_processor.base import BaseNode,setup_logging
# from processor.import_processor.nodes.node_entry import NodeEntry
# from processor.import_processor.nodes.node_pdf_to_md import NodePDFToMD
# from processor.import_processor.nodes.node_md_img import NodeMDImg
# from processor.import_processor.nodes.node_document_split import NodeDocumentSplit
# from processor.import_processor.nodes.node_item_name_recognition import NodeItemNameRecognition
# from processor.import_processor.nodes.node_bge_embedding import NodeBGEEmbedding
# from processor.import_processor.nodes.node_import_milvus import NodeImportMilvus
# import logging
# import json
#
# if __name__ == "__main__":
#     setup_logging()
#
#     init_state = {
#         "import_file_path": r"F:\workSpace\wh260316\doc\hak180产品安全手册.pdf",
#         "file_dir": r"F:\workSpace\wh260316\output"
#     }
#     node_entry = NodeEntry()
#     state = node_entry(init_state)
#
#     node_pdf_to_md = NodePDFToMD()
#     state = node_pdf_to_md(state)
#
#     # 执行核心处理流程
#     node_md_img = NodeMDImg()
#     state = node_md_img(state)
#
#     node_document_split = NodeDocumentSplit()
#     state = node_document_split(state)
#
#     node_item_name_recognition = NodeItemNameRecognition()
#     state = node_item_name_recognition(state)
#
#     node_bge_embedding = NodeBGEEmbedding()
#     state = node_bge_embedding(state)
#
#     node_import_milvus = NodeImportMilvus()
#     result = node_import_milvus(state)
#
#
#
#     logging.getLogger().info(json.dumps(result, ensure_ascii=False, indent=4))