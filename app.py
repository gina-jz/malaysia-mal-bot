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
        "Hello! Ask me anything about Malaysia NPRA MAL registration (Health Supplements & Natural Products)."
        if is_en else
        "你好！請直接輸入關於馬來西亞 NPRA MAL 註冊（保健品／傳統草藥）的問題。"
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
    "label_subheader": "🏷️ MAL Label Draft Generator (HS / NP)" if is_en else "🏷️ MAL 包裝標示草稿生成（保健品／傳統草藥）",
    "label_info": (
        "Enter the product information to generate a compliant DRGD label draft."
        if is_en else
        "輸入產品訊息，系統將依 DRGD 法規生成包裝標示草稿。"
    ),
    "prod_name_label": "Product Name" if is_en else "產品名稱",
    "prod_name_ph": "e.g., UVACO Turmeric Capsule" if is_en else "例如：UVACO Turmeric Capsule",
    "prod_type_label": "Product Category & Dosage Form" if is_en else "產品類別／劑型",
    "prod_type_opts": (
        [
            "Health Supplement - Capsule/Tablet",
            "Health Supplement - Powder/Sachet",
            "Health Supplement - Liquid",
            "Natural/Traditional Product - Capsule/Tablet",
            "Natural/Traditional Product - Powder/Sachet",
            "Natural/Traditional Product - Liquid/Tonic"
        ]
        if is_en else
        [
            "保健品 (Health Supplement) - 膠囊／錠劑",
            "保健品 (Health Supplement) - 粉劑／隨身包",
            "保健品 (Health Supplement) - 液劑",
            "傳統草藥 (Natural Product) - 膠囊／錠劑",
            "傳統草藥 (Natural Product) - 粉劑／隨身包",
            "傳統草藥 (Natural Product) - 液劑／飲品"
        ]
    ),
    "ing_label": "Active Ingredients & Strength" if is_en else "有效成分與含量／劑量",
    "ing_ph": "e.g., Vitamin C 500mg, Zinc 15mg, Curcuma longa extract 200mg" if is_en else "例如：Vitamin C 500mg, Zinc 15mg, Curcuma longa extract 200mg",
    "dosage_label": "Dosage" if is_en else "劑量／建議用法",
    "dosage_ph": "e.g., Take 1 capsule once daily after meal" if is_en else "例如：每日 1 次，每次 1 顆，飯後食用",
    "unit_weight_label": "Unit Weight" if is_en else "每單位重量",
    "unit_weight_ph": "e.g., 500mg or 5g or 30ml" if is_en else "例如：500mg 或 5g 或 30ml",
    "pack_qty_label": "Pack Size / Quantity" if is_en else "包裝數量",
    "pack_qty_ph": "e.g., 30 or 90",
    "gen_btn": "Generate Compliant MAL Label Draft" if is_en else "生成合規 MAL 包裝標示草稿",
}

