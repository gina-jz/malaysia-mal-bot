import concurrent.futures
import glob
import html
import os
import re
import time
from google import genai
from google.genai import types
import streamlit as st

# --- 1. 網頁基本設定 ---
st.set_page_config(
    page_title="馬來西亞 MAL 法規助理 | Malaysia MAL Regulatory Assistant",
    page_icon="💊",
    layout="centered"
)

# --- 2. 從 Streamlit Secrets 安全讀取 API Key ---
if "GEMINI_API_KEY" not in st.secrets:
    st.error("找不到 GEMINI_API_KEY / GEMINI_API_KEY not found. Please configure it in Streamlit Secrets.")
    st.stop()

client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])

# --- 簡易通關密碼驗證 ---
if "APP_PASSWORD" in st.secrets:
    if not st.session_state.get("authenticated", False):
        st.title("🔒 存取驗證 / Access Verification")
        with st.form("login_form", clear_on_submit=False):
            pwd = st.text_input("請輸入存取密碼 / Enter Access Password：", type="password")
            submitted = st.form_submit_button("進入系統 / Enter")
            if submitted:
                expected_pwd = str(st.secrets["APP_PASSWORD"]).strip()
                if pwd.strip() == expected_pwd:
                    st.session_state["authenticated"] = True
                    st.rerun()
                else:
                    st.error("❌ 密碼錯誤 / Incorrect password")
        st.stop()

# --- 3. 自動建立或讀取雲端 File Search 知識庫 ---
@st.cache_resource(show_spinner="Initializing Malaysia NPRA MAL regulatory knowledge base...")
def get_or_create_store():
    store_display_name = "Malaysia_NPRA_MAL_KB"
    for existing_store in client.file_search_stores.list():
        if existing_store.display_name == store_display_name:
            return existing_store.name

    store = client.file_search_stores.create(config={"display_name": store_display_name})
    pdf_files = sorted(glob.glob("mal_docs/*.pdf"))

    progress_text = st.empty()
    for idx, file_path in enumerate(pdf_files, 1):
        file_name = os.path.basename(file_path)
        progress_text.info(f"⏳ Indexing knowledge base ({idx}/{len(pdf_files)}): {file_name} ...")

        operation = client.file_search_stores.upload_to_file_search_store(
            file=file_path,
            file_search_store_name=store.name,
            config={"display_name": file_name},
        )
        for _ in range(20):
            if operation.done:
                break
            time.sleep(2)
            operation = client.operations.get(operation)

    progress_text.empty()
    return store.name

store_name = get_or_create_store()
pdf_list = [os.path.basename(p) for p in glob.glob("mal_docs/*.pdf")]

# --- 4. 雙語字典與側邊欄功能/語言切換器 ---
with st.sidebar:
    lang_choice = st.radio(
        "🌐 Language / 語言選擇",
        options=["繁體中文", "English"],
        horizontal=True
    )
    st.divider()
    mode_choice = st.radio(
        "🧭 Mode / 功能選擇",
        options=["💬 法規問答 / Q&A", "🏷️ 包裝標示生成 / Label Draft"]
    )
    st.divider()

is_en = (lang_choice == "English")
is_label_mode = (mode_choice == "🏷️ 包裝標示生成 / Label Draft")

UI_TEXT = {
    "title": "💊 Malaysia MAL Regulatory Assistant" if is_en else "💊 馬來西亞 MAL 法規助理",
    "caption": f"Knowledge base ready ({len(pdf_list)} DRGD / NPRA documents indexed)" if is_en else f"知識庫已就緒（共收錄 {len(pdf_list)} 份 DRGD / NPRA 法規文件）",
    "sidebar_docs": "Indexed Regulatory Documents" if is_en else "已收錄法規清單",
    "no_pdf": "No PDF files found in the mal_docs folder." if is_en else "mal_docs 資料夾內沒有找到 PDF 檔案",
    "clear_btn": "Clear Chat History" if is_en else "清除對話紀錄",
    "welcome": (
        "Hello! Ask me anything about Malaysia NPRA MAL registration (Health Supplements & Natural Products), DRGD requirements, ingredient limits/OTC classification risk, or labelling rules."
        if is_en else
        "你好！請直接輸入關於馬來西亞 NPRA MAL 註冊（保健品／傳統草藥）、DRGD 規範、原料每日上限（防誤判 OTC）或標籤規定與變更程序的問題。"
    ),
    "expander_label": (
        "📚 View Regulatory Sources & Excerpts (Yellow = Key References)"
        if is_en else
        "📚 查看參考法規來源與截取原文（黃底為重點引用句）"
    ),
    "chunk_prefix": "Excerpt" if is_en else "片段",
    "source_doc": "Source Document" if is_en else "來源文件",
    "input_placeholder": "Ask a DRGD / MAL regulatory question..." if is_en else "請輸入 MAL／DRGD 法規問題...",
    "searching": "🔍 Searching DRGD / NPRA regulatory documents..." if is_en else "🔍 正在檢索 DRGD / NPRA 法規文件...",
    "retry_timeout": "⚠️ Google server is busy (>15s), retrying automatically..." if is_en else "⚠️ Google 伺服器目前忙碌（超過 15 秒），正在自動重試中...",
    "retry_503": "⚠️ Google server is busy (503), retrying automatically..." if is_en else "⚠️ Google 伺服器目前忙碌（503），正在自動重試中...",
    "error_msg": "🚦 Google server is currently overloaded or timed out. Please wait 10 seconds and try again." if is_en else "🚦 Google 伺服器目前極度忙碌或連線超時，請稍候 10 秒再重新送出問題！",
    "user_role": "User" if is_en else "使用者",
    "assistant_role": "Consultant" if is_en else "顧問",
    # 包裝標示生成模式專用文字
    "label_subheader": "🏷️ MAL Label Draft Generator (HS / Natural Products)" if is_en else "🏷️ MAL 包裝標示草稿生成（保健品／傳統草藥）",
    "label_info": (
        "Enter the product name, category/dosage form, and active ingredients with strength per dose to generate a compliant bilingual (English / Bahasa Melayu) DRGD label draft."
        if is_en else
        "輸入產品名稱、類別／劑型與有效成分（含單次／每日劑量），系統將依 DRGD 法規自動生成英文＋馬來文雙語包裝標示草稿。"
    ),
