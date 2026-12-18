# 肖森芮 Siri · 个人工作周报 V2

原 Streamlit 应用，入口 streamlit_app.py，公开版 https://xiaosenrui-weekly-report.streamlit.app/ 。链接追加 ?date=2026-11-27 可打开指定一期。

- weekly-report.html 保留历史 article、data-date、原表格、早期附件和编辑器。不要用空模板覆盖档案。
- board.html 是四个视图和本地编辑逻辑。editorial.json 存放经过核对的历史摘要，只有对应原文一致才采用。未配置外部模型，新增内容使用本地规则提取，请在保存前核对。
- 新增一期：粘贴或导入 .md/.txt，使用二级或三级标题划分业务线，“事项：内容”分项。下周工作重点使用同名业务线标题。也可以直接填表。
- 修订摘要与进展、业务线配色、项目修订、工作成果链接和月度编辑在当前浏览器独立保存。项目状态只影响追踪页，有更新一期项目记录时展示新进展。手动合并可以撤回。
- 正式发布：先核对最新一期和历史期数，点击“另存看板”，将下载的 weekly-report.html 替换仓库根目录同名文件并提交到 main。备份含本浏览器全部修订，请先检查内容。只有发布更晚一期时才自动通知钉钉；手动 Actions 只预览。
- 月报按归档日期选取各期，按项目汇总，指标保留来源和原文时间口径；未记载完成日的交付物不以归档日代替。

本地运行：Python 3.12，先执行 python -m pip install -r requirements.txt，再执行 python -m streamlit run streamlit_app.py。
