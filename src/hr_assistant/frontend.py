import streamlit as st
from hr_assistant.frontend_config import get_api_url
from hr_assistant.frontend_api import load_identity

st.set_page_config(page_title="Deccan HR Assistant",page_icon="🏢",layout="wide")
st.title("Deccan Enterprise HR Assistant")
st.caption("Agno implementation · local synthetic-data demonstration")
base=st.sidebar.text_input("API URL", get_api_url())
if "username" not in st.session_state:
    username=st.sidebar.text_input("Demo username",placeholder="kavya.gill")
    if st.sidebar.button("Sign in"):
        st.session_state.username=username.strip()
        st.rerun()
else:
    st.sidebar.success(f"Signed in as {st.session_state.username}")
    if st.sidebar.button("Sign out"):
        del st.session_state.username
        st.rerun()
    info,error=load_identity(base, st.session_state.username)
    if error: st.error(error)
    else:
        st.sidebar.write(f"**Role:** {info['role']}")
        st.info(f"Role-aware access: {info['role']} · handbook tier {info['access_tier']}")
    question=st.chat_input("Ask an HR policy or personal HR question")
    if question:
        with st.chat_message("user"): st.write(question)
        with st.chat_message("assistant"):
            try:
                response=requests.post(f"{base}/chat",headers={"X-Demo-User":st.session_state.username},json={"question":question},timeout=120)
                if response.ok: st.write(response.json()["answer"])
                else: st.error(response.json().get("detail","Request failed"))
            except requests.RequestException: st.error("API is unavailable.")
