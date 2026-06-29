import streamlit as st
from google import genai
from google.genai import types
import json

st.set_page_config(page_title="主播稿頭與參考標題", page_icon="🎙️", layout="wide")

# ── 路徑與數據 ──────────────────────────────────────────
from pathlib import Path
DATA_DIR = Path(__file__).parent.parent / "data"
FORBIDDEN_WORDS_FILE = DATA_DIR / "forbidden_words.txt"

def load_forbidden_words() -> dict:
    if not FORBIDDEN_WORDS_FILE.exists():
        return {"header": [], "title": [], "vague": []}

    lines = FORBIDDEN_WORDS_FILE.read_text(encoding="utf-8").splitlines()
    result = {"header": [], "title": [], "vague": []}
    current_section = None

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            if "禁用詞" in line:
                current_section = "header" if "稿頭" in line else "title"
            elif "模糊句型" in line:
                current_section = "vague"
            continue
        if current_section:
            result[current_section].append(line)

    return result

# ── API 設定 ──────────────────────────────────────────────
def get_client():
    try:
        return genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    except Exception:
        return None

# ── 新聞類型設定 ──────────────────────────────────────────
NEWS_TYPES = {
    "硬新聞（政治/國際/災難）": {
        "tone": "語氣沉穩、精準、不帶情緒，開頭直接切入核心事件，用字簡練有力。",
        "example": "例：「台美關係出現新進展。美國國務院今天宣布⋯⋯」",
    },
    "民生新聞（消費/交通/天氣）": {
        "tone": "語氣親切、口語化，貼近日常生活，開頭以民眾利益或生活影響切入。",
        "example": "例：「颱風來了，出門要注意。根據氣象署⋯⋯」",
    },
    "社會案件（犯罪/事故/糾紛）": {
        "tone": "語氣客觀謹慎，避免渲染，用詞中立，開頭陳述事件發生，再帶出關鍵細節。",
        "example": "例：「北市一處住宅昨晚傳出火警，造成⋯⋯」",
    },
    "財經新聞（股市/經濟/企業）": {
        "tone": "語氣專業清晰，數字要唸清楚，開頭點出影響層面或關鍵數據。",
        "example": "例：「台股今天早盤震盪，加權指數開盤就跌破⋯⋯」",
    },
    "體育新聞（賽事/運動員/賽程）": {
        "tone": "語氣激昂、動感、充滿競技感，開頭直接報比賽結果或運動員表現，帶起觀眾興奮感。",
        "example": "例：「中華隊以 3:2 逆轉勝日本隊，晉級四強⋯⋯」",
    },
    "娛樂新聞（明星/影視/音樂）": {
        "tone": "語氣活潑、輕快、貼近娛樂八卦，開頭以明星動態或新聞性強的發展切入，營造話題感。",
        "example": "例：「知名歌手今晚宣布重磅消息，粉絲期待已久⋯⋯」",
    },
    "政治新聞（政策/會議/人事）": {
        "tone": "語氣嚴肅、中立、政策導向，開頭點出決策重點或政治人物發言，用字正式專業。",
        "example": "例：「行政院今日召開會議，通過新一波經濟振興方案⋯⋯」",
    },
}

