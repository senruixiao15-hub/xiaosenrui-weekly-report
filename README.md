# xiaosenrui-weekly report
一个独立的 Streamlit 应用，内含截至 2026-12-04 的九期周报。可切换日期、编辑当期和导出 HTML 副本。保存修改仅影响当前浏览器，不修改其他读者看到的内容。更新正式内容时，请替换 weekly-report.html。

Streamlit Community Cloud：将本目录的三个应用文件放到同一 GitHub 仓库的根目录，创建应用时选择该仓库，入口填写 streamlit_app.py。公开查看请将应用可见性设为 Public。

本地运行：安装 Python 3.12，在本目录运行 python -m pip install -r requirements.txt，再运行 python -m streamlit run streamlit_app.py。
