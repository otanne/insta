import streamlit as st
import os, math, random, tempfile, subprocess, shutil
import cv2
from datetime import timedelta

# ---- 最小フレーズバンク（トーン別） ----
PHRASES = {
    "iyashi": [
        "窓際で、やわらぐ一杯", "とろり、ミルクの輪郭", "やさしい香りに深呼吸",
        "木のテーブルでゆっくり", "おやつで、ひと休み", "午後の光がやさしい"
    ],
    "simple": [
        "静かな時間、整う", "一口めが心地いい", "丁寧な一杯",
        "焼き目がきれい", "澄んだ口当たり", "今日はここで整える"
    ],
    "pop": [
        "サクッと幸せ補給！", "泡まろ、気分あがる", "ご褒美スイーツ到着",
        "カップ片手に小旅行", "うきうきカフェ時間", "写真、盛れたかも？"
    ]
}

BASE_TAGS = [
    "#カフェ巡り","#コーヒー","#ラテアート","#スイーツ","#今日のコーヒー",
    "#リールで発見","#喫茶時間","#カフェ好き","#休日","#昼下がり"
]

st.set_page_config(page_title="Cafe Reels MVP", layout="centered")

st.title("☕️ カフェ無音リール自動化（MVP）")
st.caption("動画をアップ → 不足情報を入れる → テロップ案＆キャプションを自動生成。後から直して再生成できます。")

# ---- サイドバー：店情報（後から直せる）----
st.sidebar.header("🧾 店情報（任意・後で直せる）")
name = st.sidebar.text_input("店名（例：ソラマメコーヒー）", value="")
area = st.sidebar.text_input("エリア/最寄り（例：吉祥寺・表参道）", value="")
walk = st.sidebar.text_input("徒歩分（例：6、分からなければ空欄）", value="")
price_band = st.sidebar.selectbox("値段帯", ["", "¥", "¥¥", "¥¥¥"], index=0)
tone = st.sidebar.selectbox("トーン", ["iyashi","simple","pop"], index=1)

# ---- 動画アップロード ----
video_file = st.file_uploader("店内や料理の“無音”スマホ動画（.mp4推奨）をアップロード", type=["mp4","mov","m4v"])

def get_duration(path: str) -> float:
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return 0.0
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    cap.release()
    if fps <= 0: fps = 30.0
    return float(frames / fps)