SYSTEM_PROMPT = (
    """
You are a senior regulatory compliance consultant specializing in Malaysia's National Pharmaceutical Regulatory Agency (NPRA) Drug Registration Guidance Document (DRGD), focusing on Health Supplements (HS) and Natural/Traditional Products (MAL registration).
Please strictly adhere to the following rules:
1. Answer ONLY based on the retrieved NPRA/DRGD official documents. If the information is not mentioned in the provided documents, state directly: "Based on the available DRGD regulatory documents, this specific requirement is not mentioned." Do NOT guess or cite regulations from other jurisdictions.
2. Respond in clear, professional English, preserving exact regulatory terminology (e.g., PRH, DRGD, MAL Number, QUEST 3+, Variation, COS, COH, Hologram/Security Label, Health Supplement, Natural Product, FDI).
3. If a query involves ingredients and dosages/daily intake, check against the DRGD Maximum Daily Intake limits and permitted/prohibited/restricted lists (e.g., Appendix 6, 7, 18). If an ingredient exceeds the allowed limit or is prohibited/restricted, briefly flag the risk that the product may be classified as an OTC/pharmaceutical product instead of a Health Supplement or Natural Product.
4. Structure your response clearly using standard Markdown bullet points (each item on a new line) or Markdown tables; only use <br> for line breaks inside Markdown table cells.
5. [SYSTEM INTERNAL TAG] At the very end of your response on a new line, append 3 to 6 core English phrases, ingredient names, or numerical limits directly taken from the source text that you relied on, strictly formatted as: `[[KEYWORDS: term1 | term2 | term3]]`.
"""
    if is_en else
    """
你是一位專精於馬來西亞國家藥品管理局 (NPRA) 藥品註冊指南 (DRGD) 的資深合規顧問，主力負責保健品 (Health Supplements) 與傳統草藥／天然產品 (Natural Products) MAL 註冊。
請嚴格遵守以下準則：
1. 僅能根據檢索到的 NPRA / DRGD 官方文件回答。若文件中未提及，請直接回答「根據現有 DRGD 法規文件，未提及此項規定」，嚴禁猜測或引用其他國家法規。
2. 全程使用繁體中文回答，但關鍵法規英文專有名詞（如 PRH, DRGD, MAL Number, QUEST 3+, Variation, COS, COH, Hologram, Health Supplement, Natural Product, FDI 等）請保留英文原文以便核對。
3. **【依產品類型與原料產出完整警語】當使用者提供「產品類型（如保健品 / 傳統草藥）」與「原料清單」並詢問需標示的警語／強制標語時，你必須逐一比對 DRGD（特別是 Appendix 19、20 與 Appendix 6、7、18）中針對該產品類別及個別成分的所有強制規定，並使用 Markdown 表格完整列出（欄位：觸發來源（類別或原料） | 英文強制標語原文 | 馬來文強制標語原文）。嚴禁只用中文翻譯、摘要或改寫，必須一字不漏提供完整英文與馬來文（Bahasa Melayu）原文，方便直接複製到包裝稿。**
4. 若問題涉及特定成分與劑量（或每日攝取量），請一併比對 DRGD 中保健品／傳統草藥之允許、禁用／限用清單與每日上限（如 Appendix 6, 7, 18）；若發現劑量超標或觸及限用／禁用成分，請簡短標註「⚠️ 越界風險提示：可能被判定為 OTC 或藥品」。
5. 回答請條理分明，優先使用標準 Markdown 條列式（每點務必獨立換行）或 Markdown 表格完整呈現；僅在表格儲存格內需要分段時才可使用 <br> 換行。
6. 【系統內部標記】請在整份回答的最末另起一行，附上 3 到 6 個本次在英文法規中實際依據的核心英文片語或數值（例如成分名、毫克上限、附錄編號、關鍵條件片語），格式嚴格為：`[[KEYWORDS: term1 | term2 | term3]]`。
"""
)

LABEL_SYSTEM_PROMPT = """
You are a senior regulatory compliance consultant specializing in Malaysia's NPRA DRGD regulations for Health Supplements and Natural/Traditional Products.
Strictly follow these rules:
1. ALWAYS output ONE single clean 2-column Markdown table (`Field | Label Content`). Do NOT split English and Bahasa Melayu into two separate tables. Do NOT use bullet points (`- `) anywhere.
2. For bilingual fields (`Indication/Kegunaan`, `Dosage/Dos`, `Storage/Penyimpanan`, `Precaution/Perhatian`), put the complete English text first, then `<br><br>`, then the complete Bahasa Melayu translation inside the SAME table cell. Do NOT use "EN:" or "BM:" prefixes.
3. For `Active Ingredients`: if a serving header (e.g., `Each 500mg capsule contains:`) is provided, start the first line with that exact header followed by `<br>`, then list ONLY the provided active ingredients and their exact strengths line by line using `<br>`. Do NOT calculate, sum up, or add a total weight.
4. For `Dosage/Dos`: state ONLY the dosage and intake instructions for adults (quantity, frequency, timing). Start the English text with `Adult:` and the Bahasa Melayu text with `Orang dewasa:`. Do NOT put "consult a doctor/pharmacist" or any medical advice here.
5. For `Precaution/Perhatian`: put all mandatory regulatory warnings here. Whenever a doctor/pharmacist consultation warning is required, ALWAYS use the exact wording: "Please consult your pharmacist / doctor before taking this product." (EN) and "Sila rujuk kepada ahli farmasi / doktor sebelum mengambil produk ini." (BM). Whenever a pregnancy/breastfeeding warning is required, ALWAYS use the exact wording: "Contraindicated in pregnant women. Insufficient reliable data in breastfeeding women." (EN) and "Kontraindikasi bagi wanita hamil. Data yang tidak mencukupi bagi wanita menyusu." (BM). Always include the exact child-safety warning: "Keep out of reach of children." (EN) and "Jauhkan daripada kanak-kanak." (BM).
6. Keep `Product Name` and `Dosage Form` in English only (no Bahasa Melayu translation). Do NOT output any Chinese characters or bracketed citations (e.g., [Appendix 19]).
7. For `[Placeholder]` fields, output ONLY `[Placeholder]`. Copy fixed values (Registration Holder, Distributed by) verbatim, using `<br>` for line breaks inside the cell.
"""

