"""Enterprise Intelligent Document Assistant (EIDA) - Streamlit Frontend Application.

Provides authenticated multi-user interface for document ingestion, versioning,
hybrid RAG retrieval, citation verification, and conversational AI assistance.
"""

import os
import sys
from datetime import datetime
from pathlib import Path
import streamlit as st

# Ensure project root is in sys.path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

try:
    from frontend.api_client import EIDAClient
except ModuleNotFoundError:
    from api_client import EIDAClient


st.set_page_config(
    page_title="EIDA - Enterprise Document Assistant",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS styling for polished enterprise UI
st.markdown(
    """
    <style>
    .main-header {
        font-size: 2.1rem;
        font-weight: 700;
        color: #1E3A8A;
        margin-bottom: 0.2rem;
    }
    .sub-header {
        font-size: 1.05rem;
        color: #4B5563;
        margin-bottom: 1.5rem;
    }
    .status-badge-ready {
        background-color: #DEF7EC;
        color: #03543F;
        padding: 0.2rem 0.6rem;
        border-radius: 9999px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .status-badge-pending {
        background-color: #FEF08A;
        color: #713F12;
        padding: 0.2rem 0.6rem;
        border-radius: 9999px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .status-badge-failed {
        background-color: #FDE8E8;
        color: #9B1C1C;
        padding: 0.2rem 0.6rem;
        border-radius: 9999px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .citation-card {
        background-color: #F8FAFC;
        border-left: 4px solid #2563EB;
        padding: 0.75rem 1rem;
        border-radius: 0.375rem;
        margin-top: 0.5rem;
        margin-bottom: 0.5rem;
        font-size: 0.9rem;
    }
    .abstention-box {
        background-color: #FFFBEB;
        border-left: 4px solid #D97706;
        padding: 0.85rem 1rem;
        border-radius: 0.375rem;
        margin: 0.8rem 0;
        color: #92400E;
        font-weight: 500;
    }
    .metric-card {
        background-color: #FFFFFF;
        border: 1px solid #E5E7EB;
        border-radius: 0.5rem;
        padding: 1.25rem;
        text-align: center;
        box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Initialize Session State
if "token" not in st.session_state:
    st.session_state.token = None
if "user_email" not in st.session_state:
    st.session_state.user_email = None
if "current_conversation_id" not in st.session_state:
    st.session_state.current_conversation_id = None
if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []

client = EIDAClient()


def format_bytes(size: int | None) -> str:
    if not size or size <= 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def format_iso(iso_str: str | None) -> str:
    if not iso_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y %H:%M")
    except Exception:
        return iso_str[:16]


# -----------------------------------------------------------------------------
# SIDEBAR
# -----------------------------------------------------------------------------
with st.sidebar:
    st.title("🏢 EIDA Assistant")
    st.caption("Enterprise Intelligent Document Assistant")

    # Health & System Status
    readiness = client.readiness()
    if readiness.get("status") == "ready":
        st.success("🟢 System Operational (pgvector ready)", icon="✅")
    else:
        st.warning("🟡 System Degraded / Offline", icon="⚠️")

    st.divider()

    if st.session_state.token:
        st.write(f"👤 **Signed in as:**")
        st.code(st.session_state.user_email, language=None)

        if st.button("🚪 Logout", use_container_width=True):
            st.session_state.token = None
            st.session_state.user_email = None
            st.session_state.current_conversation_id = None
            st.session_state.chat_messages = []
            st.rerun()
    else:
        st.info("Please sign in or register to access enterprise documents and AI chat.")


# -----------------------------------------------------------------------------
# AUTHENTICATION SCREEN
# -----------------------------------------------------------------------------
if not st.session_state.token:
    st.markdown('<div class="main-header">Welcome to EIDA</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-header">Secure, grounded document intelligence with verified citations and multi-tenant isolation.</div>',
        unsafe_allow_html=True,
    )

    auth_tab1, auth_tab2 = st.tabs(["🔐 Sign In", "📝 Create Account"])

    with auth_tab1:
        st.subheader("Sign In to Your Workspace")
        with st.form("login_form"):
            login_email = st.text_input("Corporate Email", placeholder="user@company.com")
            login_password = st.text_input("Password", type="password")
            login_submit = st.form_submit_button("Sign In", use_container_width=True)

            if login_submit:
                if not login_email or not login_password:
                    st.error("Please enter both email and password.")
                else:
                    with st.spinner("Authenticating..."):
                        success, res = client.login(login_email.strip(), login_password)
                        if success:
                            st.session_state.token = res["access_token"]
                            st.session_state.user_email = login_email.strip().lower()
                            st.toast("Welcome back!", icon="🎉")
                            st.rerun()
                        else:
                            st.error(f"Authentication failed: {res}")

    with auth_tab2:
        st.subheader("Register New Account")
        with st.form("register_form"):
            reg_email = st.text_input("Email Address", placeholder="user@company.com")
            reg_password = st.text_input("Password (min 12 characters)", type="password")
            reg_confirm = st.text_input("Confirm Password", type="password")
            reg_submit = st.form_submit_button("Register Account", use_container_width=True)

            if reg_submit:
                if not reg_email or not reg_password:
                    st.error("Please fill in all fields.")
                elif reg_password != reg_confirm:
                    st.error("Passwords do not match.")
                elif len(reg_password) < 12:
                    st.error("Password must contain at least 12 characters.")
                else:
                    with st.spinner("Creating account..."):
                        success, res = client.register(reg_email.strip(), reg_password)
                        if success:
                            st.session_state.token = res["access_token"]
                            st.session_state.user_email = reg_email.strip().lower()
                            st.success("Account created successfully!")
                            st.rerun()
                        else:
                            st.error(f"Registration failed: {res}")

    st.stop()


# -----------------------------------------------------------------------------
# AUTHENTICATED WORKSPACE
# -----------------------------------------------------------------------------
token = st.session_state.token

main_tabs = st.tabs([
    "💬 AI Assistant",
    "📁 Document Management",
    "📊 Workspace Dashboard",
    "🕒 Conversation History",
])


# =============================================================================
# TAB 1: AI ASSISTANT / CHAT
# =============================================================================
with main_tabs[0]:
    st.subheader("🤖 Enterprise Document Assistant")
    st.caption("Ask questions across all your ready documents. Answers are strictly grounded with page and version citations.")

    col_ctrl1, col_ctrl2 = st.columns([3, 1])
    with col_ctrl2:
        top_k = st.slider("Retrieval Depth (Top-K Chunks)", min_value=1, max_value=10, value=5)
        if st.button("➕ Start New Conversation", use_container_width=True):
            st.session_state.current_conversation_id = None
            st.session_state.chat_messages = []
            st.rerun()

    # Active Conversation Indicator
    if st.session_state.current_conversation_id:
        st.info(f"Thread ID: `{st.session_state.current_conversation_id}`")

    # Render Chat History
    for msg in st.session_state.chat_messages:
        with st.chat_message(msg["role"]):
            if msg.get("abstained"):
                st.markdown(
                    f'<div class="abstention-box">⚠️ {msg["content"]}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(msg["content"])

            if msg.get("citations"):
                with st.expander(f"📚 Supporting Citations ({len(msg['citations'])})", expanded=False):
                    for idx, c in enumerate(msg["citations"], start=1):
                        page_info = f"Page {c['page_number']}" if c.get("page_number") else "Full Document"
                        st.markdown(
                            f"""
                            <div class="citation-card">
                                <strong>[{idx}] {c['document_title']}</strong> (Version {c['version_number']})<br>
                                <span>📍 {page_info} | Chunk Index #{c['chunk_index']}</span>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

    # Question Input
    user_prompt = st.chat_input("Ask a question about company policies, guidelines, or uploaded docs...")
    if user_prompt:
        # Display user message
        st.session_state.chat_messages.append({"role": "user", "content": user_prompt})
        with st.chat_message("user"):
            st.markdown(user_prompt)

        with st.chat_message("assistant"):
            with st.spinner("Retrieving relevant passages and synthesizing grounded answer..."):
                success, response = client.ask_question(
                    token=token,
                    question=user_prompt,
                    conversation_id=st.session_state.current_conversation_id,
                    top_k=top_k,
                )

                if success:
                    st.session_state.current_conversation_id = response["conversation_id"]
                    answer = response["answer"]
                    abstained = response["abstained"]
                    citations = response.get("citations", [])

                    if abstained:
                        st.markdown(
                            f'<div class="abstention-box">⚠️ {answer}</div>',
                            unsafe_allow_html=True,
                        )
                    else:
                        st.markdown(answer)

                    if citations:
                        with st.expander(f"📚 Supporting Citations ({len(citations)})", expanded=True):
                            for idx, c in enumerate(citations, start=1):
                                page_info = f"Page {c['page_number']}" if c.get("page_number") else "Full Document"
                                st.markdown(
                                    f"""
                                    <div class="citation-card">
                                        <strong>[{idx}] {c['document_title']}</strong> (Version {c['version_number']})<br>
                                        <span>📍 {page_info} | Chunk Index #{c['chunk_index']}</span>
                                    </div>
                                    """,
                                    unsafe_allow_html=True,
                                )

                    st.session_state.chat_messages.append({
                        "role": "assistant",
                        "content": answer,
                        "abstained": abstained,
                        "citations": citations,
                    })
                else:
                    st.error(f"Error querying assistant: {response}")


# =============================================================================
# TAB 2: DOCUMENT MANAGEMENT
# =============================================================================
with main_tabs[1]:
    st.subheader("📁 Upload and Manage Documents")

    # Document Upload Section
    with st.expander("📤 Upload New Document (PDF, DOCX, TXT)", expanded=False):
        uploaded_file = st.file_uploader(
            "Choose a document",
            type=["pdf", "docx", "txt"],
            help="Supported formats: PDF, DOCX, TXT up to 20MB.",
        )
        allow_dup = st.checkbox("Allow duplicate content upload", value=False)

        if st.button("Start Ingestion", disabled=(uploaded_file is None)):
            if uploaded_file:
                with st.spinner(f"Ingesting '{uploaded_file.name}'... (Parsing, Chunking, Generating Embeddings)"):
                    content_bytes = uploaded_file.read()
                    success, res = client.upload_document(
                        token=token,
                        filename=uploaded_file.name,
                        content=content_bytes,
                        allow_duplicate=allow_dup,
                    )
                    if success:
                        st.success(f"Document '{uploaded_file.name}' ingested successfully! (Version {res['version_number']}, {res['total_chunks']} chunks indexed)")
                        st.rerun()
                    else:
                        st.error(f"Ingestion failed: {res}")

    # Documents List
    st.markdown("### Your Documents")
    docs = client.list_documents(token=token)

    if not docs:
        st.info("No documents uploaded yet. Use the upload box above to index your first file.")
    else:
        for doc in docs:
            doc_id = doc["id"]
            status_class = (
                "status-badge-ready" if doc["status"] == "ready"
                else "status-badge-pending" if doc["status"] == "processing"
                else "status-badge-failed"
            )

            with st.container():
                c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
                with c1:
                    st.markdown(f"**📄 {doc['title']}**")
                    st.caption(f"Filename: `{doc['original_filename']}`")
                with c2:
                    st.markdown(f'<span class="{status_class}">{doc["status"].upper()}</span>', unsafe_allow_html=True)
                    st.caption(f"Active Version: v{doc.get('version_number', 1)} ({doc['version_count']} total)")
                with c3:
                    st.write(f"Size: {format_bytes(doc.get('file_size_bytes'))}")
                    st.caption(f"Updated: {format_iso(doc.get('updated_at'))}")
                with c4:
                    col_act1, col_act2 = st.columns(2)
                    with col_act1:
                        view_versions = st.button("Versions", key=f"ver_{doc_id}")
                    with col_act2:
                        del_btn = st.button("Delete", key=f"del_{doc_id}", type="secondary")

                # Versions viewer
                if view_versions:
                    versions = client.get_document_versions(token=token, document_id=doc_id)
                    st.write(f"**Version History for '{doc['title']}':**")
                    for v in versions:
                        st.markdown(f"- **Version {v['version_number']}** — Status: `{v['status']}` — Size: {format_bytes(v['file_size_bytes'])} — Uploaded: {format_iso(v['created_at'])}")

                # Delete Confirmation
                if del_btn:
                    with st.spinner(f"Deleting '{doc['title']}'..."):
                        del_ok, del_msg = client.delete_document(token=token, document_id=doc_id)
                        if del_ok:
                            st.success(f"Document '{doc['title']}' deleted successfully.")
                            st.rerun()
                        else:
                            st.error(f"Could not delete: {del_msg}")

                st.divider()


# =============================================================================
# TAB 3: WORKSPACE DASHBOARD
# =============================================================================
with main_tabs[2]:
    st.subheader("📊 Workspace Analytics & Health")

    docs = client.list_documents(token=token)
    conversations = client.list_conversations(token=token)

    total_docs = len(docs)
    ready_docs = sum(1 for d in docs if d["status"] == "ready")
    total_versions = sum(d["version_count"] for d in docs)
    total_conversations = len(conversations)

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.markdown(f'<div class="metric-card"><h2>{total_docs}</h2><span>Total Documents</span></div>', unsafe_allow_html=True)
    with m2:
        st.markdown(f'<div class="metric-card"><h2>{ready_docs}</h2><span>Ready for RAG</span></div>', unsafe_allow_html=True)
    with m3:
        st.markdown(f'<div class="metric-card"><h2>{total_versions}</h2><span>Document Versions</span></div>', unsafe_allow_html=True)
    with m4:
        st.markdown(f'<div class="metric-card"><h2>{total_conversations}</h2><span>Active Conversations</span></div>', unsafe_allow_html=True)

    st.markdown("### Technical Architecture Specs")
    st.markdown(
        """
        - **Embedding Model:** `sentence-transformers/all-MiniLM-L6-v2` (Local, 384 dimensions, cosine distance)
        - **Primary Datastore:** PostgreSQL 17 with `pgvector` extension and HNSW indexing
        - **Retrieval Engine:** Hybrid Fusion with Reciprocal Rank Fusion (RRF, k=60) combining vector similarity and full-text search (`ts_rank_cd`)
        - **Generation LLM:** Google Gemini Flash with strict JSON Schema and citation allowlist verification
        - **Security:** Argon2id password hashing, JWT Bearer authentication, and row-level tenant filtering
        """
    )


# =============================================================================
# TAB 4: CONVERSATION HISTORY
# =============================================================================
with main_tabs[3]:
    st.subheader("🕒 Historical Conversations")
    conversations = client.list_conversations(token=token)

    if not conversations:
        st.info("No prior conversation threads found.")
    else:
        for conv in conversations:
            c_id = conv["id"]
            col_info, col_actions = st.columns([4, 2])
            with col_info:
                st.markdown(f"**💬 {conv['title']}**")
                st.caption(f"Messages: {conv['message_count']} | Last Activity: {format_iso(conv['updated_at'])}")
            with col_actions:
                col_load, col_del = st.columns(2)
                with col_load:
                    if st.button("Load Chat", key=f"load_{c_id}"):
                        full_conv = client.get_conversation(token=token, conversation_id=c_id)
                        if full_conv:
                            st.session_state.current_conversation_id = c_id
                            st.session_state.chat_messages = []
                            for m in full_conv["messages"]:
                                st.session_state.chat_messages.append({
                                    "role": m["role"],
                                    "content": m["content"],
                                    "citations": m.get("citations", []),
                                })
                            st.toast("Conversation loaded!", icon="💬")
                            st.rerun()
                with col_del:
                    if st.button("Delete", key=f"del_conv_{c_id}", type="secondary"):
                        del_ok, _ = client.delete_conversation(token=token, conversation_id=c_id)
                        if del_ok:
                            if st.session_state.current_conversation_id == c_id:
                                st.session_state.current_conversation_id = None
                                st.session_state.chat_messages = []
                            st.rerun()

            st.divider()
