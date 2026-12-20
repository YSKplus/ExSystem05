# -*- coding: utf-8 -*-
"""
聴取実験（Study 1）
  咀嚼音をランダムな順番で 1 つずつ呈示し、音からイメージされる食感を VAS で評価してもらう。
    ・評価項目: 硬さ、サクサク感、カリカリ感、歯応え、弾力、粗さ、みずみずしさ、しっとり感の
      8 項目（ITEMS で変更できる）。画面には英語表記も併記する
    ・「音を再生」ボタンで、何度でも聞き直せる
    ・音を 1 回以上再生し、すべての項目に回答するまで「次へ」は押せない
    ・回答は 1 試行ごとに CSV へ追記する（途中で終了してもそれまでの回答は残る）

使い方（--mode で予備実験 pilot か本番 main かを必ず指定する）:
  python listen.py P01 --mode main                       # 本番。ログは logs/ に保存
  python listen.py P01 --mode pilot                      # 予備実験。ログは pilot/data/listen_logs/ に保存
  python listen.py P01 --mode main --practice 2 --retest 10 --fullscreen
  python listen.py P01 --mode pilot --ids 1 6 11 16      # 刺激を ID で限定
  python listen.py --mode main                           # 参加者 ID を入力するダイアログが開く

操作:
  マウス : VAS の線上をクリック（ドラッグ）して回答、ボタンで再生・次へ
  ESC    : 終了（確認あり）

再生音: ../stimuli/ の wav は録音後の編集（切り出し・無音削除）を済ませたものなので、
読み込んだサンプルをそのまま再生する（切り出し・フェード・音量の正規化などは一切しない）。
喫食実験（../Study2/chew.py）と特徴量の抽出（analysis/extract_features.py）も同じ読み方をする。
"""
import argparse
import csv
import os
import random
import sys
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, simpledialog

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import numpy as np  # noqa: E402
import pygame  # noqa: E402
import soundfile as sf  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
# ExSystem/stimuli（喫食実験と共通）
STIM_DIR = os.path.join(os.path.dirname(HERE), "stimuli")
SR = 44100
TABLE_CSV = os.path.join(STIM_DIR, "stimulus_list.csv")

# 実験の種類ごとのログの保存先（--mode で選ぶ）
LOG_DIRS = {
    "main": os.path.join(HERE, "logs"),                          # 本番
    "pilot": os.path.join(HERE, "pilot", "data", "listen_logs"),  # 予備実験
}

# 評価項目: (ログの列名, 表示名, 英語表記, 左端のアンカー, 右端のアンカー)
# 喫食実験（Study 2）でも同じ項目・同じアンカー語を使う。
ITEMS = [
    ("hardness", "硬さ", "Hardness", "まったく硬くない", "非常に硬い"),
    ("sakusaku", "サクサク感", "Crispness", "まったく感じない", "非常に強く感じる"),
    ("karikari", "カリカリ感", "Crunchiness", "まったく感じない", "非常に強く感じる"),
    ("hagotae", "歯応え", "Bite resistance", "まったくない", "非常に強い"),
    ("elasticity", "弾力", "Elasticity", "まったくない", "非常に強い"),
    ("roughness", "粗さ", "Roughness", "まったく粗くない", "非常に粗い"),
    ("juiciness", "みずみずしさ", "Juiciness", "まったくない", "非常に強い"),
    ("moistness", "しっとり感", "Moistness", "まったく感じない", "非常に強く感じる"),
]

INSTRUCTION = (
    "これから、食べ物を噛んだときの音を 1 つずつ聞いてもらいます。\n\n"
    "「音を再生」ボタンを押すと音が鳴ります。何度でも聞き直せます。\n"
    "音を聞いて、その食べ物を自分が噛んだとしたら、どのような食感だと思うかを、\n"
    "各項目の線の上をクリックして答えてください。\n\n"
    "線の左端は「まったくない」、右端は「非常に強い」を表します。\n"
    "正解はありません。思ったとおりに答えてください。"
)

BG = "#1c1e24"
FG = "#e6e8ee"
DIM = "#8a90a0"
ACCENT = "#ffaa3c"
MARK = "#ff5a5a"
FONT = "Meiryo"


# ---------------------------------------------------------------- 刺激
def resolve_wav(arg):
    """番号・ファイル名・パスから wav のパスを決める。"""
    candidates = [arg, arg + ".wav",
                  os.path.join(STIM_DIR, arg), os.path.join(STIM_DIR, arg + ".wav")]
    for c in candidates:
        if os.path.isfile(c) and c.lower().endswith(".wav"):
            return os.path.abspath(c)
    sys.exit(f"wav ファイルが見つかりません: {arg}")


