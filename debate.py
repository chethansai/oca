import time
from typing import Dict, List

import streamlit as st
import html
from openai import OpenAI


BASE_URL = "http://localhost:8669/v1"

client = OpenAI(
    api_key="dummy",
    base_url=BASE_URL
)
MODEL_ALIASES = {
    "oca/gpt5-mini": "GPT-5 mini",
    "oca/gpt-4.1": "GPT-4.1",
    "oca/llama4": "Llama 4",
    "oca/grok4": "Grok 4",
    "oca/openai-o3": "OpenAI o3",
    "oca/grok3": "Grok 3",
    "oca/gpt5": "GPT-5",
    "oca/gpt-5.1": "GPT-5.1",
    "oca/gpt-5.2": "GPT-5.2",
    "oca/gpt-5.4": "GPT-5.4",
    "oca/gpt-5.4-pro": "GPT-5.4 Pro",
    "oca/gpt-oss-120b": "GPT OSS 120B",
    "oca/grok4-fast-reasoning": "Grok 4 Fast",
    "oca/grok-code-fast-1": "Grok Code Fast",
}
MODEL_ACCENTS = {
    "oca/gpt5-mini": "#ffffff",
    "oca/gpt-4.1": "#8b5cf6",
    "oca/llama4": "#3b82f6",
    "oca/grok4": "#60a5fa",
    "oca/openai-o3": "#22c55e",
    "oca/grok3": "#06b6d4",
    "oca/gpt5": "#f59e0b",
    "oca/gpt-5.1": "#fb7185",
    "oca/gpt-5.2": "#14b8a6",
    "oca/gpt-5.4": "#a78bfa",
    "oca/gpt-5.4-pro": "#f97316",
    "oca/gpt-oss-120b": "#eab308",
    "oca/grok4-fast-reasoning": "#38bdf8",
    "oca/grok-code-fast-1": "#34d399",
}

models = [
    "oca/gpt-oss-120b",
    "oca/llama4",
    "oca/gpt-4.1",
    "oca/gpt-5.4",
    "oca/openai-o3",
    "oca/grok3",
    "oca/grok4",
    "oca/grok4-fast-reasoning",
    "oca/grok-code-fast-1",
    "oca/gpt5",
    "oca/gpt5-mini",
    "oca/gpt-5.1",
    "oca/gpt-5.2",
    "oca/gpt-5.4-pro"
]

DEFAULT_PROMPT = "Compare the best way to learn Python fast for a beginner with 30 minutes per day."


def build_messages(system_prompt: str, conversation: List[Dict[str, str]], prompt: str) -> List[Dict[str, str]]:
    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
    messages.extend(conversation)
    messages.append({"role": "user", "content": prompt})
    return messages


def stream_model_reply(model: str, prompt: str, system_prompt: str, temperature: float, conversation: List[Dict[str, str]]):
    response = client.chat.completions.create(
        model=model,
        messages=build_messages(system_prompt, conversation, prompt),
        temperature=temperature,
        stream=True
    )

    chunks: List[str] = []
    for chunk in response:
        content = getattr(chunk.choices[0].delta, "content", None)
        if content:
            chunks.append(content)
            yield "".join(chunks)


def get_single_response(model: str, prompt: str, system_prompt: str = "You are a helpful evaluator.") -> str:
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ],
        stream=False
    )
    return response.choices[0].message.content.strip()


def build_judge_prompt(question: str, outputs: Dict[str, str]) -> str:
    formatted = "\n\n".join(
        f"Model: {model}\nAnswer:\n{text}" for model, text in outputs.items()
    )
    return f"""
You are evaluating multiple AI answers to the same question.

Question:
{question}

Answers:
{formatted}

Return:
1. Best overall answer
2. Why it wins
3. Which model is best for clarity
4. Which model is best for depth
5. A final merged answer for the user

Be specific and concise.
""".strip()


def render_model_header(model: str, enabled: bool) -> str:
    label = html.escape(MODEL_ALIASES.get(model, model))
    accent = MODEL_ACCENTS.get(model, "#ffffff")
    toggle_class = "toggle-on" if enabled else "toggle-off"
    return f"""
    <div class="model-header">
        <div class="model-header-left">
            <div class="model-icon" style="color:{accent}; border-color:{accent}33;">✦</div>
            <div class="model-title-wrap">
                <div class="model-name">{label}</div>
                <div class="model-subtitle">{html.escape(model)}</div>
            </div>
        </div>
        <div class="model-header-actions">
            <span class="header-icon">⛶</span>
            <div class="{toggle_class}"></div>
        </div>
    </div>
    """