def nice_time(seconds: float) -> str:
    h = int(seconds//3600); m = int((seconds%3600)//60); s = int(seconds%60)
    ms = int((seconds - int(seconds))*1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def make_srt(lines, duration: float) -> str:
    # lines: [{"text":..., "start":sec, "end":sec}, ...]
    srt = []
    for i, ln in enumerate(lines, 1):
        srt.append(str(i))
        srt.append(f"{nice_time(ln['start'])} --> {nice_time(min(ln['end'], duration-0.1))}")
        srt.append(ln["text"])
        srt.append("")
    return "\n".join(srt)

def generate_overlay_points(duration: float, n_min=3, n_max=6):
    # 長さに応じて3〜6枚、均等配置
    if duration <= 0:
        duration = 12
    n = max(n_min, min(n_max, int(duration // 5) or 3))
    step = duration / (n + 1)
    spans = []
    for i in range(n):
        start = max(0.5, (i+1)*step - 1.5)
        end = min(duration, start + 2.5)
        spans.append((start, end))
    return spans

def choose_phrases(tone_key: str, k: int):
    pool = PHRASES.get(tone_key, PHRASES["simple"]).copy()
    random.shuffle(pool)
    if len(pool) < k:
        pool = (pool * math.ceil(k/len(pool)))[:k]
    return pool[:k]

def build_caption_text(name: str, area: str, walk: str, price_band: str, tone_key: str) -> str:
    lead = {
        "iyashi": "静かに整う、やわらかな時間。",
        "simple": "余白のある一日をここで。",
        "pop": "ご褒美カフェ、開幕！"
    }[tone_key]

    body1 = {
        "iyashi": "ミルクはまろやか、香りはやさしく。",
        "simple": "一杯の輪郭がきれいに出てる。",
        "pop": "スイーツと一緒に気分上がる。"
    }[tone_key]

    body2 = {
        "iyashi": "窓際の光がちょうどいい。",
        "simple": "席に着くと落ち着く空気感。",
        "pop": "写真も動画も盛れやすい。"
    }[tone_key]

    facts = []
    if area:
        facts.append(f"{area}")
    if walk:
        facts.append(f"徒歩{walk}分")
    if price_band:
        facts.append(f"{price_band}くらい")
    facts_line = " / ".join(facts)

    caption = [lead, body1, body2]
    if name or facts_line:
        tail = "— "
        if name: tail += f"{name}"
        if name and facts_line: tail += "｜"
        if facts_line: tail += facts_line
        caption.append(tail)

    return "\n".join(caption)

def make_hashtags(area: str):
    tags = BASE_TAGS.copy()
    if area:
        tags += [f"#{area}カフェ", f"#{area}散歩"]
    random.shuffle(tags)
    return tags[:20]

# --- 生成状態の管理 ---
if "generated" not in st.session_state:
    st.session_state["generated"] = False

# --- メイン処理 ---
if video_file:
    tmpdir = tempfile.mkdtemp()
    raw_path = os.path.join(tmpdir, video_file.name)
    with open(raw_path, "wb") as f:
        f.write(video_file.read())

    duration = get_duration(raw_path)
    st.success(f"動画を読み込みました（長さ: 約 {int(duration)} 秒）")

    if st.button("📜 テロップ＆キャプションを生成"):
        spans = generate_overlay_points(duration)
        texts = choose_phrases(tone, len(spans))
        overlays = [{"text": t, "start": s, "end": e} for (s, e), t in zip(spans, texts)]

        srt_text = make_srt(overlays, duration)
        caption_text = build_caption_text(name, area, walk, price_band, tone)
        hashtags = make_hashtags(area)

        out_srt = os.path.join(tmpdir, "subtitles.srt")
        out_caption = os.path.join(tmpdir, "caption.txt")
        with open(out_srt, "w", encoding="utf-8") as f:
            f.write(srt_text)
        with open(out_caption, "w", encoding="utf-8") as f:
            f.write(caption_text + "\n\n" + " ".join(hashtags))

        st.session_state["generated"] = True
        st.session_state["tmpdir"] = tmpdir
        st.session_state["raw_path"] = raw_path
        st.session_state["srt_path"] = out_srt
        st.session_state["cap_path"] = out_caption
        st.session_state["overlays"] = overlays
        st.session_state["caption_text"] = caption_text
        st.session_state["hashtags"] = hashtags

# --- 結果表示＆ダウンロード ---
if st.session_state.get("generated", False):
    st.subheader("📝 生成結果（サイドバーを直して再生成できます）")
    st.write("**キャプション（コピー用）**")
    st.code(st.session_state["caption_text"], language="markdown")
    st.write("**ハッシュタグ**")
    st.code(" ".join(st.session_state["hashtags"]), language="markdown")

    with open(st.session_state["srt_path"], "rb") as f:
        st.download_button("⬇️ 字幕SRTをダウンロード", f, file_name="subtitles.srt", mime="text/plain")
    with open(st.session_state["cap_path"], "rb") as f:
        st.download_button("⬇️ キャプションTXTをダウンロード", f, file_name="caption.txt", mime="text/plain")

    # ---- ffmpeg 焼き込み（リアルタイム進捗＆タイムアウト＆見える化） ----
    if shutil.which("ffmpeg"):
        ffmpeg_path = shutil.which("ffmpeg")
        st.info(f"ffmpeg が見つかりました：**{ffmpeg_path}**\n\n字幕を動画に焼き込めます。")

        def run_ffmpeg(out_path: str, extra_args=None, timeout_sec: int = 180) -> bool:
            srt_escaped = st.session_state['srt_path'].replace(os.sep, '/')
            vf = f"subtitles='{srt_escaped}':force_style='FontName=Noto Sans CJK JP,Outline=1,BorderStyle=1'"

            # コマンド組み立て
            if extra_args:
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-stats", "-y"] \
                      + extra_args + ["-i", st.session_state["raw_path"], "-vf", vf, "-c:a", "copy", out_path]
            else:
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-stats", "-y",
                       "-i", st.session_state["raw_path"], "-vf", vf, "-c:a", "copy", out_path]

            st.write("実行コマンド:", " ".join(cmd))

            log_area = st.empty()
            with st.spinner("ffmpeg 実行中…"):
                try:
                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True
                    )
                    import time
                    start = time.time()
                    stderr_buf = []
                    while True:
                        if proc.poll() is not None:
                            break
                        line = proc.stderr.readline()
                        if line:
                            stderr_buf.append(line.rstrip())
                            log_area.code("\n".join(stderr_buf[-10:]), language="bash")
                        if time.time() - start > timeout_sec:
                            proc.kill()
                            st.error(f"ffmpeg が {timeout_sec} 秒でタイムアウトしました。動画を短くするかビットレートを下げて再試行してください。")
                            return False
                        time.sleep(0.05)

                    # 残りのstderr
                    rest = proc.stderr.read()
                    if rest:
                        stderr_buf += rest.splitlines()
                        log_area.code("\n".join(stderr_buf[-20:]), language="bash")

                    if proc.returncode != 0:
                        st.error("ffmpeg の実行に失敗しました。上のログを確認してください。")
                        return False
                    else:
                        st.success("字幕焼き込みが完了しました。")
                        return True
                except Exception as e:
                    st.exception(e)
                    return False

        colA, colB = st.columns(2)
        with colA:
            if st.button("🎬 字幕焼き込み動画を作る（フル尺 mp4）"):
                out_mp4 = os.path.join(st.session_state["tmpdir"], "with_subs.mp4")
                ok = run_ffmpeg(out_mp4, extra_args=None, timeout_sec=180)
                if ok and os.path.exists(out_mp4):
                    with open(out_mp4, "rb") as f:
                        st.download_button("⬇️ 字幕焼き込みmp4をダウンロード", f, file_name="cafe_with_subs.mp4", mime="video/mp4")
        with colB:
            if st.button("🧪 まずは 5 秒だけテスト書き出し"):
                out_mp4 = os.path.join(st.session_state["tmpdir"], "with_subs_5s.mp4")
                ok = run_ffmpeg(out_mp4, extra_args=["-t", "5"], timeout_sec=60)
                if ok and os.path.exists(out_mp4):
                    with open(out_mp4, "rb") as f:
                        st.download_button("⬇️ 5秒テストmp4をダウンロード", f, file_name="cafe_with_subs_5s.mp4", mime="video/mp4")
    else:
        st.warning("ffmpeg が未インストールのため、字幕の焼き込みはスキップ。SRTとTXTを動画編集アプリで使ってください。")

st.markdown("---")
st.caption("MVP方針：動画だけ→不足情報は短い質問で補完→いつでも編集→ワンクリック再生成。")