def load_wav(path):
    """wav のサンプルを、加工せずに int16 ステレオ配列で返す（chew.py の load_wav と同じ）。

    stimuli/ の wav は編集済みなので、切り出し・フェード・正規化などは行わない。
    44.1 kHz・16 bit・ステレオ以外のファイルは、変換せずにエラーで終了する。
    """
    info = sf.info(path)
    if (info.samplerate, info.channels, info.subtype) != (SR, 2, "PCM_16"):
        sys.exit(f"44.1 kHz・2 ch・16 bit の wav ではありません: {path} "
                 f"({info.samplerate} Hz, {info.channels} ch, {info.subtype})")
    x, _ = sf.read(path, dtype="int16", always_2d=True)
    return np.ascontiguousarray(x)


def stimulus_names():
    """stimulus_list.csv から {ID: 刺激名} を読む。"""
    if not os.path.isfile(TABLE_CSV):
        return {}
    with open(TABLE_CSV, encoding="utf-8-sig") as f:
        return {row["ID"]: row["刺激名"] for row in csv.DictReader(f)}


def list_stimuli(ids=None):
    """呈示する wav のパスの一覧（ID 順）。"""
    if ids:
        return [resolve_wav(str(i)) for i in ids]
    files = [f for f in os.listdir(STIM_DIR) if f.lower().endswith(".wav")]
    def key(f): return (0, int(os.path.splitext(f)[0])) if os.path.splitext(
        f)[0].isdigit() else (1, f)
    return [os.path.join(STIM_DIR, f) for f in sorted(files, key=key)]


def make_trials(stimuli, n_practice, n_retest, rng):
    """試行の並びを作る: 練習 → 本番（全刺激をランダム順）→ 再呈示（一部の刺激をランダム順）。"""
    trials = []
    for p in rng.sample(stimuli, min(n_practice, len(stimuli))):
        trials.append({"phase": "practice", "path": p})
    main = stimuli[:]
    rng.shuffle(main)
    trials += [{"phase": "main", "path": p} for p in main]
    trials += [{"phase": "retest", "path": p}
               for p in rng.sample(stimuli, min(n_retest, len(stimuli)))]
    return trials


# ---------------------------------------------------------------- VAS
class VAS(tk.Canvas):
    """目盛りのない 100 mm 型の視覚的アナログ尺度。クリック・ドラッグで回答する。値は 0〜100。"""

    def __init__(self, master, left, right, width, on_change, scale=1.0):
        self.k = scale
        self.w, self.h = width, int(52 * scale)
        super().__init__(master, width=self.w, height=self.h, bg=BG, highlightthickness=0)
        self.margin = int(110 * scale)
        self.x0, self.x1 = self.margin, self.w - self.margin
        self.y = int(15 * scale)
        self.value = None
        self.on_change = on_change
        f = (FONT, max(8, int(11 * scale)))
        self.create_line(self.x0, self.y, self.x1, self.y,
                         fill=FG, width=max(1, int(3 * scale)))
        for x in (self.x0, self.x1):
            self.create_line(x, self.y - 12 * scale, x, self.y + 12 * scale, fill=FG,
                             width=max(1, int(3 * scale)))
        self.create_text(self.x0, self.y + 25 * scale,
                         text=left, fill=DIM, font=f)
        self.create_text(self.x1, self.y + 25 * scale,
                         text=right, fill=DIM, font=f)
        self.marker = None
        self.bind("<Button-1>", self._set)
        self.bind("<B1-Motion>", self._set)

    def _set(self, ev):
        x = min(max(ev.x, self.x0), self.x1)
        self.set_value((x - self.x0) / (self.x1 - self.x0) * 100)
        self.on_change()

    def set_value(self, v):
        self.value = v
        x = self.x0 + (self.x1 - self.x0) * v / 100
        if self.marker is None:
            self.marker = self.create_line(x, self.y - 16 * self.k, x, self.y + 16 * self.k,
                                           fill=MARK, width=max(2, int(5 * self.k)))
        else:
            self.coords(self.marker, x, self.y - 16 *
                        self.k, x, self.y + 16 * self.k)


