import streamlit as st
from google import genai
from google.genai import types
import json
import re
import time
from pathlib import Path

st.set_page_config(page_title="文稿除錯", page_icon="📝", layout="wide")

# ── 路徑 ──────────────────────────────────────────────────
DATA_DIR = Path(__file__).parent.parent / "data"
ZHIYU_FILE    = DATA_DIR / "zhiyu_list.txt"
ZHUIYU_FILE   = DATA_DIR / "zhuiyu_patterns.txt"
NCC_FILE      = DATA_DIR / "ncc_regulations.txt"

# ── 讀取詞庫（過濾空行與註解） ────────────────────────────
def load_list(filepath: Path) -> list[str]:
    if not filepath.exists():
        return []
    lines = filepath.read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]

def load_text(filepath: Path) -> str:
    if not filepath.exists():
        return ""
    return filepath.read_text(encoding="utf-8")

# ── 播報時長估算 ────────────────────────────────────────────
def estimate_broadcast_duration(text: str) -> dict:
    """估算中文文稿的播報時長（中文約 4.5 字/秒）"""
    clean_text = re.sub(r'[\[\(\（\【].*?[\]\)\）\】]', '', text)
    char_count = len(clean_text)
    seconds = round(char_count / 4.5)
    minutes = seconds // 60
    remaining_seconds = seconds % 60

    return {
        "total_chars": char_count,
        "estimated_seconds": seconds,
        "formatted": f"{minutes}分 {remaining_seconds}秒" if minutes > 0 else f"{seconds}秒"
    }

# ── 段落結構分析 ────────────────────────────────────────────
def analyze_structure(text: str) -> dict:
    """分析文稿的段落結構（導語/主體/結尾）"""
    paragraphs = [p.strip() for p in text.split('\n') if p.strip()]

    if not paragraphs:
        return {"total_paragraphs": 0, "analysis": "無有效段落"}

    intro = paragraphs[0] if paragraphs else ""
    intro_len = len(intro)

    body_paragraphs = paragraphs[1:-1] if len(paragraphs) > 2 else paragraphs[1:] if len(paragraphs) > 1 else []
    conclusion = paragraphs[-1] if len(paragraphs) > 1 else ""

    issues = []
    if intro_len < 30:
        issues.append("導語過短（<30字），應更明確")
    if intro_len > 150:
        issues.append("導語過長（>150字），應精簡")
    if len(body_paragraphs) < 2:
        issues.append("主體段落不足，詳述力度不夠")
    if not conclusion or len(conclusion) < 20:
        issues.append("結尾過短或缺失，應有適當結語")

    return {
        "total_paragraphs": len(paragraphs),
        "intro_length": intro_len,
        "body_count": len(body_paragraphs),
        "conclusion_length": len(conclusion),
        "structure_issues": issues,
        "is_well_structured": len(issues) == 0
    }

# ── API 設定 ──────────────────────────────────────────────
def get_client():
    try:
        return genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception:
        return None

# ── 顏色設定（七個類別） ──────────────────────────────────
CATEGORY_BG = {
    "錯別字":    "#ffcccc",
    "標點符號":  "#ffe0b2",
    "用語規範":  "#e8d5ff",
    "支語":      "#ffcce0",
    "贅語":      "#fff3cc",
    "邏輯問題":  "#cce5ff",
    "NCC法規疑慮": "#d4edda",
}
CATEGORY_BORDER = {
    "錯別字":    "#ff4444",
    "標點符號":  "#ff8800",
    "用語規範":  "#9933ff",
    "支語":      "#ff0066",
    "贅語":      "#cc8800",
    "邏輯問題":  "#0077cc",
    "NCC法規疑慮": "#28a745",
}