st.set_page_config(page_title="AI Fiesta Style Debate", layout="wide")

st.markdown(
    """
    <style>
        .block-container {
            padding-top: 0.8rem;
            padding-bottom: 1.2rem;
            max-width: 100%;
        }
        .stApp {
            background: #0d0f14;
            color: #f8fafc;
        }
        [data-testid="stSidebar"] {
            background: #121620;
            border-right: 1px solid rgba(255,255,255,0.06);
        }
        .hero {
            padding: 1rem 1.15rem;
            border-radius: 18px;
            background: linear-gradient(135deg, #10131b 0%, #131b2a 50%, #1b2441 100%);
            color: white;
            margin-bottom: 1rem;
            border: 1px solid rgba(255,255,255,0.08);
            box-shadow: 0 12px 30px rgba(0,0,0,0.18);
        }
        .app-shell {
            display: grid;
            grid-template-columns: 72px 1fr;
            gap: 1rem;
            align-items: start;
        }
        .left-rail {
            background: #10141d;
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 24px;
            min-height: 72vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 0.8rem;
            padding: 0.75rem 0.45rem;
            position: sticky;
            top: 0.8rem;
        }
        .rail-btn {
            width: 42px;
            height: 42px;
            display: flex;
            align-items: center;
            justify-content: center;
            border-radius: 14px;
            background: #181d29;
            border: 1px solid rgba(255,255,255,0.06);
            color: #e2e8f0;
            font-size: 1rem;
        }
        .main-panel {
            min-width: 0;
        }
        .metric-card {
            padding: 0.9rem 1rem;
            border-radius: 14px;
            background: rgba(255,255,255,0.03);
            border: 1px solid rgba(255,255,255,0.08);
        }
        .answer-strip {
            overflow-x: auto;
            overflow-y: hidden;
            padding-bottom: 0.85rem;
            scrollbar-width: thin;
            width: 100%;
        }
        .answer-strip-inner {
            display: flex;
            gap: 1rem;
            width: max-content;
            min-width: 100%;
            overflow-x: auto;
            overflow-y: hidden;
            align-items: stretch;
        }
        .answer-strip::-webkit-scrollbar {
            height: 10px;
        }
        .answer-strip::-webkit-scrollbar-thumb {
            background: rgba(148, 163, 184, 0.45);
            border-radius: 999px;
        }
        .answer-card {
            min-width: var(--card-width);
            width: var(--card-width);
            max-width: var(--card-width);
        }
        .model-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.75rem;
            margin-bottom: 0.7rem;
            padding: 0.7rem 0.8rem;
            border-radius: 16px;
            background: #111722;
            border: 1px solid rgba(255,255,255,0.08);
        }
        .model-header-left {
            display: flex;
            align-items: center;
            gap: 0.7rem;
            min-width: 0;
        }
        .model-icon {
            width: 34px;
            height: 34px;
            border-radius: 999px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: rgba(255,255,255,0.04);
            border: 1px solid rgba(255,255,255,0.08);
            font-size: 0.95rem;
            flex: 0 0 auto;
        }
        .model-title-wrap {
            min-width: 0;
        }
        .model-name {
            font-weight: 700;
            font-size: 0.97rem;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .model-subtitle {
            color: #94a3b8;
            font-size: 0.75rem;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .model-header-actions {
            display: flex;
            align-items: center;
            gap: 0.55rem;
        }
        .header-icon {
            color: #cbd5e1;
            font-size: 0.95rem;
        }
        .toggle-on {
            width: 36px;
            height: 22px;
            border-radius: 999px;
            background: linear-gradient(90deg, #22c55e, #4ade80);
            position: relative;
            flex: 0 0 auto;
        }
        .toggle-on::after {
            content: "";
            position: absolute;
            right: 2px;
            top: 2px;
            width: 18px;
            height: 18px;
            border-radius: 50%;
            background: white;
        }
        .toggle-off {
            width: 36px;
            height: 22px;
            border-radius: 999px;
            background: #374151;
            position: relative;
            flex: 0 0 auto;
        }
        .toggle-off::after {
            content: "";
            position: absolute;
            left: 2px;
            top: 2px;
            width: 18px;
            height: 18px;
            border-radius: 50%;
            background: #e5e7eb;
        }
        .answer-frame {
            background: #0f141d;
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 18px;
            min-height: var(--card-height);
            padding: 0.9rem;
        }
        .scroll-panel {
            height: calc(var(--card-height) - 84px);
            overflow-y: auto;
            overflow-x: hidden;
            padding-right: 0.35rem;
            scrollbar-width: thin;
            word-break: break-word;
            line-height: 1.7;
        }
        .prompt-pill {
            display: inline-flex;
            align-items: center;
            max-width: 100%;
            border-radius: 999px;
            padding: 0.55rem 0.9rem;
            background: #1a2130;
            color: #f8fafc;
            margin-bottom: 0.8rem;
            border: 1px solid rgba(255,255,255,0.08);
        }
        .scroll-panel::-webkit-scrollbar {
            width: 8px;
        }
        .scroll-panel::-webkit-scrollbar-thumb {
            background: rgba(148, 163, 184, 0.45);
            border-radius: 999px;
        }
        .chat-bubble {
            padding: 0.75rem 0.9rem;
            border-radius: 14px;
            margin-bottom: 0.6rem;
            border: 1px solid rgba(148, 163, 184, 0.2);
            background: rgba(15, 23, 42, 0.04);
        }
        .consensus-shell {
            display: flex;
            justify-content: center;
            margin: 0.8rem 0 0.9rem 0;
        }
        .consensus-bar {
            display: inline-flex;
            align-items: center;
            gap: 0.8rem;
            background: rgba(17, 23, 34, 0.96);
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 999px;
            padding: 0.35rem 0.45rem 0.35rem 0.9rem;
            box-shadow: 0 10px 30px rgba(0,0,0,0.22);
        }
        .consensus-copy {
            color: #e2e8f0;
            font-size: 0.9rem;
        }
        .consensus-chip {
            background: #ffffff;
            color: #111827;
            font-weight: 700;
            padding: 0.55rem 0.95rem;
            border-radius: 999px;
        }
        .locked-frame {
            background: #0f141d;
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 18px;
            min-height: calc(var(--card-height) + 56px);
            padding: 0.9rem;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }
        .upgrade-button {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 100%;
            border-radius: 999px;
            padding: 0.8rem 1rem;
            background: #ffffff;
            color: #111827;
            font-weight: 700;
        }
    </style>
    """,
    unsafe_allow_html=True
)

