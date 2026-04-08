import json

import streamlit as st
from openai import OpenAI

# -----------------------------
# CONFIG
# -----------------------------

def extract_text_response(response):
    if isinstance(response, str):
        if "data:" not in response:
            return response

        chunks = []
        for line in response.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue

            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue

            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                continue

            for choice in data.get("choices", []):
                delta = choice.get("delta", {})
                content = delta.get("content")
                if content:
                    chunks.append(content)

        parsed = "".join(chunks).strip()
        return parsed or response

    if hasattr(response, "choices"):
        return response.choices[0].message.content

    chunks = []
    for chunk in response:
        content = getattr(chunk.choices[0].delta, "content", None)
        if content:
            chunks.append(content)

    return "".join(chunks).strip()



BASE_URL = "http://localhost:8669/v1"

MAIN_MODEL = "oca/gpt-5.4"

CRITIC_MODELS = [
    "oca/gpt-oss-120b",
    "oca/llama4",
    "oca/grok4",
    "oca/openai-o3"
]

FALLBACK_CRITIC_MODELS = [
    "oca/gpt-5.4",
    "oca/gpt5-mini"
]

SYNTH_MODEL = "oca/gpt5-mini"

client = OpenAI(
    api_key="dummy",
    base_url=BASE_URL
)
# FUNCTIONS
# -----------------------------

def ask_model(model, messages):
    formatted_messages = []

    for message in messages:
        if isinstance(message, dict):
            formatted_messages.append(message)
            continue

        role, content = message
        normalized_role = "assistant" if role == "assistant" else "user"
        formatted_messages.append(
            {"role": normalized_role, "content": content}
        )

    response = client.chat.completions.create(
        model=model,
        messages=formatted_messages
    )

    return extract_text_response(response)


def format_history_for_prompt(chat_history, use_full_history, max_turns):
    if not chat_history:
        return "No prior conversation."

    if use_full_history:
        selected_history = chat_history
    else:
        slice_size = max_turns * 2
        selected_history = chat_history[-slice_size:]

    lines = []
    for role, content in selected_history:
        label = "Assistant" if role == "assistant" else "User"
        lines.append(f"{label}: {content}")

    return "\n\n".join(lines)


def critique_answer(question, answer, chat_history, use_full_history, max_turns):

    conversation_context = format_history_for_prompt(
        chat_history,
        use_full_history,
        max_turns
    )

    critiques = {}

    for model in CRITIC_MODELS:

        prompt = f"""
You are a brutally honest expert critic.

User question:
{question}

Conversation context:
{conversation_context}

Main model answer to critique:
{answer}

Return these sections:
1. Core weaknesses
2. Hidden assumptions
3. Missing opportunities
4. Better direction
5. A sharper follow-up question

Be precise and analytical.
"""

        critique = None

        for critic_model in [model] + FALLBACK_CRITIC_MODELS:
            try:
                critique = ask_model(
                    critic_model,
                    [{"role": "user", "content": prompt}]
                )
                break
            except Exception:
                continue

        if critique is None:
            critique = "Critique generation failed for this critic model."

        critiques[model] = critique

    return critiques


def combine_critiques(critiques):

    text = "\n\n".join(
        [f"{k} critique:\n{v}" for k, v in critiques.items()]
    )

    prompt = f"""
Combine these critiques into a better follow-up prompt
to improve the conversation with the main model.

Critiques:

{text}

Return only one strong improved prompt.
"""

    return ask_model(
        SYNTH_MODEL,
        [{"role": "user", "content": prompt}]
    )


# -----------------------------
# SESSION STATE
# -----------------------------

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

if "last_answer" not in st.session_state:
    st.session_state.last_answer = None

if "critiques" not in st.session_state:
    st.session_state.critiques = {}

if "combined_prompt" not in st.session_state:
    st.session_state.combined_prompt = ""

if "error_message" not in st.session_state:
    st.session_state.error_message = ""

if "use_full_history" not in st.session_state:
    st.session_state.use_full_history = True

if "max_turns" not in st.session_state:
    st.session_state.max_turns = 3

if "conversation_preview_turns" not in st.session_state:
    st.session_state.conversation_preview_turns = 4


# -----------------------------
# UI
# -----------------------------

st.set_page_config(page_title="Critique Workspace", layout="wide")