def build_prompt(news_type: str, script: str, forbidden_words: dict) -> str:
    tone = NEWS_TYPES[news_type]["tone"]
    example = NEWS_TYPES[news_type]["example"]
    forbidden_header = "、".join(forbidden_words.get("header", [])) or "（無）"
    forbidden_title = "、".join(forbidden_words.get("title", [])) or "（無）"
    forbidden_vague = "、".join(forbidden_words.get("vague", [])) or "（無）"

    return f"""你是一位資深台灣電視新聞主播兼文字編輯。
請根據以下記者文稿，完成兩項任務。

【新聞類型】{news_type}
【語氣要求】{tone}
{example}

【任務一：主播稿頭】
- 長度：約 30 秒播報（繁體中文約 120–150 字）
- 要求：用主播播報的語氣改寫，呈現新聞最重要的 who/what/why，引導觀眾進入後續完整報導
- 結尾：自然收尾即可，**不需要**重複加入「記者 XX 有進一步的報導」類轉接語
- 禁止：不得以「民眾朋友」「各位觀眾」「大家好」等問候語開頭，直接切入新聞核心事件
- 禁用詞：{forbidden_header}

【任務二：參考標題】
- 數量：4 個
- 字數：每個標題 20–24 字，且同組標題字數必須相近（差距不超過 2 字），確保視覺一致
- 格式：標題要能單獨理解，不依賴內文補充
- 風格：符合台灣電視新聞標題慣例，直接、具體、不用問句
- 禁用詞：{forbidden_title}
- 禁用句型：{forbidden_vague}

【標題品質要求 — 避免敷衍模式】
標題必須有新聞價值，嚴禁以下敷衍寫法：
1. ❌ 不得過度通用：避免「X 對 Y 表示」「與⋯相關」「情況如何」
2. ❌ 不得簡單堆砌：避免「關於⋯事件」「某某事件發生」，要有具體動作或結果
3. ❌ 不得反覆文稿：文稿已說清楚的內容不重複，要挖掘新角度（影響面、原因、對比、後續）
4. ❌ 必須有動詞：避免虛弱的「與」「及」「和」，用「逆轉」「爆發」「翻盤」「砲轟」「宣布」等有力動詞
5. ❌ 宜含數字或時間：「台股大跌 300 點」比「股市波動」更有說服力；「今晚」比「近日」更有急迫感
6. ❌ 避免假疑問句：不用「你知道嗎？」「想了解嗎？」等廉價問法，改成陳述句
7. ✅ 標題應呈現新聞衝突點：比賽要有勝負、政策要有爭議或影響、事件要有翻轉或後果

【重要驗證說明】
- 稿頭字數：精確計算繁體中文字數，必須在 120-150 字內
- 標題字數：每個標題 20-24 字，四個標題字數差距不超過 2 字
- 禁用詞檢查：檢查稿頭和標題中是否包含提供的禁用詞
- has_greeting：檢查稿頭是否以「民眾朋友」「各位觀眾」「大家好」等開頭
- has_transfer_phrase：檢查稿頭結尾是否有「記者 XX 有進一步的報導」
- broadcast_duration_seconds：計算稿頭的播報秒數（中文約 4.5 字/秒）+ 標題播報時間（約 20 秒）
- quality_score：根據標題是否包含強動詞、具體數字、有衝突點判斷

【標題範例對比】
- 敷衍：「停電相關事件」 → 好的：「台中停電 48 小時 逾 200 萬戶停電」
- 敷衍：「某某人表達看法」 → 好的：「馬斯克批 X 審查扼殺言論自由」
- 敷衍：「比賽進行」 → 好的：「中華隊逆轉勝日本隊晉級四強」
- 敷衍：「會議召開」 → 好的：「行政院拍板新一波紓困方案 每戶補助最高 5 千元」

【類型別標題風格指南】

根據新聞類型，標題應採用以下風格特徵和用語模式。這些是台灣電視新聞的標準慣例，能夠快速傳達類型特性，增強標題辨識度。

【硬新聞（政治/國際/災難）】
- 常用動詞：宣布、決定、通過、簽署、批准、駁回、提出、宣布
- 常見數字/時間：預算數字、機構名稱、正式名稱、時間點（今天、週一等）
- 避免：模糊語氣、「據悉」「傳聞」「據報」
- 標題特徵：權威感、決策導向、簡潔有力、官方用語、新聞性強

【民生新聞（消費/交通/天氣）】
- 常用動詞：受影響、須注意、上漲、下跌、暴增、急漲、漲破、突現
- 常見數字/時間：百分比、金額、時間點（明日、週末、下週一）、溫度、風力
- 避免：「可能」「預期」「据说」、模糊指稱
- 標題特徵：生活感、實用性、切身相關、與民眾權益直接相連、資訊密度高

【社會案件（犯罪/事故/糾紛）】
- 常用動詞：翻轉、牽連、爆發、曝光、逮捕、查獲、釀成、造成、引發
- 常見數字/時間：案件編號、受害/涉及人數、死傷人數、金額、時間段（昨晚、近日）
- 避免：冗長敘述、過度渲染、無謂重複
- 標題特徵：戲劇張力、完結感、清晰交代事件因果、有衝突點、懸念轉折

【財經新聞（股市/經濟/企業）】
- 常用動詞：漲、跌、翻紅、創高、跌停、攻堅、反彈、鎖漲、急升
- 常見數字/時間：股價、點數、百分比、市值、漲幅、時間（開盤、收盤、週一）
- 避免：「可能會」「有望」、不確定用語、缺乏具體數據
- 標題特徵：專業性、數據驅動、量化、具體指標、市場導向

【體育新聞（賽事/運動員/賽程）】
- 常用動詞：逆轉、奪冠、晉級、刷新紀錄、爆冷、晉升、奪得、稱霸
- 常見數字/時間：比分、排名、成績、時間（今晚、明日、戰績）
- 避免：「比賽進行」「比賽展開」、無聊敘述、缺乏結果感
- 標題特徵：競技張力、結果為王、速度感、勝負分明、觀眾興奮點清晰

【娛樂新聞（明星/影視/音樂）】
- 常用動詞：宣布、曝光、認愛、合體、復出、解散、宣戰、回歸、驚喜現身
- 常見數字/時間：粉絲數、票房、排名、首週成績、時間（昨晚宣布、新年、週年）
- 避免：「有望」「據悉」、過度推測、不實傳聞
- 標題特徵：話題感、八卦味、故事性、粉絲關注點、新鮮感與意外感

【政治新聞（政策/會議/人事）】
- 常用動詞：拍板、推動、爭議、砲轟、澄清、回應、力挺、宣示、喊話
- 常見數字/時間：預算、票數、百分比、席次、會議名稱、時間
- 避免：「傳聞」「未證實」、含糊其詞、政治立場過度傾斜
- 標題特徵：正式感、對立面明確、政策導向、立場分明、權力運作透明

【回覆格式】

ONLY return valid JSON, no markdown or extra text:

{{
  "anchor_lead": {{
    "content": "（稿頭內容，120-150字）",
    "word_count": 0,
    "has_greeting": false,
    "has_transfer_phrase": false,
    "quality_issues": []
  }},
  "titles": [
    {{
      "content": "（標題一）",
      "word_count": 0,
      "consistency_check": "ok",
      "forbidden_words": [],
      "quality_score": "good|ok|needs_improvement"
    }},
    {{
      "content": "（標題二）",
      "word_count": 0,
      "consistency_check": "ok",
      "forbidden_words": [],
      "quality_score": "good|ok|needs_improvement"
    }},
    {{
      "content": "（標題三）",
      "word_count": 0,
      "consistency_check": "ok",
      "forbidden_words": [],
      "quality_score": "good|ok|needs_improvement"
    }},
    {{
      "content": "（標題四）",
      "word_count": 0,
      "consistency_check": "ok",
      "forbidden_words": [],
      "quality_score": "good|ok|needs_improvement"
    }}
  ],
  "broadcast_duration_seconds": 0,
  "validation_summary": "（整體品質評價）"
}}

【記者文稿如下】
{script}
"""