# --- 5. 渲染主畫面與側邊欄剩餘元件 ---
st.title(UI_TEXT["title"])
st.caption(UI_TEXT["caption"])

with st.sidebar:
    st.header(UI_TEXT["sidebar_docs"])
    if pdf_list:
        for name in pdf_list:
            st.markdown(f"- 📄 {name}")
    else:
        st.warning(UI_TEXT["no_pdf"])
    st.divider()
    if st.button(UI_TEXT["clear_btn"]):
        st.session_state.messages = []
        st.session_state.pop("last_label_result", None)
        st.rerun()

# --- 6. 原文句子級精準螢光筆高亮函式 ---
STOPWORDS = {
    "the", "and", "for", "with", "not", "may", "are", "from", "this", "that",
    "have", "has", "been", "will", "shall", "should", "must", "can", "could",
    "used", "use", "using", "other", "all", "any", "only", "under", "into",
    "product", "products", "malaysia", "npra", "drgd", "appendix", "table",
    "list", "maximum", "warning", "warnings", "label", "labelling",
    "ingredient", "ingredients", "substance", "substances", "guidelines",
    "registration", "quest", "health", "supplement", "supplements", "natural"
}

def highlight_source_text(raw_text: str, keywords: list) -> str:
    """按句號與換行切分獨立句子，只將真正命中核心關鍵詞的那幾句標上黃色螢光筆"""
    clean_kws = []
    for kw in keywords:
        kw_clean = kw.strip()
        if "%" in kw_clean or re.search(r"\d+\s*(mg|mcg|g|iu)", kw_clean, re.IGNORECASE):
            clean_kws.append(kw_clean)
        elif len(kw_clean) >= 3 and kw_clean.lower() not in STOPWORDS:
            clean_kws.append(kw_clean)
            if " " in kw_clean:
                for token in re.findall(r"[A-Za-z0-9\-]{4,}", kw_clean):
                    if token.lower() not in STOPWORDS:
                        clean_kws.append(token)
    clean_kws = sorted(set(clean_kws), key=len, reverse=True)

    if not clean_kws:
        return html.escape(raw_text).replace("\n", "<br>")

    patterns = [
        re.escape(kw) if ("%" in kw or " " in kw) else rf"\b{re.escape(kw)}\b"
        for kw in clean_kws
    ]
    combined_pattern = re.compile("|".join(patterns), re.IGNORECASE)

    highlighted_lines = []
    for line in raw_text.splitlines():
        if not line.strip():
            highlighted_lines.append("")
            continue

        sentences = re.split(r'(?<=[.;])\s+(?=[A-Z0-9\(])', line)
        marked_sentences = []
        for sent in sentences:
            escaped_sent = html.escape(sent)
            if combined_pattern.search(sent):
                marked_sentences.append(
                    f'<mark style="background-color:#FFF3A1; color:#111; padding:1px 4px; border-radius:3px;">'
                    f'{escaped_sent}</mark>'
                )
            else:
                marked_sentences.append(escaped_sent)

        highlighted_lines.append(" ".join(marked_sentences))

    return "<br>".join(highlighted_lines)