st.markdown(
    """
    <div class="hero">
        <h1 style="margin:0; font-size: 2rem;">Multi-Model Debate</h1>
        <p style="margin:0.5rem 0 0 0; opacity:0.9;">
            AI Fiesta-style side-by-side comparison using your local OpenAI-compatible endpoint.
        </p>
    </div>
    """,
    unsafe_allow_html=True
)

with st.sidebar:
    st.header("Debate Controls")
    system_prompt = st.text_area(
        "System instruction",
        value="You are a helpful expert. Give a practical, high-quality answer with clear reasoning.",
        height=100
    )
    selected_models = st.multiselect(
        "Choose models",
        models,
        default=["oca/gpt5-mini", "oca/gpt-4.1", "oca/grok4", "oca/openai-o3"]
    )
    card_width = st.slider("Card width", min_value=280, max_value=720, value=360, step=20)
    card_height = st.slider("Card height", min_value=420, max_value=900, value=620, step=20)
    temperature = st.slider("Temperature", min_value=0.0, max_value=1.5, value=0.7, step=0.1)
    start_new_chat = st.button("New Chat", use_container_width=True)
    run_judge = st.checkbox("Judge answers after debate", value=True)

st.markdown(
    f"""
    <style>
        :root {{
            --card-width: {card_width}px;
            --card-height: {card_height}px;
        }}
    </style>
    """,
    unsafe_allow_html=True
)

if "outputs" not in st.session_state:
    st.session_state.outputs = {}

if "judge_summary" not in st.session_state:
    st.session_state.judge_summary = ""

if "conversation" not in st.session_state:
    st.session_state.conversation = []

if "last_prompt" not in st.session_state:
    st.session_state.last_prompt = DEFAULT_PROMPT

if start_new_chat:
    st.session_state.outputs = {}
    st.session_state.judge_summary = ""
    st.session_state.conversation = []
    st.session_state.last_prompt = DEFAULT_PROMPT

active_models = selected_models if selected_models else ["oca/gpt5-mini", "oca/gpt-4.1", "oca/grok4"]

summary_col1, summary_col2, summary_col3 = st.columns(3)
with summary_col1:
    st.markdown(f'<div class="metric-card"><strong>Endpoint</strong><br>{BASE_URL}</div>', unsafe_allow_html=True)
