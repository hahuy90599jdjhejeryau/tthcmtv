from __future__ import annotations

import csv
import html
import io
import json
import random
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

APP_DIR = Path(__file__).resolve().parent
DATA_FILE = APP_DIR / "questions.json"
LOCAL_DB = APP_DIR / "local_attempts.sqlite3"
SET_COUNTS = {1: 83, 2: 83, 3: 83}
SET_NAMES = {
    1: "Bài 1 – 83 câu đầu",
    2: "Bài 2 – 83 câu tiếp theo",
    3: "Bài 3 – 83 câu cuối trong PDF",
}

st.set_page_config(
    page_title="Ôn tập Tư tưởng Hồ Chí Minh",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data(show_spinner=False)
def load_questions() -> list[dict[str, Any]]:
    if not DATA_FILE.exists():
        raise FileNotFoundError("Không tìm thấy questions.json trong thư mục dự án.")
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) != 249:
        raise ValueError("questions.json không đúng cấu trúc 249 câu của bộ dữ liệu hiện tại.")
    for q in data:
        if not q.get("question") or len(q.get("options", [])) != 4:
            raise ValueError(f"Dữ liệu câu {q.get('source_number')} chưa đủ câu hỏi hoặc 4 phương án.")
    return data


QUESTIONS = load_questions()
QUESTION_BY_ID = {int(q["id"]): q for q in QUESTIONS}
QUESTIONS_BY_SET = {
    sid: [q for q in QUESTIONS if int(q["set_id"]) == sid]
    for sid in (1, 2, 3)
}


# ------------------------------ Backend ----------------------------------
def read_supabase_settings() -> tuple[str | None, str | None]:
    try:
        url = st.secrets.get("SUPABASE_URL") or st.secrets.get("supabase", {}).get("url")
        key = (
            st.secrets.get("SUPABASE_ANON_KEY")
            or st.secrets.get("SUPABASE_KEY")
            or st.secrets.get("supabase", {}).get("anon_key")
        )
        return (str(url).strip() if url else None, str(key).strip() if key else None)
    except Exception:
        return None, None


@st.cache_resource(show_spinner=False)
def get_supabase_client(url: str, key: str):
    from supabase import create_client
    return create_client(url, key)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_local_db() -> None:
    with sqlite3.connect(LOCAL_DB) as con:
        con.execute(
            """CREATE TABLE IF NOT EXISTS attempts (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                set_id INTEGER NOT NULL,
                set_name TEXT NOT NULL,
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                answers TEXT NOT NULL,
                current_index INTEGER NOT NULL DEFAULT 0,
                shuffle_questions INTEGER NOT NULL DEFAULT 0,
                shuffle_options INTEGER NOT NULL DEFAULT 0,
                score INTEGER,
                total INTEGER NOT NULL,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )"""
        )
        con.commit()


def get_backend() -> tuple[str, Any | None]:
    url, key = read_supabase_settings()
    if url and key:
        try:
            return "supabase", get_supabase_client(url, key)
        except Exception as exc:
            st.error(f"Không khởi tạo được Supabase: {exc}")
    init_local_db()
    return "local", None


def normalize_attempt(row: dict[str, Any], backend: str) -> dict[str, Any]:
    item = dict(row)
    if isinstance(item.get("answers"), str):
        try:
            item["answers"] = json.loads(item["answers"])
        except json.JSONDecodeError:
            item["answers"] = {}
    item["answers"] = item.get("answers") or {}
    item["current_index"] = int(item.get("current_index") or 0)
    item["set_id"] = int(item.get("set_id") or 1)
    item["total"] = int(item.get("total") or SET_COUNTS.get(item["set_id"], 83))
    item["shuffle_questions"] = bool(item.get("shuffle_questions"))
    item["shuffle_options"] = bool(item.get("shuffle_options"))
    return item