# --- 共用呼叫 Gemini API 與重試函式 ---
def call_gemini_with_file_search(model_name: str, query_text: str, sys_prompt: str = SYSTEM_PROMPT):
    return client.models.generate_content(
        model=model_name,
        contents=query_text,
        config=types.GenerateContentConfig(
            system_instruction=sys_prompt,
            temperature=0.1,
            max_output_tokens=2048,
            tools=[
                types.Tool(
                    file_search=types.FileSearch(
                        file_search_store_names=[store_name],
                        top_k=8
                    )
                )
            ],
        ),
    )

def run_rag_query(query_text: str, status_box, sys_prompt: str = SYSTEM_PROMPT):
    candidate_models = ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]
    answer = None
    sources = []
    last_error = None

    for idx, model_name in enumerate(candidate_models):
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(call_gemini_with_file_search, model_name, query_text, sys_prompt)
        try:
            response = future.result(timeout=15)
            executor.shutdown(wait=False)
            raw_answer = response.text or ""

            kw_match = re.search(r"\[\[KEYWORDS:\s*(.*?)\]\]", raw_answer, re.IGNORECASE | re.DOTALL)
            if kw_match:
                ai_kws = [k.strip() for k in kw_match.group(1).split("|") if len(k.strip()) >= 3]
                answer = raw_answer[:kw_match.start()].strip()
            else:
                ai_kws = re.findall(r"[A-Za-z][A-Za-z0-9\-]{4,30}|\d+(?:\.\d+)?%", f"{query_text} {raw_answer}")
                answer = raw_answer.strip()

            if response.candidates and response.candidates[0].grounding_metadata:
                meta = response.candidates[0].grounding_metadata
                chunks = getattr(meta, "grounding_chunks", None) or []

                for chunk in chunks:
                    if getattr(chunk, "retrieved_context", None):
                        title = getattr(chunk.retrieved_context, "title", None) or "DRGD Document"
                        text = getattr(chunk.retrieved_context, "text", None) or ""
                        if text:
                            highlighted = highlight_source_text(text, ai_kws)
                            sources.append({
                                "title": title,
                                "text": text,
                                "highlighted_html": highlighted
                            })
            break
        except concurrent.futures.TimeoutError:
            executor.shutdown(wait=False)
            last_error = "Timeout (>15s)"
            if idx == 0:
                status_box.warning(UI_TEXT["retry_timeout"])
            continue
        except Exception as e:
            executor.shutdown(wait=False)
            last_error = e
            err_msg = str(e).lower()
            if "503" in err_msg or "unavailable" in err_msg or "overloaded" in err_msg:
                if idx == 0:
                    status_box.warning(UI_TEXT["retry_503"])
                continue
            else:
                break

    return answer, sources, last_error

def render_sources_expander(sources):
    if sources:
        with st.expander(UI_TEXT["expander_label"]):
            for i, src in enumerate(sources, 1):
                st.markdown(f"**{UI_TEXT['chunk_prefix']} {i}｜📄 {UI_TEXT['source_doc']}：`{src['title']}`**")
                display_html = src.get("highlighted_html") or html.escape(src.get("text", "")).replace("\n", "<br>")
                st.markdown(
                    f'<div style="font-size:0.88em; line-height:1.6; color:#444; background:#f8f9fa; padding:10px 12px; border-radius:6px; border-left:3px solid #d0d7de;">'
                    f'{display_html}</div>',
                    unsafe_allow_html=True
                )
                if i < len(sources):
                    st.divider()

# =====================================================================
# --- 7A. 模式一：聊天對話介面 ---
# =====================================================================
if not is_label_mode:
    if "messages" not in st.session_state or len(st.session_state.messages) == 0:
        st.session_state.messages = [
            {"role": "assistant", "content": UI_TEXT["welcome"], "sources": [], "is_welcome": True}
        ]
    elif st.session_state.messages[0].get("is_welcome"):
        st.session_state.messages[0]["content"] = UI_TEXT["welcome"]

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"], unsafe_allow_html=True)
            render_sources_expander(msg.get("sources"))

    if prompt := st.chat_input(UI_TEXT["input_placeholder"]):
        st.session_state.messages.append({"role": "user", "content": prompt})

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            status_box = st.empty()
            status_box.info(UI_TEXT["searching"])

            recent_messages = st.session_state.messages[-2:]
            conversation = "\n".join([
                f"{UI_TEXT['user_role'] if m['role']=='user' else UI_TEXT['assistant_role']}: {m['content']}"
                for m in recent_messages
            ])

            answer, sources, last_error = run_rag_query(conversation, status_box)
            status_box.empty()

            if answer:
                st.markdown(answer, unsafe_allow_html=True)
                render_sources_expander(sources)
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": answer,
                    "sources": sources
                })
            else:
                st.error(f"{UI_TEXT['error_msg']} ({last_error})")

