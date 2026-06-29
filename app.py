import streamlit as st

st.set_page_config(
    page_title="AINEWS 新聞稿處理系統",
    page_icon="📰",
    layout="wide",
)

st.title("📰 AINEWS 新聞稿處理系統")
st.markdown("---")

col1, col2 = st.columns(2)

with col1:
    st.subheader("📝 文稿除錯")
    st.write("檢查記者文稿的錯別字、支語、贅語、邏輯問題")
    if st.button("前往文稿除錯", use_container_width=True):
        st.switch_page("pages/1_文稿除錯.py")

with col2:
    st.subheader("🎙️ 主播稿頭與參考標題")
    st.write("自動產出主播稿頭與 3–4 個參考標題")
    if st.button("前往主播稿頭", use_container_width=True):
        st.switch_page("pages/2_主播稿頭與參考標題.py")