# ── 主介面 ───────────────────────────────────────────────
st.title("🎙️ 主播稿頭與參考標題")
st.caption("自動產出 30 秒主播稿頭與 4 個參考標題（含驗證檢查）")
st.markdown("---")

client = get_client()
if not client:
    st.error("找不到 GEMINI_API_KEY，請確認 .streamlit/secrets.toml 已設定。")
    st.stop()

forbidden_words = load_forbidden_words()

news_type = st.selectbox("新聞類型", list(NEWS_TYPES.keys()))

script = st.text_area(
    "貼入記者文稿",
    height=300,
    placeholder="在此貼上記者完稿...",
)

if st.button("產出稿頭與標題", type="primary", disabled=not script.strip()):
    with st.spinner("AI 正在撰寫中..."):
        try:
            prompt = build_prompt(news_type, script, forbidden_words)
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )

            raw = response.text.strip()
            raw = raw.replace("```json", "").replace("```", "").strip()

            data = json.loads(raw)

            st.markdown("---")
            st.subheader("✅ 主播稿頭")

            anchor = data.get("anchor_lead", {})
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("字數", anchor.get("word_count", 0), f"目標：120-150")
            with col2:
                has_greeting = "❌ 含問候語" if anchor.get("has_greeting") else "✓ 無問候語"
                st.write(has_greeting)
            with col3:
                has_transfer = "❌ 含轉接語" if anchor.get("has_transfer_phrase") else "✓ 無轉接語"
                st.write(has_transfer)

            st.write(anchor.get("content", ""))

            if anchor.get("quality_issues"):
                st.warning(f"⚠️ {', '.join(anchor['quality_issues'])}")

            st.markdown("---")
            st.subheader("✅ 參考標題")

            titles = data.get("titles", [])
            title_lengths = [t.get("word_count", 0) for t in titles]

            col1, col2 = st.columns(2)
            with col1:
                st.metric("標題字數範圍", f"{min(title_lengths) or 0}-{max(title_lengths) or 0}")
            with col2:
                consistency = "✓ 一致" if max(title_lengths) - min(title_lengths) <= 2 else "❌ 不一致"
                st.write(f"字數一致性：{consistency}")

            for i, title in enumerate(titles, 1):
                col1, col2 = st.columns([3, 1])
                with col1:
                    st.write(f"**{i}. {title.get('content', '')}**")
                with col2:
                    score = title.get("quality_score", "ok")
                    emoji = "✅" if score == "good" else "⚠️" if score == "ok" else "❌"
                    st.write(f"{emoji} {title.get('word_count', 0)}字")

                forbidden = title.get("forbidden_words", [])
                if forbidden:
                    st.caption(f"⚠️ 禁用詞：{', '.join(forbidden)}")

            st.markdown("---")
            broadcast_duration = data.get("broadcast_duration_seconds", 0)
            st.info(f"📺 播報時長估算：{broadcast_duration} 秒（含稿頭 + 標題）")

            validation = data.get("validation_summary", "")
            if validation:
                st.markdown(f"**📋 整體評價**\n{validation}")

        except json.JSONDecodeError as e:
            st.error(f"JSON 解析失敗：{e}")
            st.code(raw)
        except Exception as e:
            st.error(f"發生錯誤：{e}")