# ---------------------------------------------------------------- 画面
class ListeningApp:
    def __init__(self, root, trials, log_path, meta, volume, scale):
        self.root, self.trials, self.log_path, self.meta = root, trials, log_path, meta
        self.volume, self.k = volume, scale
        self.names = stimulus_names()
        self.sounds = {}
        self.i = -1
        self.frame = None
        root.configure(bg=BG)
        root.bind("<Escape>", lambda e: self.quit(ask=True))
        root.protocol("WM_DELETE_WINDOW", lambda: self.quit(ask=True))
        self.n_main = sum(t["phase"] == "main" for t in trials)

    # ---- 共通
    def font(self, size, bold=False):
        return (FONT, max(8, int(size * self.k)), "bold" if bold else "normal")

    def new_frame(self):
        if self.frame is not None:
            self.frame.destroy()
        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(expand=True, fill="both")
        return self.frame

    def button(self, parent, text, command, accent=False):
        return tk.Button(parent, text=text, command=command, font=self.font(16, True),
                         bg=ACCENT if accent else "#3a3f4b", fg="#1c1e24" if accent else FG,
                         activebackground=ACCENT, disabledforeground="#5a5f6b",
                         relief="flat", padx=int(24 * self.k), pady=int(8 * self.k))

    def message_screen(self, title, body, button_text, command):
        f = self.new_frame()
        inner = tk.Frame(f, bg=BG)
        inner.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(inner, text=title, font=self.font(28, True),
                 fg=FG, bg=BG).pack(pady=int(16 * self.k))
        if body:
            tk.Label(inner, text=body, font=self.font(14), fg=FG, bg=BG,
                     justify="left").pack(pady=int(12 * self.k))
        if button_text:
            self.button(inner, button_text, command,
                        accent=True).pack(pady=int(24 * self.k))

    # ---- 流れ
    def start(self):
        self.message_screen("聴取実験", INSTRUCTION, "開始", self.next_trial)

    def next_trial(self):
        prev = self.trials[self.i]["phase"] if self.i >= 0 else None
        self.i += 1
        if self.i >= len(self.trials):
            self.finish()
            return
        phase = self.trials[self.i]["phase"]
        if prev == "practice" and phase != "practice":
            self.message_screen("練習は終わりです",
                                "ここから本番です。やり方は練習と同じです。",
                                "本番を始める", self.show_trial)
            return
        self.show_trial()

    def show_trial(self):
        t = self.trials[self.i]
        self.play_count, self.t_first_play = 0, None
        self.t_start = time.perf_counter()
        f = self.new_frame()

        if t["phase"] == "practice":
            label = "練習"
        else:
            done = sum(
                1 for x in self.trials[:self.i] if x["phase"] != "practice")
            total = sum(1 for x in self.trials if x["phase"] != "practice")
            label = f"{done + 1} / {total}"
        # 進捗は右上に重ねて表示する（縦の領域を使わない）
        tk.Label(f, text=label, font=self.font(16), fg=DIM, bg=BG).place(
            relx=1.0, x=-int(30 * self.k), y=int(12 * self.k), anchor="ne")

        self.play_btn = self.button(f, "▶  音を再生", self.play)
        self.play_btn.pack(pady=(int(14 * self.k), int(6 * self.k)))

        tk.Label(f, text="この音の食べ物を噛んだとしたら、どのような食感だと思いますか？",
                 font=self.font(15), fg=FG, bg=BG).pack(pady=(0, int(4 * self.k)))

        grid = tk.Frame(f, bg=BG)
        grid.pack()
        self.scales = []
        vas_w = int(760 * self.k)
        for r, (_, label, english, left, right) in enumerate(ITEMS):
            tk.Label(grid, text=label, font=self.font(15, True), fg=FG, bg=BG,
                     anchor="e").grid(row=r, column=0, sticky="e")
            tk.Label(grid, text=english, font=self.font(10), fg=DIM, bg=BG,
                     anchor="w").grid(row=r, column=1, sticky="w", padx=(int(8 * self.k), 0))
            v = VAS(grid, left, right, vas_w, self.update_state, scale=self.k)
            v.grid(row=r, column=2, pady=int(3 * self.k))
            self.scales.append(v)

        # 「次へ」は、音を 1 回以上再生し、すべての項目に回答するまで押せない（指示文は表示しない）
        self.next_btn = self.button(f, "次へ", self.submit, accent=True)
        self.next_btn.pack(pady=int(10 * self.k))
        self.update_state()

    def update_state(self):
        ok = self.play_count > 0 and all(
            v.value is not None for v in self.scales)
        self.next_btn.config(state="normal" if ok else "disabled",
                             bg=ACCENT if ok else "#3a3f4b")

    def play(self):
        path = self.trials[self.i]["path"]
        if path not in self.sounds:
            snd = pygame.sndarray.make_sound(load_wav(path))
            snd.set_volume(self.volume)
            self.sounds[path] = snd
        pygame.mixer.stop()
        self.sounds[path].play()
        self.play_count += 1
        if self.t_first_play is None:
            self.t_first_play = time.perf_counter()
        self.update_state()

    def submit(self):
        pygame.mixer.stop()
        t = self.trials[self.i]
        now = time.perf_counter()
        sid = os.path.splitext(os.path.basename(t["path"]))[0]
        row = dict(self.meta)
        row.update({
            "trial_no": self.i + 1,
            "phase": t["phase"],
            "stim_id": sid,
            "stim_name": self.names.get(sid, ""),
            "file": os.path.basename(t["path"]),
            "play_count": self.play_count,
        })
        for (key, *_), v in zip(ITEMS, self.scales):
            row[key] = round(v.value, 2)
        row["rt_s"] = round(now - self.t_start, 3)
        row["rt_from_first_play_s"] = round(now - self.t_first_play, 3)
        row["timestamp"] = datetime.now().isoformat(timespec="seconds")
        append_log(self.log_path, row)
        print(f"  {self.i + 1:3d}/{len(self.trials)} {t['phase']:8s} {sid:>4s} "
              f"{self.names.get(sid, ''):16s} 再生 {self.play_count} 回", flush=True)
        self.next_trial()

    def finish(self):
        print(f"終了しました。ログ: {self.log_path}", flush=True)
        self.message_screen("終了しました", "ご協力ありがとうございました。\n実験者をお呼びください。",
                            "閉じる", lambda: self.quit(ask=False))

    def quit(self, ask):
        if ask and self.i < len(self.trials) and not messagebox.askyesno(
                "終了の確認", "実験を終了しますか？\n（それまでの回答は保存されています）"):
            return
        if self.i < len(self.trials):
            print(
                f"中断しました（{max(self.i, 0)} 試行まで保存）。ログ: {self.log_path}", flush=True)
        pygame.mixer.quit()
        self.root.destroy()