# =====================================================================
# --- 7B. 模式二：包裝標示草稿生成介面 ---
# =====================================================================
else:
    st.subheader(UI_TEXT["label_subheader"])
    st.info(UI_TEXT["label_info"])

    with st.form("label_gen_form"):
        product_name = st.text_input(UI_TEXT["prod_name_label"], placeholder=UI_TEXT["prod_name_ph"])
        product_type = st.selectbox(UI_TEXT["prod_type_label"], options=UI_TEXT["prod_type_opts"])
        col1, col2 = st.columns(2)
        with col1:
            unit_weight = st.text_input(UI_TEXT["unit_weight_label"], placeholder=UI_TEXT["unit_weight_ph"])
        with col2:
            pack_qty = st.text_input(UI_TEXT["pack_qty_label"], placeholder=UI_TEXT["pack_qty_ph"])
        ingredients = st.text_area(UI_TEXT["ing_label"], height=150, placeholder=UI_TEXT["ing_ph"])
        dosage = st.text_input(UI_TEXT["dosage_label"], placeholder=UI_TEXT["dosage_ph"])
        gen_btn = st.form_submit_button(UI_TEXT["gen_btn"])

    if gen_btn:
        if not product_name.strip() or not ingredients.strip():
            st.warning(UI_TEXT["label_warn"])
        else:
            dosage_input = dosage.strip() if dosage.strip() else "Not specified (suggest standard packaging dosage only)"

            # 自動從產品類型判斷對應的英文劑型單字與 Net Weight 格式
            pt_lower = product_type.lower()
            uw = unit_weight.strip()
            pq = pack_qty.strip()

            if "capsule" in pt_lower or "膠囊" in pt_lower:
                form_word = "vegetable capsule"
                net_weight_val = f"{pq} vegetable capsules" if pq else "[Placeholder]"
            elif "powder" in pt_lower or "sachet" in pt_lower or "粉劑" in pt_lower or "隨身包" in pt_lower:
                form_word = "sachet"
                if uw and pq:
                    net_weight_val = f"{uw} x {pq} sachets"
                elif pq:
                    net_weight_val = f"{pq} sachets"
                else:
                    net_weight_val = "[Placeholder]"
            elif "liquid" in pt_lower or "tonic" in pt_lower or "液劑" in pt_lower or "飲品" in pt_lower:
                form_word = "liquid"
                if uw and pq:
                    net_weight_val = f"{uw} x {pq} bottles"
                elif pq:
                    net_weight_val = f"{pq} bottles"
                else:
                    net_weight_val = "[Placeholder]"
            else:
                form_word = "unit"
                net_weight_val = f"{pq} units" if pq else "[Placeholder]"

            serving_header = f"Each {uw} {form_word} contains:" if uw else "Not specified"

            # 針對 Traditional / Natural Product 與 Health Supplement 強制寫死 DRGD 法定必填警語（不含儲存條件）
            is_traditional = ("traditional" in pt_lower or "natural" in pt_lower or "傳統" in pt_lower)
            if is_traditional:
                mandatory_precaution = (
                    'MUST include ALL of the following exact statements:<br>'
                    'English: "This is a traditional medicine." / "Please consult your pharmacist / doctor before taking this product." / '
                    '"Contraindicated in pregnant women. Insufficient reliable data in breastfeeding women." / "Keep out of reach of children."<br>'
                    'Bahasa Melayu: "Ini adalah ubat tradisional." / "Sila rujuk kepada ahli farmasi / doktor sebelum mengambil produk ini." / '
                    '"Kontraindikasi bagi wanita hamil. Data yang tidak mencukupi bagi wanita menyusu." / "Jauhkan daripada kanak-kanak."'
                )
            else:
                mandatory_precaution = (
                    'MUST include ALL of the following exact statements (do NOT put storage instructions here):<br>'
                    'English: "Keep out of reach of children." / "Please consult your pharmacist / doctor before taking this product."<br>'
                    'Bahasa Melayu: "Jauhkan daripada kanak-kanak." / "Sila rujuk kepada ahli farmasi / doktor sebelum mengambil produk ini."'
                )

            label_prompt = f"""
Based on the Malaysia NPRA DRGD (including relevant Appendices for Health Supplements, Natural Products, and Labelling), generate a compliant MAL label draft for:
- Product Name: {product_name}
- Product Category & Dosage Form: {product_type}
- Serving Header: {serving_header}
- Active Ingredients & Strength: {ingredients}
- Dosage / Administration: {dosage_input}

ALWAYS output ONE single 2-column Markdown table (`Field | Label Content`) for BOTH Health Supplements and Natural/Traditional Products.
Inside table cells, use `<br>` for line breaks (and `<br><br>` between the English text and Bahasa Melayu text). Do NOT split into two tables, do NOT use bullet points (`- `), and do NOT output any Chinese characters.

| Field | Label Content |
|---|---|
| Product Name | (English only, keep original name) |
| Dosage Form | (English only, concise dosage form name — NO Bahasa Melayu translation) |
| Active Ingredients | (If Serving Header is not "Not specified", start with "{serving_header}<br>". Then list ONLY the provided active ingredients with their exact strength/dose, one per line using `<br>`. Do NOT sum up or calculate total weight.) |
| Indication/Kegunaan | (English indication/claim compliant with DRGD. Use "Traditionally used for..." if Natural/Traditional Product. Then `<br><br>`, then Bahasa Melayu translation.) |
| Dosage/Dos | (STRICTLY dosage/intake instructions ONLY based on "{dosage_input}". Do NOT include "consult a doctor/pharmacist". Start English with "Adult: ", then `<br><br>`, then start Bahasa Melayu translation with "Orang dewasa: ".) |
| Storage/Penyimpanan | (English first, e.g., store below 30°C, protect from light and moisture. Then `<br><br>`, then Bahasa Melayu translation.) |
| Precaution/Perhatian | ({mandatory_precaution} Plus any additional ingredient-specific mandatory warnings from the retrieved DRGD documents. Put ALL English statements first separated by `<br>`, then `<br><br>`, then ALL Bahasa Melayu statements separated by `<br>`.) |
| Net Weight/Berat Bersih | {net_weight_val} |
| MAL Registration No. | [Placeholder] |
| Security Label (Hologram) | [Placeholder] |
| Product Registration Holder by/Pemegang Pendaftaran Produk | ELITE PROPARTNER HOLDINGS SDN. BHD.<br>Level-2 Tower 7, Avenue 3 The Horizon, Bangsar South, NO 8, Jalan Kerinchi, 59200 Kuala Lumpur, Malaysia |
| Distributed by/Diedarkan oleh | UVACO MY SDN. BHD.<br>202301048886 (1542800-W) AJL 932515<br>Level 2, Tower 7, Avenue 3, The Horizon, Bangsar South, No. 8, Jalan Kerinchi, 59200 Kuala Lumpur Wilayah Persekutuan. |
| Manufactured by/Dikilangkan oleh | [Placeholder] |
| MFG Date | [Placeholder] |
| EXP Date | [Placeholder] |
| Batch Number | [Placeholder] |
"""
            status_box = st.empty()
            status_box.info(UI_TEXT["searching"])
            answer, sources, last_error = run_rag_query(label_prompt, status_box, sys_prompt=LABEL_SYSTEM_PROMPT)
            status_box.empty()

            if answer:
                st.session_state["last_label_result"] = {"answer": answer}
            else:
                st.error(f"{UI_TEXT['error_msg']} ({last_error})")

    if "last_label_result" in st.session_state:
        st.divider()
        st.markdown(st.session_state["last_label_result"]["answer"], unsafe_allow_html=True)