# ── 動態組合 Prompt ───────────────────────────────────────
def build_system_prompt(
    zhiyu: list[str],
    zhuiyu: list[str],
    guifan: str,
    ncc_text: str,
) -> str:
    zhiyu_block  = "、".join(zhiyu) if zhiyu else "（未設定）"
    zhuiyu_block = "\n".join(f"- {p}" for p in zhuiyu) if zhuiyu else "（未設定）"
    guifan_block = guifan.strip() or "（未提供，請依台灣新聞播報慣例判斷）"
    ncc_block    = ncc_text.strip() or "（未提供）"

    return f"""你是一位資深台灣電視新聞文字編輯，同時熟悉 NCC 廣播電視相關法規。

請針對以下七個項目檢查記者文稿，並以 JSON 格式回覆，不要加任何 markdown 或說明文字，只輸出純 JSON。

JSON 格式如下：
{{
  "issues": [
    {{
      "category": "錯別字",
      "original": "原文中有問題的文字片段（越精確越好）",
      "suggestion": "建議改為的文字",
      "reason": "簡短說明原因"
    }}
  ],
  "summary": "一句話總結這篇文稿的整體品質與最需修改之處"
}}

category 只能是以下七種之一：錯別字、標點符號、用語規範、支語、贅語、邏輯問題、NCC法規疑慮

【檢查項目說明】

1. 錯別字：字形相似、注音錯誤、同音異字

2. 標點符號：用法錯誤、缺漏、多餘

3. 用語規範：請依照以下內部規範文件判斷：
{guifan_block}

4. 支語：以下是完整的支語詞庫，文稿中出現任何一個都必須標示：
{zhiyu_block}

5. 贅語：以下是完整的贅語句型清單，出現即標示：
{zhuiyu_block}

6. 邏輯問題：前後矛盾、因果不通順、時間順序混亂；如需查核人名職稱、機構、數字等事實，請使用 Google Search 確認後再判斷，不可憑訓練資料猜測。

7. NCC法規疑慮：對照以下 NCC 法規與指導原則，若文稿內容疑似違反任何條文，請標示出問題片段，並於 reason 欄說明可能違反哪一條規定及原因。僅標示有明確違規疑慮的內容，不要過度警示。
{ncc_block}

【重要原則】
- original 必須是文稿中實際存在的字串，要能在原文中找到
- 只回報確定有問題的地方，不要過度挑剔
- 邏輯問題和 NCC法規疑慮的 original 填寫有疑慮的那個句子或片段
- 支語和贅語必須以詞庫為準，不在清單內的不要誤判
- NCC法規疑慮的 suggestion 欄填寫建議修改方向或注意事項
"""

# ── 套用 highlight 標記到原文 ─────────────────────────────
def annotate_text(original_text: str, issues: list) -> str:
    replacements = []
    for issue in issues:
        orig = issue.get("original", "")
        if not orig:
            continue
        idx = original_text.find(orig)
        if idx == -1:
            continue
        replacements.append((idx, len(orig), issue))

    replacements.sort(key=lambda x: x[0], reverse=True)
    text = original_text
    for idx, length, issue in replacements:
        cat   = issue.get("category", "")
        bg     = CATEGORY_BG.get(cat, "#ffcccc")
        border = CATEGORY_BORDER.get(cat, "#ff4444")
        orig   = issue.get("original", "")
        tooltip = f"{cat}｜建議：{issue.get('suggestion','')}｜{issue.get('reason','')}"
        marked = (
            f'<span style="background-color:{bg}; color:#111; '
            f'border-bottom:2px solid {border}; border-radius:3px; '
            f'padding:0 2px; cursor:help;" title="{tooltip}">{orig}</span>'
            f'<sup style="color:{border}; font-size:0.65em; margin-left:1px;">[{cat}]</sup>'
        )
        text = text[:idx] + marked + text[idx + length:]
    text = text.replace("\n", "<br>")
    return text

# ── 產出修改後文稿 ────────────────────────────────────────
def apply_corrections(original_text: str, issues: list) -> str:
    NO_AUTO_FIX = {"邏輯問題", "NCC法規疑慮"}
    replacements = []
    for issue in issues:
        orig = issue.get("original", "")
        sug  = issue.get("suggestion", "")
        if not orig or not sug or issue.get("category") in NO_AUTO_FIX:
            continue
        idx = original_text.find(orig)
        if idx == -1:
            continue
        replacements.append((idx, orig, sug))
    replacements.sort(key=lambda x: x[0], reverse=True)
    corrected = original_text
    for idx, orig, sug in replacements:
        corrected = corrected[:idx] + sug + corrected[idx + len(orig):]
    return corrected