def append_log(path, row):
    new = not os.path.isfile(path)
    with open(path, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


# ---------------------------------------------------------------- メイン
def main():
    ap = argparse.ArgumentParser(description="聴取実験（Study 1）")
    ap.add_argument("participant", nargs="?", default=None,
                    help="参加者 ID（省略時はダイアログで入力）")
    ap.add_argument("--mode", required=True, choices=sorted(LOG_DIRS),
                    help="実験の種類（必須）。pilot: 予備実験（pilot/data/listen_logs/ に保存）、"
                         "main: 本番（logs/ に保存）")
    ap.add_argument("--ids", nargs="+", default=None,
                    help="呈示する刺激の ID（省略時は stimuli/ の全 wav）")
    ap.add_argument("--practice", type=int, default=0,
                    help="練習試行の数（刺激からランダムに選ぶ、既定 0）")
    ap.add_argument("--retest", type=int, default=0,
                    help="本番の後に再呈示する刺激の数（再検査信頼性の確認用、既定 0）")
    ap.add_argument("--seed", type=int, default=None,
                    help="乱数の種（省略時は自動。ログに記録される）")
    ap.add_argument("--volume", type=float, default=1.0,
                    help="再生音量 0.0-1.0（既定 1.0）")
    ap.add_argument("--scale", type=float, default=None,
                    help="画面要素の倍率（省略時は画面の大きさに合わせる）")
    ap.add_argument("--log-dir", default=None,
                    help="ログの出力先（省略時は --mode に応じたフォルダ）")
    ap.add_argument("--fullscreen", action="store_true")
    args = ap.parse_args()

    root = tk.Tk()
    root.title("Listening Experiment")
    root.withdraw()
    pid = args.participant or simpledialog.askstring(
        "参加者 ID", "参加者 ID を入力してください", parent=root)
    if not pid:
        sys.exit("参加者 ID が入力されませんでした")

    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(10 ** 9)
    stimuli = list_stimuli(args.ids)
    trials = make_trials(stimuli, args.practice,
                         args.retest, random.Random(seed))

    pygame.mixer.pre_init(SR, -16, 2, 512)
    pygame.mixer.init()

    log_dir = args.log_dir or LOG_DIRS[args.mode]
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"listen_{args.mode}_{pid}_{stamp}.csv")
    meta = {"mode": args.mode, "participant": pid, "session": stamp,
            "seed": seed, "volume": args.volume}

    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    scale = args.scale or max(0.6, min(sw / 1280, sh / 800))
    if args.fullscreen:
        root.attributes("-fullscreen", True)
    else:
        w, h = int(1180 * scale), int(760 * scale)
        root.geometry(
            f"{min(w, sw)}x{min(h, sh)}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}")
    root.deiconify()

    label = {"main": "本番", "pilot": "予備実験"}[args.mode]
    print(f"[聴取実験・{label}] 参加者 {pid} / 刺激 {len(stimuli)} 個 / 練習 {args.practice} / "
          f"再呈示 {args.retest} / 計 {len(trials)} 試行 / seed {seed} / 音量 {args.volume:g}")
    print(f"  ログ: {log_path}", flush=True)

    app = ListeningApp(root, trials, log_path, meta, args.volume, scale)
    app.start()
    root.mainloop()


if __name__ == "__main__":
    main()