def list_attempts(backend: str, db: Any | None, user_id: str) -> list[dict[str, Any]]:
    if backend == "supabase":
        response = (
            db.table("quiz_attempts")
            .select("*")
            .eq("user_id", user_id)
            .order("started_at", desc=True)
            .execute()
        )
        rows = response.data or []
    else:
        with sqlite3.connect(LOCAL_DB) as con:
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute(
                "SELECT * FROM attempts WHERE user_id=? ORDER BY started_at DESC", (user_id,)
            ).fetchall()]
    return [normalize_attempt(r, backend) for r in rows]


def create_attempt(
    backend: str,
    db: Any | None,
    user_id: str,
    set_id: int,
    mode: str,
    shuffle_questions: bool,
    shuffle_options: bool,
) -> dict[str, Any]:
    now = utc_now()
    attempt = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "set_id": set_id,
        "set_name": SET_NAMES[set_id],
        "mode": mode,
        "status": "in_progress",
        "answers": {},
        "current_index": 0,
        "shuffle_questions": shuffle_questions,
        "shuffle_options": shuffle_options,
        "score": None,
        "total": SET_COUNTS[set_id],
        "started_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    if backend == "supabase":
        db.table("quiz_attempts").insert(attempt).execute()
    else:
        with sqlite3.connect(LOCAL_DB) as con:
            con.execute(
                """INSERT INTO attempts
                (id,user_id,set_id,set_name,mode,status,answers,current_index,
                 shuffle_questions,shuffle_options,score,total,started_at,updated_at,completed_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    attempt["id"], user_id, set_id, attempt["set_name"], mode,
                    "in_progress", "{}", 0, int(shuffle_questions), int(shuffle_options),
                    None, attempt["total"], now, now, None,
                ),
            )
            con.commit()
    return attempt


def save_attempt(backend: str, db: Any | None, attempt: dict[str, Any]) -> None:
    attempt["updated_at"] = utc_now()
    payload = {
        "answers": attempt["answers"],
        "current_index": int(attempt["current_index"]),
        "status": attempt["status"],
        "score": attempt.get("score"),
        "completed_at": attempt.get("completed_at"),
        "updated_at": attempt["updated_at"],
    }
    if backend == "supabase":
        db.table("quiz_attempts").update(payload).eq("id", attempt["id"]).eq("user_id", attempt["user_id"]).execute()
    else:
        with sqlite3.connect(LOCAL_DB) as con:
            con.execute(
                """UPDATE attempts SET answers=?, current_index=?, status=?, score=?,
                   completed_at=?, updated_at=? WHERE id=? AND user_id=?""",
                (
                    json.dumps(attempt["answers"], ensure_ascii=False),
                    payload["current_index"], payload["status"], payload["score"],
                    payload["completed_at"], payload["updated_at"], attempt["id"], attempt["user_id"],
                ),
            )
            con.commit()


def get_answer_text(question: dict[str, Any], letter: str | None) -> str:
    if not letter:
        return "Chưa chọn"
    return next((o["text"] for o in question["options"] if o["letter"] == letter), "")


def score_attempt(attempt: dict[str, Any]) -> int:
    score = 0
    for qid, chosen in attempt.get("answers", {}).items():
        q = QUESTION_BY_ID.get(int(qid))
        if q and chosen == q.get("correct"):
            score += 1
    return score


def order_for_attempt(attempt: dict[str, Any]) -> list[int]:
    ids = [int(q["id"]) for q in QUESTIONS_BY_SET[attempt["set_id"]]]
    if attempt.get("shuffle_questions"):
        random.Random(f"questions-{attempt['id']}").shuffle(ids)
    return ids


def options_for_attempt(attempt: dict[str, Any], question: dict[str, Any]) -> list[dict[str, str]]:
    opts = [dict(o) for o in question["options"]]
    if attempt.get("shuffle_options"):
        random.Random(f"options-{attempt['id']}-{question['id']}").shuffle(opts)
    return opts


def finish_attempt(backend: str, db: Any | None, attempt: dict[str, Any]) -> None:
    attempt["status"] = "completed"
    attempt["score"] = score_attempt(attempt)
    attempt["completed_at"] = utc_now()
    save_attempt(backend, db, attempt)


# ------------------------------ UI helpers -------------------------------
def safe_card(question: dict[str, Any], position: int, total: int) -> None:
    prompt = html.escape(question["question"])
    st.markdown(
        f"""<div class='question-card'>
          <div class='question-kicker'>CÂU {question['source_number']} · VỊ TRÍ {position}/{total}</div>
          <div class='question-text'>{prompt}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def show_feedback(question: dict[str, Any], chosen: str) -> None:
    correct = question["correct"]
    correct_text = get_answer_text(question, correct)
    if chosen == correct:
        st.success("✅ Chính xác!")
    else:
        st.error(f"❌ Chưa chính xác. Đáp án: {correct}. {correct_text}")
    st.caption(question.get("explanation") or "Đáp án được lấy theo phần in đậm/nghiêng trong PDF gốc.")


def render_metrics(attempt: dict[str, Any], total: int) -> None:
    answers = attempt.get("answers", {})
    done = len(answers)
    right = score_attempt(attempt)
    wrong = max(0, done - right)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Đã làm", f"{done}/{total}")
    c2.metric("Đúng", right)
    c3.metric("Sai", wrong)
    c4.metric("Tỷ lệ đúng", f"{(right / done * 100):.1f}%" if done else "—")
    st.progress(min(1.0, done / total))


def render_completed_review(attempt: dict[str, Any], order: list[int]) -> None:
    total = len(order)
    score = int(attempt.get("score") or 0)
    st.success(f"Đã hoàn thành lượt làm: {score}/{total} câu đúng ({score / total * 100:.1f}%).")
    render_metrics(attempt, total)
    wrong_ids = [qid for qid in order if attempt["answers"].get(str(qid)) != QUESTION_BY_ID[qid]["correct"]]
    if not wrong_ids:
        st.balloons()
        st.info("Bạn đã trả lời đúng toàn bộ câu hỏi trong bài này.")
        return
    st.subheader(f"Xem lại {len(wrong_ids)} câu chưa đúng")
    for qid in wrong_ids:
        q = QUESTION_BY_ID[qid]
        chosen = attempt["answers"].get(str(qid))
        with st.expander(f"Câu {q['source_number']} · Đáp án của bạn: {chosen or 'Chưa làm'} · Đáp án đúng: {q['correct']}"):
            st.write(q["question"])
            st.write(f"**Bạn chọn:** {chosen or 'Chưa làm'} — {get_answer_text(q, chosen)}")
            st.write(f"**Đáp án đúng:** {q['correct']} — {get_answer_text(q, q['correct'])}")
            st.caption(q.get("explanation", ""))


def render_attempt(backend: str, db: Any | None, attempt: dict[str, Any]) -> None:
    qset = QUESTIONS_BY_SET[attempt["set_id"]]
    order = order_for_attempt(attempt)
    total = len(order)
    attempt["current_index"] = max(0, min(int(attempt.get("current_index", 0)), total - 1))
    st.markdown(f"## {html.escape(attempt['set_name'])}")
    st.caption(f"Chế độ: {attempt['mode']} · Trạng thái: {'Đã hoàn thành' if attempt['status']=='completed' else 'Đang làm'}")
    render_metrics(attempt, total)

    if attempt["status"] == "completed":
        render_completed_review(attempt, order)
        return

    idx = attempt["current_index"]
    qid = order[idx]
    question = QUESTION_BY_ID[qid]
    safe_card(question, idx + 1, total)

    displayed_options = options_for_attempt(attempt, question)
    choice_values = [f"{o['letter']}. {o['text']}" for o in displayed_options]
    choice_to_letter = {f"{o['letter']}. {o['text']}": o["letter"] for o in displayed_options}
    saved_letter = attempt["answers"].get(str(qid))
    default_index = next((i for i, o in enumerate(displayed_options) if o["letter"] == saved_letter), None)
    selected = st.radio(
        "Chọn một phương án",
        options=choice_values,
        index=default_index,
        key=f"answer_{attempt['id']}_{qid}",
        label_visibility="collapsed",
    )
    if selected:
        chosen = choice_to_letter[selected]
        if attempt["answers"].get(str(qid)) != chosen:
            attempt["answers"][str(qid)] = chosen
            save_attempt(backend, db, attempt)
        if attempt["mode"] == "Luyện tập":
            show_feedback(question, chosen)
        else:
            st.info("Đã lưu lựa chọn. Đáp án sẽ được hiển thị sau khi bạn nộp bài.")

    # The question navigator shows original source numbers while ordering by this attempt.
    nav_options = list(range(total))
    jump_index = st.selectbox(
        "Đi nhanh đến câu",
        options=nav_options,
        index=idx,
        format_func=lambda n: f"Câu {QUESTION_BY_ID[order[n]]['source_number']}" + (" ✓" if str(order[n]) in attempt["answers"] else " · Chưa làm"),
        key=f"jump_{attempt['id']}_{idx}",
    )
    if jump_index != idx:
        attempt["current_index"] = jump_index
        save_attempt(backend, db, attempt)
        st.rerun()

    left, mid, right = st.columns([1, 2, 1])
    with left:
        if st.button("← Câu trước", disabled=idx == 0, use_container_width=True):
            attempt["current_index"] = idx - 1
            save_attempt(backend, db, attempt)
            st.rerun()
    with mid:
        st.caption(f"Đang ở vị trí {idx + 1}/{total} · Đã lưu tự động")
    with right:
        if st.button("Câu tiếp →", disabled=idx == total - 1, use_container_width=True):
            attempt["current_index"] = idx + 1
            save_attempt(backend, db, attempt)
            st.rerun()

    st.divider()
    unanswered = total - len(attempt["answers"])
    if attempt["mode"] == "Thi thử":
        if unanswered:
            st.warning(f"Bạn còn {unanswered} câu chưa chọn. Có thể nộp bài bất cứ lúc nào.")
        if st.button("Nộp bài thi", type="primary", use_container_width=True):
            finish_attempt(backend, db, attempt)
            st.rerun()
    else:
        if unanswered == 0:
            st.success("Bạn đã trả lời đủ các câu trong bài.")
        if st.button("Kết thúc lượt ôn và lưu kết quả", type="primary", use_container_width=True):
            finish_attempt(backend, db, attempt)
            st.rerun()


def attempts_to_csv(attempts: list[dict[str, Any]]) -> bytes:
    sio = io.StringIO()
    writer = csv.writer(sio)
    writer.writerow(["Lượt làm", "Bài", "Chế độ", "Trạng thái", "Câu trong PDF", "Đáp án chọn", "Đáp án đúng", "Kết quả"])
    for a in attempts:
        for qid, chosen in (a.get("answers") or {}).items():
            q = QUESTION_BY_ID.get(int(qid))
            if not q:
                continue
            writer.writerow([
                a["id"], a["set_name"], a["mode"], a["status"], q["source_number"],
                chosen, q["correct"], "Đúng" if chosen == q["correct"] else "Sai",
            ])
    return sio.getvalue().encode("utf-8-sig")


# ------------------------------ Authentication ---------------------------
backend, db = get_backend()

st.markdown(
    """<style>
    .block-container {max-width: 1180px; padding-top: 1.35rem; padding-bottom: 3rem;}
    .hero {padding: 1.2rem 1.4rem; border-radius: 18px; border: 1px solid #dce7f2;
      background: linear-gradient(120deg,#edf5ff 0%,#f8fbff 58%,#eef8f4 100%); margin-bottom: 1rem;}
    .hero h1 {margin:0; color:#17365d; font-size:clamp(1.45rem,3vw,2.15rem);}
    .hero p {margin:.4rem 0 0; color:#53677d;}
    .question-card {padding:1.2rem 1.35rem; border-radius:16px; border:1px solid #dce5ef;
      background:#fff; margin:.7rem 0 1rem;}
    .question-kicker {font-size:.85rem; font-weight:750; color:#54718e; margin-bottom:.45rem;}
    .question-text {font-size:1.1rem; line-height:1.65; color:#1b2d40; font-weight:650;}
    [data-testid="stMetric"] {background:#f7f9fc; border:1px solid #e1e9f2; padding:.7rem; border-radius:12px;}
    div.stButton > button {border-radius:10px; min-height:2.55rem;}
    @media (max-width:640px) {
      .block-container {padding-left:.8rem; padding-right:.8rem;}
      .question-card {padding:.9rem;}
      .question-text {font-size:1rem;}
    }
    </style>
    <div class='hero'><h1>📚 Ôn tập Tư tưởng Hồ Chí Minh</h1>
    <p>3 bài luyện tập · Tự lưu tiến độ · Thi thử · Lịch sử từng lượt làm</p></div>""",
    unsafe_allow_html=True,
)

if backend == "supabase":
    if "auth_user" not in st.session_state:
        st.subheader("Đăng nhập để lưu lịch sử cá nhân")
        tab_login, tab_signup = st.tabs(["Đăng nhập", "Tạo tài khoản"])
        with tab_login:
            with st.form("login_form"):
                email = st.text_input("Email", key="login_email")
                password = st.text_input("Mật khẩu", type="password", key="login_password")
                submitted = st.form_submit_button("Đăng nhập", type="primary", use_container_width=True)
            if submitted:
                try:
                    response = db.auth.sign_in_with_password({"email": email.strip(), "password": password})
                    if response.user:
                        st.session_state["auth_user"] = {"id": str(response.user.id), "email": response.user.email}
                        st.rerun()
                except Exception as exc:
                    st.error(f"Đăng nhập chưa thành công: {exc}")
        with tab_signup:
            with st.form("signup_form"):
                new_email = st.text_input("Email đăng ký", key="signup_email")
                new_password = st.text_input("Mật khẩu (tối thiểu 6 ký tự)", type="password", key="signup_password")
                submitted_signup = st.form_submit_button("Tạo tài khoản", use_container_width=True)
            if submitted_signup:
                if len(new_password) < 6:
                    st.warning("Mật khẩu cần ít nhất 6 ký tự.")
                else:
                    try:
                        response = db.auth.sign_up({"email": new_email.strip(), "password": new_password})
                        if response.session and response.user:
                            st.session_state["auth_user"] = {"id": str(response.user.id), "email": response.user.email}
                            st.rerun()
                        else:
                            st.success("Đã gửi yêu cầu đăng ký. Hãy kiểm tra email xác nhận rồi đăng nhập.")
                    except Exception as exc:
                        st.error(f"Không tạo được tài khoản: {exc}")
        st.stop()
    user_id = st.session_state["auth_user"]["id"]
    account_label = st.session_state["auth_user"].get("email", "Tài khoản")
else:
    user_id = "local-user"
    account_label = "Lưu trên máy đang chạy ứng dụng"

try:
    attempts = list_attempts(backend, db, user_id)
except Exception as exc:
    st.error("Không đọc được lịch sử làm bài. Hãy kiểm tra đã chạy file supabase_setup.sql chưa.")
    st.exception(exc)
    st.stop()

attempt_by_id = {a["id"]: a for a in attempts}

with st.sidebar:
    st.header("⚙️ Khu vực ôn tập")
    page_options = ["Bắt đầu", "Làm bài hiện tại", "Lịch sử", "Ôn câu sai"]
    preferred_page = st.session_state.get("navigation_page", "Bắt đầu")
    page = st.radio("Điều hướng", page_options, index=page_options.index(preferred_page) if preferred_page in page_options else 0)
    st.session_state["navigation_page"] = page
    st.divider()
    st.caption(f"Tài khoản: {account_label}")
    if backend == "supabase":
        if st.button("Đăng xuất", use_container_width=True):
            try:
                db.auth.sign_out()
            except Exception:
                pass
            st.session_state.pop("auth_user", None)
            st.session_state.pop("active_attempt_id", None)
            st.rerun()
    else:
        st.warning("Đang dùng lưu cục bộ. Khi deploy Streamlit Cloud, hãy cấu hình Supabase để lịch sử không bị mất khi ứng dụng khởi động lại.")
    st.divider()
    st.caption("Nguồn: PDF bạn vừa gửi. Hệ thống giữ số câu gốc và đáp án được đánh dấu in đậm/nghiêng.")


# -------------------------------- Pages -----------------------------------
if page == "Bắt đầu":
    st.subheader("Chọn bài làm")
    cols = st.columns(3)
    for sid, col in zip((1, 2, 3), cols):
        with col:
            st.metric(SET_NAMES[sid], f"{SET_COUNTS[sid]} câu")
    st.info(
        "Lưu ý về file nguồn: PDF hiện có 249 câu hỏi thực tế, được chia thành 3 bài, mỗi bài 83 câu. "
        "Số thứ tự trong PDF nhảy từ câu 209 sang câu 300; phần câu 210–299 không xuất hiện trong file. "
        "Ngoài ra, câu 86 và câu 306 cũng không có nội dung. Vì vậy ứng dụng không tự tạo thêm câu để giả thành đủ 341 câu."
    )
    with st.container(border=True):
        selected_set = st.selectbox(
            "Chọn bài",
            options=[1, 2, 3],
            format_func=lambda n: SET_NAMES[n],
        )
        selected_mode = st.radio("Chế độ", ["Luyện tập", "Thi thử"], horizontal=True)
        c1, c2 = st.columns(2)
        with c1:
            shuffle_questions = st.checkbox("Xáo trộn thứ tự câu hỏi", value=False)
        with c2:
            shuffle_options = st.checkbox("Xáo trộn thứ tự đáp án", value=False)
        st.caption("Lựa chọn và vị trí đang làm sẽ được lưu tự động sau mỗi thao tác.")
        if st.button("＋ Tạo lượt làm mới", type="primary", use_container_width=True):
            try:
                new_attempt = create_attempt(
                    backend, db, user_id, selected_set, selected_mode,
                    shuffle_questions, shuffle_options,
                )
                st.session_state["active_attempt_id"] = new_attempt["id"]
                st.session_state["navigation_page"] = "Làm bài hiện tại"
                st.rerun()
            except Exception as exc:
                st.error(f"Không tạo được lượt làm: {exc}")

    unfinished = [a for a in attempts if a["status"] == "in_progress"]
    if unfinished:
        st.subheader("Tiếp tục lượt đang làm")
        selected_attempt_id = st.selectbox(
            "Các lượt chưa hoàn thành",
            options=[a["id"] for a in unfinished],
            format_func=lambda aid: (
                f"{attempt_by_id[aid]['set_name']} · {attempt_by_id[aid]['mode']} · "
                f"{len(attempt_by_id[aid]['answers'])}/{attempt_by_id[aid]['total']} câu đã làm · "
                f"{attempt_by_id[aid]['started_at'][:16].replace('T',' ')}"
            ),
        )
        if st.button("Tiếp tục lượt đã chọn", use_container_width=True):
            st.session_state["active_attempt_id"] = selected_attempt_id
            st.session_state["navigation_page"] = "Làm bài hiện tại"
            st.rerun()

elif page == "Làm bài hiện tại":
    active_id = st.session_state.get("active_attempt_id")
    attempt = attempt_by_id.get(active_id) if active_id else None
    if not attempt:
        st.info("Bạn chưa chọn lượt làm. Hãy vào mục **Bắt đầu** để tạo bài mới hoặc tiếp tục một lượt đang dở.")
    else:
        try:
            render_attempt(backend, db, attempt)
        except Exception as exc:
            st.error(f"Có lỗi khi lưu hoặc hiển thị lượt làm: {exc}")
            st.exception(exc)

elif page == "Lịch sử":
    st.subheader("Lịch sử các lượt làm")
    if not attempts:
        st.info("Chưa có lượt làm nào được lưu.")
    else:
        rows = []
        for a in attempts:
            rows.append({
                "Bài": a["set_name"],
                "Chế độ": a["mode"],
                "Trạng thái": "Đã hoàn thành" if a["status"] == "completed" else "Đang làm",
                "Đã làm": f"{len(a['answers'])}/{a['total']}",
                "Điểm": f"{a.get('score')}/{a['total']}" if a.get("score") is not None else "Chưa nộp",
                "Bắt đầu": str(a.get("started_at", ""))[:16].replace("T", " "),
                "Cập nhật": str(a.get("updated_at", ""))[:16].replace("T", " "),
            })
        st.dataframe(rows, use_container_width=True, hide_index=True)
        csv_bytes = attempts_to_csv(attempts)
        st.download_button("Tải lịch sử đáp án (CSV)", data=csv_bytes, file_name="lich_su_on_tap_tthcm.csv", mime="text/csv")
        chosen_history_id = st.selectbox(
            "Chọn một lượt để xem lại hoặc tiếp tục",
            options=[a["id"] for a in attempts],
            format_func=lambda aid: (
                f"{attempt_by_id[aid]['set_name']} · {attempt_by_id[aid]['mode']} · "
                f"{'Đã hoàn thành' if attempt_by_id[aid]['status']=='completed' else 'Đang làm'} · "
                f"{attempt_by_id[aid]['started_at'][:16].replace('T',' ')}"
            ),
        )
        if st.button("Mở lượt đã chọn", use_container_width=True):
            st.session_state["active_attempt_id"] = chosen_history_id
            st.session_state["navigation_page"] = "Làm bài hiện tại"
            st.rerun()

elif page == "Ôn câu sai":
    st.subheader("Ôn lại những câu đã trả lời sai")
    wrong_by_id: dict[int, dict[str, Any]] = {}
    # Attempts arrive newest first; retain the newest incorrect response per question.
    for a in attempts:
        for qid_str, chosen in (a.get("answers") or {}).items():
            try:
                qid = int(qid_str)
            except (TypeError, ValueError):
                continue
            q = QUESTION_BY_ID.get(qid)
            if q and chosen != q["correct"] and qid not in wrong_by_id:
                wrong_by_id[qid] = {"question": q, "chosen": chosen, "attempt": a}
    if not wrong_by_id:
        st.success("Chưa có câu trả lời sai được lưu. Hãy làm một bài trước, hệ thống sẽ tự tổng hợp câu sai ở đây.")
    else:
        st.caption(f"Có {len(wrong_by_id)} câu khác nhau cần ôn lại, lấy theo lựa chọn sai gần nhất của bạn.")
        for qid, item in sorted(wrong_by_id.items(), key=lambda kv: (kv[1]["question"]["set_id"], kv[1]["question"]["source_number"])):
            q = item["question"]
            chosen = item["chosen"]
            with st.expander(f"Câu {q['source_number']} · Bạn chọn {chosen} · Đúng là {q['correct']}"):
                st.write(q["question"])
                st.write(f"**Bạn đã chọn:** {chosen}. {get_answer_text(q, chosen)}")
                st.write(f"**Đáp án đúng:** {q['correct']}. {get_answer_text(q, q['correct'])}")
                st.caption(q.get("explanation", ""))

st.caption("Mẹo: Muốn làm lại từ đầu mà vẫn giữ kết quả cũ, hãy quay về **Bắt đầu → Tạo lượt làm mới**. Các lượt trước vẫn nằm trong Lịch sử.")