# ════════════════════════════════════════════════════════
# 側邊欄：詞庫管理
# ════════════════════════════════════════════════════════
with st.sidebar:
    st.header("⚙️ 詞庫設定")

    with st.expander("🔴 支語詞庫", expanded=False):
        default_zhiyu = "\n".join(load_list(ZHIYU_FILE))
        zhiyu_input = st.text_area(
            "每行一個詞（# 開頭為註解）",
            value=default_zhiyu,
            height=200,
            key="zhiyu_input",
        )
        if st.button("💾 儲存支語詞庫"):
            ZHIYU_FILE.write_text(zhiyu_input, encoding="utf-8")
            st.success("已儲存")

    with st.expander("🟡 贅語句型", expanded=False):
        default_zhuiyu = "\n".join(load_list(ZHUIYU_FILE))
        zhuiyu_input = st.text_area(
            "每行一個句型（# 開頭為註解）",
            value=default_zhuiyu,
            height=200,
            key="zhuiyu_input",
        )
        if st.button("💾 儲存贅語句型"):
            ZHUIYU_FILE.write_text(zhuiyu_input, encoding="utf-8")
            st.success("已儲存")

    with st.expander("🟣 用語規範文件", expanded=False):
        guifan_input = st.text_area(
            "貼入內部用語規範",
            value=st.session_state.get("guifan_text", ""),
            height=200,
            placeholder="例：\n- 應說「警察」，不說「公安」\n- 金額單位統一用「元」",
            key="guifan_input",
        )
        if st.button("✅ 套用規範"):
            st.session_state["guifan_text"] = guifan_input
            st.success("已套用")

    with st.expander("🟢 NCC 法規條文", expanded=False):
        default_ncc = load_text(NCC_FILE)
        ncc_input = st.text_area(
            "NCC 法規與指導原則（可貼入新增條文）",
            value=default_ncc,
            height=300,
            key="ncc_input",
        )
        if st.button("💾 儲存 NCC 法規"):
            NCC_FILE.write_text(ncc_input, encoding="utf-8")
            st.success("已儲存")

# ════════════════════════════════════════════════════════
# 主介面
# ════════════════════════════════════════════════════════
st.title("📝 文稿除錯")
st.caption("錯誤直接標示在原文上，滑鼠移到標記可看修改建議")
st.markdown("---")

client = get_client()
if not client:
    st.error("找不到 GEMINI_API_KEY，請確認 .streamlit/secrets.toml 已設定。")
    st.stop()

script = st.text_area(
    "貼入記者文稿",
    height=300,
    placeholder="在此貼上要檢查的新聞稿...",
)

# ── 文稿快速分析（實時顯示）───────────────────────────────
if script.strip():
    col1, col2, col3, col4 = st.columns(4)

    duration_info = estimate_broadcast_duration(script)
    with col1:
        st.metric("播報時長", duration_info["formatted"], f"{duration_info['total_chars']} 字")

    structure_info = analyze_structure(script)
    with col2:
        st.metric("段落數", structure_info["total_paragraphs"],
                 "✓ 結構良好" if structure_info["is_well_structured"] else "⚠️ 需調整")

    with col3:
        st.metric("導語長度", f"{structure_info['intro_length']} 字",
                 "✓ 適當" if 30 <= structure_info['intro_length'] <= 150 else "⚠️ 不適當")

    with col4:
        st.metric("主體段落", str(structure_info['body_count']),
                 "✓ 足夠" if structure_info['body_count'] >= 2 else "⚠️ 不足")

    if structure_info["structure_issues"]:
        st.warning(f"📋 結構提示：{'; '.join(structure_info['structure_issues'])}")