st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1rem;
            padding-bottom: 2rem;
            max-width: 1200px;
        }
        .hero-card {
            padding: 1rem 1.2rem;
            border-radius: 18px;
            background: linear-gradient(135deg, #111827 0%, #172554 100%);
            border: 1px solid rgba(255,255,255,0.08);
            margin-bottom: 1rem;
        }
        .soft-card {
            padding: 1rem;
            border-radius: 16px;
            background: rgba(15, 23, 42, 0.35);
            border: 1px solid rgba(148, 163, 184, 0.18);
            margin-bottom: 1rem;
        }
        .chat-msg {
            padding: 0.8rem 0.95rem;
            border-radius: 14px;
            margin-bottom: 0.75rem;
            border: 1px solid rgba(148, 163, 184, 0.16);
            background: rgba(15, 23, 42, 0.28);
        }
        .tiny-label {
            color: #93c5fd;
            font-size: 0.78rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            margin-bottom: 0.35rem;
        }
        .chat-scroll {
            max-height: 460px;
            overflow-y: auto;
            padding-right: 0.35rem;
            margin-bottom: 1rem;
        }
        .critique-scroll {
            max-height: 460px;
            overflow-y: auto;
            padding-right: 0.35rem;
            margin-bottom: 1rem;
        }
    </style>
    """,
    unsafe_allow_html=True
)

with st.sidebar:
    st.header("Critique Context")
    st.session_state.use_full_history = st.checkbox(
        "Use full conversation history",
        value=st.session_state.use_full_history
    )
    st.session_state.max_turns = st.slider(
        "Last N turns",
        min_value=1,
        max_value=10,
        value=st.session_state.max_turns,
        disabled=st.session_state.use_full_history
    )
    st.session_state.conversation_preview_turns = st.slider(
        "Visible conversation turns",
        min_value=2,
        max_value=12,
        value=st.session_state.conversation_preview_turns
    )

st.markdown(
    f"""
    <div class="hero-card">
        <h1 style="margin:0;">Multi-LLM Critique Workspace</h1>
        <p style="margin:0.45rem 0 0 0; opacity:0.9;">Main model: <strong>{MAIN_MODEL}</strong> · Critics: <strong>{', '.join(CRITIC_MODELS)}</strong></p>
    </div>
    """,
    unsafe_allow_html=True
)


# -----------------------------
# CHAT DISPLAY
# -----------------------------

left_col, right_col = st.columns([1.25, 1], gap="large")

with left_col:
    st.markdown('<div class="soft-card">', unsafe_allow_html=True)
    st.subheader("Conversation")

    if not st.session_state.chat_history:
        st.caption("Start a conversation, then run critique on the latest main-model answer.")

    visible_message_count = st.session_state.conversation_preview_turns * 2
    hidden_messages = max(0, len(st.session_state.chat_history) - visible_message_count)

    if hidden_messages > 0:
        st.caption(f"Showing latest {visible_message_count} messages. {hidden_messages} older messages hidden.")

    visible_history = st.session_state.chat_history[-visible_message_count:]
    st.markdown('<div class="chat-scroll">', unsafe_allow_html=True)
    for role, msg in visible_history:
        label = "User" if role == "user" else MAIN_MODEL
        st.markdown(
            f'<div class="chat-msg"><div class="tiny-label">{label}</div>{msg}</div>',
            unsafe_allow_html=True
        )
    st.markdown('</div>', unsafe_allow_html=True)

    user_input = st.text_area("Ask something", height=140, placeholder="Enter a question for the main model...")

    col1, col2 = st.columns(2)

    send = col1.button("Send to Main Model", use_container_width=True)
    critique_btn = col2.button("Run Critique", use_container_width=True)

    if st.session_state.error_message:
        st.error(st.session_state.error_message)

    if st.session_state.last_answer is None:
        st.info("Send a message to the main model first, then click Run Critique.")

    st.markdown('</div>', unsafe_allow_html=True)

with right_col:
    st.markdown('<div class="soft-card">', unsafe_allow_html=True)
    st.subheader("Critiques")

    if st.session_state.critiques:
        edited_critiques = {}
        
        st.markdown('<div class="critique-scroll">', unsafe_allow_html=True)

        for model, critique in st.session_state.critiques.items():
            with st.expander(model, expanded=False):
                edited = st.text_area(
                    model,
                    value=critique,
                    height=180,
                    key=f"critique_{model}"
                )
            edited_critiques[model] = edited

        st.session_state.critiques = edited_critiques
        st.markdown('</div>', unsafe_allow_html=True)
    else:
        st.caption("Critic models will appear here after you run critique.")

    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="soft-card">', unsafe_allow_html=True)
    st.subheader("Combined Prompt")

    if st.session_state.combined_prompt:
        edited_prompt = st.text_area(
            "Edit before sending",
            value=st.session_state.combined_prompt,
            height=220
        )

        if st.button("Send Combined Prompt to Main Model", use_container_width=True):
            st.session_state.chat_history.append(
                ("user", edited_prompt)
            )

            try:
                answer = ask_model(
                    MAIN_MODEL,
                    st.session_state.chat_history
                )

                st.session_state.chat_history.append(
                    ("assistant", answer)
                )

                st.session_state.last_answer = answer
                st.session_state.critiques = {}
                st.session_state.combined_prompt = ""
                st.session_state.error_message = ""
                st.rerun()
            except Exception as exc:
                st.session_state.error_message = f"Combined prompt send failed: {exc}"
                st.rerun()
    else:
        st.caption("The synthesized follow-up prompt will appear here after critique.")

    st.markdown('</div>', unsafe_allow_html=True)


# -----------------------------
# MAIN MODEL RESPONSE
# -----------------------------

if send and user_input:
    st.session_state.chat_history.append(("user", user_input))

    try:
        answer = ask_model(
            MAIN_MODEL,
            st.session_state.chat_history
        )

        st.session_state.chat_history.append(("assistant", answer))
        st.session_state.last_answer = answer
        st.session_state.error_message = ""

        st.rerun()
    except Exception as exc:
        st.session_state.error_message = f"Main model failed: {exc}"
        st.rerun()


# -----------------------------
# CRITIQUE
# -----------------------------

if critique_btn and st.session_state.last_answer:

    question = ""

    for role, msg in reversed(st.session_state.chat_history):
        if role == "user":
            question = msg
            break

    try:
        critiques = critique_answer(
            question,
            st.session_state.last_answer,
            st.session_state.chat_history,
            st.session_state.use_full_history,
            st.session_state.max_turns
        )

        st.session_state.critiques = critiques

        st.session_state.combined_prompt = combine_critiques(critiques)
        st.session_state.error_message = ""

        st.rerun()
    except Exception as exc:
        st.session_state.error_message = f"Critique failed: {exc}"
        st.rerun()

if critique_btn and not st.session_state.last_answer:
    st.session_state.error_message = "Run Critique needs an existing main-model answer first."
    st.rerun()