with summary_col2:
    st.markdown(f'<div class="metric-card"><strong>Available models</strong><br>{len(models)}</div>', unsafe_allow_html=True)
with summary_col3:
    st.markdown(f'<div class="metric-card"><strong>Selected</strong><br>{len(selected_models)}</div>', unsafe_allow_html=True)

st.markdown('<div class="hero"><h1 style="margin:0; font-size:1.7rem;">AI Fiesta Style Compare</h1><p style="margin:0.45rem 0 0 0; opacity:0.88;">Compare multiple AI models side by side with a shared prompt and premium-style layout.</p></div>', unsafe_allow_html=True)

shell_col1, shell_col2 = st.columns([1, 18], gap="medium")

with shell_col1:
    with st.container(border=True):
        st.markdown('<div class="rail-btn">🔎</div>', unsafe_allow_html=True)
        st.markdown('<div class="rail-btn">💬</div>', unsafe_allow_html=True)
        st.markdown('<div class="rail-btn">⚙️</div>', unsafe_allow_html=True)
        st.markdown('<div class="rail-btn">👤</div>', unsafe_allow_html=True)
        st.markdown('<div class="rail-btn">⚡</div>', unsafe_allow_html=True)

with shell_col2:

    if st.session_state.conversation:
        last_user = next((m for m in reversed(st.session_state.conversation) if m["role"] == "user"), None)
        if last_user:
            st.markdown(
                f'<div class="chat-bubble"><strong>User</strong><br>{html.escape(last_user["content"])}</div>',
                unsafe_allow_html=True
            )

    row_width = len(active_models) * card_width
    st.markdown(
        f'<div class="answer-strip"><div class="answer-strip-inner" style="min-width:{row_width}px;">',
        unsafe_allow_html=True
    )
    card_columns = st.columns([card_width] * len(active_models), gap="medium")

    for index, model in enumerate(active_models):
        with card_columns[index]:
            st.markdown(render_model_header(model, True), unsafe_allow_html=True)
            current_answer = st.session_state.outputs.get(model, "No response yet. Ask something to compare the models.")
            prompt_text = html.escape(st.session_state.last_prompt if st.session_state.last_prompt else DEFAULT_PROMPT)
            st.markdown(
                f'''<div class="answer-frame"><div class="prompt-pill">{prompt_text}</div><div class="scroll-panel">{html.escape(current_answer).replace(chr(10), "<br>")}</div></div>''',
                unsafe_allow_html=True
            )
    st.markdown('</div></div>', unsafe_allow_html=True)

    st.markdown(
        '''<div class="consensus-shell"><div class="consensus-bar"><div class="consensus-copy">Want one combined answer from all models?</div><div class="consensus-chip">Generate Consensus →</div></div></div>''',
        unsafe_allow_html=True
    )

    if st.session_state.judge_summary:
        st.markdown(
            f'<div class="chat-bubble"><strong>Consensus</strong><br>{html.escape(st.session_state.judge_summary).replace(chr(10), "<br>")}</div>',
            unsafe_allow_html=True
        )

question = st.chat_input("Ask me anything...")

if question is not None and question.strip():
    if not selected_models:
        st.error("Select at least one model.")
    else:
        st.session_state.last_prompt = question
        st.session_state.outputs = {}
        st.session_state.judge_summary = ""
        st.session_state.conversation.append({"role": "user", "content": question})

        start_time = time.time()
        assistant_messages: List[str] = []

        for model in selected_models:
            text = ""

            try:
                conversation_context = st.session_state.conversation[:-1]
                for partial in stream_model_reply(model, question, system_prompt, temperature, conversation_context):
                    text = partial
                final_text = text.strip()
                st.session_state.outputs[model] = final_text
                assistant_messages.append(f"{model}:\n{final_text}")
            except Exception as exc:
                error_message = f"Error: {exc}"
                st.session_state.outputs[model] = error_message
                assistant_messages.append(f"{model}:\n{error_message}")

        st.session_state.conversation.append(
            {"role": "assistant", "content": "\n\n".join(assistant_messages)}
        )

        duration = time.time() - start_time
        st.success(f"Debate completed in {duration:.1f}s")

        if run_judge and st.session_state.outputs:
            with st.spinner("Judging model outputs..."):
                try:
                    judge_model = selected_models[0]
                    judge_prompt = build_judge_prompt(question, st.session_state.outputs)
                    st.session_state.judge_summary = get_single_response(judge_model, judge_prompt)
                except Exception as exc:
                    st.session_state.judge_summary = f"Judge step failed: {exc}"

        st.rerun()