if st.button("開始除錯", type="primary", disabled=not script.strip()):
    zhiyu_lines  = [l.strip() for l in st.session_state.get("zhiyu_input", "").splitlines()
                    if l.strip() and not l.strip().startswith("#")]
    zhuiyu_lines = [l.strip() for l in st.session_state.get("zhuiyu_input", "").splitlines()
                    if l.strip() and not l.strip().startswith("#")]
    guifan_text  = st.session_state.get("guifan_input", "")
    ncc_text     = st.session_state.get("ncc_input", load_text(NCC_FILE))

    system_prompt = build_system_prompt(zhiyu_lines, zhuiyu_lines, guifan_text, ncc_text)

    with st.spinner("AI 正在審稿中（含 NCC 法規比對）..."):
        try:
            response = None
            for attempt in range(1, 4):
                try:
                    response = client.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=script,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            tools=[types.Tool(google_search=types.GoogleSearch())],
                        ),
                    )
                    break
                except Exception as e:
                    if "503" in str(e) and attempt < 3:
                        wait = attempt * 5
                        st.toast(f"伺服器忙碌，{wait} 秒後重試（第 {attempt} 次）...")
                        time.sleep(wait)
                    else:
                        raise
            if response is None:
                raise RuntimeError("重試 3 次後仍失敗，請稍後再試。")
            raw = response.text.strip()
            raw = re.sub(r"^```json\s*", "", raw)
            raw = re.sub(r"^```\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)

            data   = json.loads(raw)
            issues = data.get("issues", [])
            summary = data.get("summary", "")

            st.markdown("---")

            # 圖例
            legend_html = " ".join(
                f'<span style="background:{bg}; color:#111; border-bottom:2px solid {CATEGORY_BORDER[cat]}; '
                f'padding:1px 6px; border-radius:3px; margin-right:8px; font-size:0.85em;">{cat}</span>'
                for cat, bg in CATEGORY_BG.items()
            )
            st.markdown(f"<p>{legend_html}</p>", unsafe_allow_html=True)

            # 標記原文
            st.subheader("標記結果")
            if issues:
                annotated = annotate_text(script, issues)
                st.markdown(
                    f'<div style="line-height:2.4; font-size:1.05em; color:#111; '
                    f'padding:20px; background:#f8f8f8; border:1px solid #ddd; border-radius:8px;">'
                    f'{annotated}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.success("✅ 未發現問題")

            # NCC 法規疑慮獨立區塊（若有）
            ncc_issues = [i for i in issues if i.get("category") == "NCC法規疑慮"]
            if ncc_issues:
                st.markdown("---")
                st.subheader(f"⚠️ NCC 法規疑慮（共 {len(ncc_issues)} 項）")
                st.caption("以下內容疑似涉及 NCC 法規，請法務或主管確認後再播出。")
                for issue in ncc_issues:
                    st.warning(
                        f"**問題片段：**「{issue.get('original','')}」\n\n"
                        f"**建議：** {issue.get('suggestion','')}\n\n"
                        f"**說明：** {issue.get('reason','')}"
                    )

            # 問題清單（其餘六類）
            other_issues = [i for i in issues if i.get("category") != "NCC法規疑慮"]
            if other_issues:
                st.markdown("---")
                st.subheader(f"問題清單（共 {len(other_issues)} 項）")
                for issue in other_issues:
                    cat    = issue.get("category", "")
                    bg     = CATEGORY_BG.get(cat, "#ffcccc")
                    border = CATEGORY_BORDER.get(cat, "#ff4444")
                    st.markdown(
                        f'<div style="border-left:4px solid {border}; padding:8px 14px; '
                        f'margin-bottom:10px; background:#fafafa; border-radius:0 6px 6px 0;">'
                        f'<span style="background:{bg}; color:#111; padding:1px 6px; '
                        f'border-radius:3px; font-size:0.85em; margin-right:6px;">{cat}</span>'
                        f'<span style="background:#eee; padding:1px 6px; border-radius:3px;">「{issue.get("original","")}」</span>'
                        f' → <b>{issue.get("suggestion","")}</b><br>'
                        f'<small style="color:#666;">{issue.get("reason","")}</small>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

            # 修改後文稿
            st.markdown("---")
            st.subheader("修改後文稿")
            corrected = apply_corrections(script, issues)
            st.code(corrected, language=None)
            if any(i.get("category") in {"邏輯問題", "NCC法規疑慮"} for i in issues):
                st.caption("⚠️ 邏輯問題與 NCC 法規疑慮需人工判斷，未自動修改，請依上方清單手動處理。")

            if summary:
                st.markdown("---")
                st.info(f"📋 {summary}")

        except json.JSONDecodeError:
            st.warning("回傳格式異常，顯示原始結果：")
            st.markdown(response.text)
        except Exception as e:
            st.error(f"發生錯誤：{e}")
