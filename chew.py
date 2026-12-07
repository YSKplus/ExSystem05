# -*- coding: utf-8 -*-
"""
喫食実験
  上下に動く振り子で咀嚼タイミングを指示する。
    ・上昇   : 常に 1 秒（--rise-sec で変更可）
    ・下降   : 指定した wav の長さと同じ時間。下降開始と同時に音が鳴り始め、下端到達でちょうど鳴り終わる
  前置き（音なし）5 回の後、指定した wav を 10 回連続で下降に合わせて再生する。
  前置きの最後の 1 往復（本番直前の下降＋上昇）は赤で表示する。
  前置きの下降も本番と同じ速さ（= wav の長さ）で行うので、リズムは最初から一定。

使い方:
  python chew.py 36              # 聴覚刺激/36.wav を使う
  python chew.py 聴覚刺激/36.wav  # パスでも指定可
  python chew.py                 # ファイル選択ダイアログが開く
  python chew.py 36 --offset-ms -20 --fullscreen

操作:
  SPACE : 開始 / 中断（終了後にもう一度押すと同じ条件で再実行）
  ESC   : 終了

画面表示:
  被験者が見る画面は英語表記。刺激名・パラメータ・ログの保存先は画面に出さず、
  実験者用にコンソール（ターミナル）へ表示する。
"""
import argparse
import csv
import os
import sys
import time
from datetime import datetime
from math import cos, pi

import numpy as np
import soundfile as sf

# Windows の表示スケール（125%・150% など）で OS に引き伸ばされないようにする。
# 引き伸ばされるとウィンドウが画面より大きくなり、タイトルバー（最大化・閉じるボタン）が画面外に出てしまう。
if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
os.environ.setdefault("SDL_VIDEO_CENTERED", "1")   # ウィンドウを画面中央に置く

import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
STIM_DIR = os.path.join(HERE, "聴覚刺激")
SR = 44100


# ---------------------------------------------------------------- wav の指定と読み込み
def resolve_wav(arg):
    """引数（番号・ファイル名・パス）から wav のパスを決める。省略時はダイアログで選ぶ。"""
    if arg is None:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        path = filedialog.askopenfilename(
            title="再生する wav ファイルを選択", initialdir=STIM_DIR,
            filetypes=[("WAV files", "*.wav")])
        root.destroy()
        if not path:
            sys.exit("wav ファイルが選択されませんでした")
        return path

    candidates = [arg, arg + ".wav",
                  os.path.join(STIM_DIR, arg), os.path.join(STIM_DIR, arg + ".wav")]
    for c in candidates:
        if os.path.isfile(c) and c.lower().endswith(".wav"):
            return os.path.abspath(c)
    sys.exit(f"wav ファイルが見つかりません: {arg}")


def load_wav(path, align=True, pre_ms=5.0, onset_ratio=0.1, normalize=None):
    """wav を int16 ステレオ配列で返す。

    align     : 立ち上がり（ピークの onset_ratio 倍を最初に超える点）の pre_ms 前で先頭を切り、
                「再生開始 = 音の立ち上がり = 下降開始」にする。
    normalize : None なら元の音量。数値(dBFS)ならピークをその値に揃える。
    """
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    if sr != SR:
        sys.exit(f"サンプリング周波数が {SR} Hz ではありません: {path} ({sr} Hz)")
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]

    env = np.abs(x).max(axis=1)
    peak = float(env.max())
    if peak <= 0:
        sys.exit(f"無音のファイルです: {path}")
    if align:
        onset = int(np.argmax(env >= peak * onset_ratio))
        x = x[max(0, onset - int(SR * pre_ms / 1000)):]
    if normalize is not None:
        x = x * (10 ** (normalize / 20) / peak)

    n_fade = min(len(x), int(SR * 0.003))          # クリック防止の 3 ms フェードアウト
    x[-n_fade:] *= np.linspace(1, 0, n_fade, dtype=np.float32)[:, None]
    return np.ascontiguousarray(np.clip(x * 32767, -32768, 32767).astype(np.int16))


# ---------------------------------------------------------------- 振り子の動き
class Motion:
    """t=0 で最上点から 1 回目の下降が始まる。1 周期 = 下降(descent) + 上昇(rise)。"""

    def __init__(self, descent, rise, n_beats):
        self.descent, self.rise, self.n = descent, rise, n_beats
        self.period = descent + rise

    def descent_start(self, k):
        return k * self.period

    def bottom_time(self, k):
        return k * self.period + self.descent

    def state(self, t):
        """(位置 0=上端..1=下端, 下降中か, 何回目の周期か) を返す。"""
        if t < 0:
            return 0.0, False, 0
        k = int(t // self.period)
        if k >= self.n:                                   # 最後の下降の後は下端で静止
            return 1.0, False, self.n - 1
        u = t - k * self.period
        if u < self.descent:                              # 下降: 上端→下端
            s = u / self.descent
            return (1 - cos(pi * s)) / 2, True, k
        if k == self.n - 1:
            return 1.0, False, k
        s = (u - self.descent) / self.rise                # 上昇: 下端→上端
        return (1 + cos(pi * s)) / 2, False, k


# ---------------------------------------------------------------- 描画
BG = (24, 26, 32)
FG = (230, 232, 238)
DIM = (110, 115, 130)
ACCENT = (255, 170, 60)    # 本番（音あり）
LEAD = (90, 170, 255)      # 前置き（音なし）
READY = (235, 60, 60)      # 本番直前の 1 往復（前置き最後の下降＋上昇）


BASE_W, BASE_H = 1000, 720          # 初期ウィンドウサイズ（図形・文字の大きさの基準）
_font_cache = {}


def jp_font(size):
    size = max(8, int(size))
    if size not in _font_cache:
        _font_cache[size] = pygame.font.SysFont("meiryo,yugothicui,yugothic,msgothic", size)
    return _font_cache[size]


def initial_window_size():
    """画面に収まる初期ウィンドウサイズ（基準の縦横比のまま、画面の幅 85%・高さ 80% 以内）。"""
    try:
        sw, sh = pygame.display.get_desktop_sizes()[0]
    except Exception:
        return BASE_W, BASE_H
    k = min(sw * 0.85 / BASE_W, sh * 0.80 / BASE_H)
    return int(BASE_W * k), int(BASE_H * k)


def scale_of(screen):
    """基準サイズに対する倍率。ウィンドウの縦横の小さい方に合わせる。"""
    w, h = screen.get_size()
    return max(0.2, min(w / BASE_W, h / BASE_H))


def fonts_for(screen):
    k = scale_of(screen)
    return {"big": jp_font(56 * k), "mid": jp_font(34 * k), "small": jp_font(24 * k)}


def geometry(h):
    return int(h * 0.18), int(h * 0.78)


def draw_metronome(screen, pos, descending, color, label, counter):
    w, h = screen.get_size()
    k = scale_of(screen)
    fonts = fonts_for(screen)

    def px(v):
        return max(1, int(round(v * k)))

    top, bottom = geometry(h)
    cx = w // 2
    y = top + (bottom - top) * pos
    screen.fill(BG)

    pygame.draw.line(screen, DIM, (cx, top), (cx, bottom), px(4))
    pygame.draw.line(screen, DIM, (cx - px(50), top), (cx + px(50), top), px(4))
    pygame.draw.line(screen, color, (cx - px(90), bottom + px(40)), (cx + px(90), bottom + px(40)), px(8))

    if descending:                                       # 下降中 = 咀嚼中
        pygame.draw.circle(screen, color, (cx, int(y)), px(44))
        pygame.draw.polygon(screen, BG, [(cx - 14 * k, y - 7 * k), (cx + 14 * k, y - 7 * k),
                                         (cx, y + 12 * k)])
        txt = fonts["big"].render("Chew", True, color)
        screen.blit(txt, txt.get_rect(midleft=(cx + px(80), int(y))))
    else:
        pygame.draw.circle(screen, FG, (cx, int(y)), px(34))

    screen.blit(fonts["mid"].render(label, True, color), (px(30), px(24)))
    cnt = fonts["mid"].render(counter, True, FG)
    screen.blit(cnt, cnt.get_rect(topright=(w - px(30), px(24))))


def draw_text_screen(screen, lines):
    screen.fill(BG)
    w, h = screen.get_size()
    k = scale_of(screen)
    fonts = fonts_for(screen)
    y = h // 2 - len(lines) * 24 * k
    for text, font, col in lines:
        s = fonts[font].render(text, True, col)
        screen.blit(s, s.get_rect(center=(w // 2, int(y))))
        y += (52 if font != "small" else 40) * k


def save_log(path, rows):
    if not path or not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------- メイン
def main():
    ap = argparse.ArgumentParser(description="喫食実験")
    ap.add_argument("wav", nargs="?", default=None,
                    help="再生する wav（番号・ファイル名・パス）。省略時はダイアログで選択")
    ap.add_argument("--rise-sec", type=float, default=1.0, help="上昇にかける時間 [秒] (既定 1.0)")
    ap.add_argument("--lead-in", type=int, default=5, help="前置き（音なし）の回数 (既定 5)")
    ap.add_argument("--count", type=int, default=10, help="音を鳴らす連続回数 (既定 10)")
    ap.add_argument("--offset-ms", type=float, default=0.0,
                    help="下降開始に対する再生タイミング [ms]。負で早く、正で遅く。"
                         "オーディオ出力遅延の補正用 (既定 0)")
    ap.add_argument("--volume", type=float, default=1.0, help="再生音量 0.0-1.0 (既定 1.0)")
    ap.add_argument("--normalize", type=float, default=None, metavar="DBFS",
                    help="ピークをこの dBFS に揃える (例 -3)。省略時は元の音量")
    ap.add_argument("--no-align", action="store_true", help="立ち上がり位置の揃えを行わない")
    ap.add_argument("--log-dir", default=os.path.join(HERE, "logs"))
    ap.add_argument("--buffer", type=int, default=256, help="オーディオバッファ [サンプル] (既定 256)")
    ap.add_argument("--fullscreen", action="store_true")
    args = ap.parse_args()

    wav_path = resolve_wav(args.wav)
    wav_name = os.path.basename(wav_path)

    pygame.mixer.pre_init(SR, -16, 2, args.buffer)
    pygame.init()
    pygame.mixer.set_num_channels(8)
    pcm = load_wav(wav_path, align=not args.no_align, normalize=args.normalize)
    sound = pygame.sndarray.make_sound(pcm)
    sound.set_volume(args.volume)
    descent = len(pcm) / SR                      # 下降時間 = 実際に再生する音の長さ

    n_beats = args.lead_in + args.count
    motion = Motion(descent, args.rise_sec, n_beats)

    if args.fullscreen:
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    else:                                        # ウィンドウ枠のドラッグ・最大化で自由に拡大縮小できる
        screen = pygame.display.set_mode(initial_window_size(), pygame.RESIZABLE)
    pygame.display.set_caption("Eating Experiment")

    # 条件は被験者に見せず、実験者用にコンソールへ出す
    print(f"[喫食実験] 刺激: {wav_path}")
    print(f"  下降 {descent:.3f} 秒（音の長さ） / 上昇 {args.rise_sec:g} 秒 / "
          f"前置き {args.lead_in} 回（音なし）→ 本番 {args.count} 回（音あり） / "
          f"音ずれ補正 {args.offset_ms:+g} ms / 音量 {args.volume:g}")
    print("  SPACE: 開始・中断　ESC: 終了", flush=True)
    clock = pygame.time.Clock()

    state, message = "idle", ""
    log_rows, log_path = [], None

    while True:
        now = time.perf_counter()

        # ---- 入力
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                if state == "run":
                    save_log(log_path, log_rows)
                    print(f"中断しました。ログ: {log_path}", flush=True)
                pygame.quit()
                return
            if ev.type != pygame.KEYDOWN or ev.key != pygame.K_SPACE:
                continue
            if state in ("idle", "done"):
                t0 = now + 1.0                   # 1 秒間上端で静止してから 1 回目の下降
                next_audio = 0
                log_rows = []
                os.makedirs(args.log_dir, exist_ok=True)
                log_path = os.path.join(
                    args.log_dir, datetime.now().strftime("chew_%Y%m%d_%H%M%S.csv"))
                state = "run"
            elif state == "run":
                save_log(log_path, log_rows)
                print(f"中断しました。ログ: {log_path}", flush=True)
                message = "Stopped"
                state = "done"

        # ---- 実行中
        if state == "run":
            # 音の再生（本番の下降開始時刻 + オフセット）
            while next_audio < args.count:
                k = args.lead_in + next_audio
                t_sched = t0 + motion.descent_start(k) + args.offset_ms / 1000
                if now < t_sched:
                    break
                sound.play()
                t_play = time.perf_counter()
                log_rows.append({
                    "trial_no": next_audio + 1,
                    "beat_no": k + 1,
                    "descent_start_s": round(motion.descent_start(k), 6),
                    "bottom_time_s": round(motion.bottom_time(k), 6),
                    "scheduled_play_s": round(t_sched - t0, 6),
                    "actual_play_s": round(t_play - t0, 6),
                    "error_ms": round((t_play - t_sched) * 1000, 3),
                    "sound_ms": round(descent * 1000, 1),
                    "rise_ms": round(args.rise_sec * 1000, 1),
                    "offset_ms": args.offset_ms,
                    "file": wav_name,
                })
                next_audio += 1

            t = now - t0
            pos, descending, k = motion.state(t)
            # 上昇中は「次の下降」の回として表示する
            shown = k + 1 if (t >= 0 and not descending and k < n_beats - 1) else k
            if t >= 0 and k == args.lead_in - 1:          # 前置き最後の下降＋上昇 = 本番直前の 1 往復
                color, label = READY, "Get ready"
                counter = f"{args.lead_in} / {args.lead_in}"
            elif shown < args.lead_in:
                color, label = LEAD, "Warm-up"
                counter = f"{shown + 1} / {args.lead_in}"
            else:
                color, label = ACCENT, "Main"
                counter = f"{shown - args.lead_in + 1} / {args.count}"
            draw_metronome(screen, pos, descending, color, label, counter)

            if next_audio >= args.count and t >= motion.bottom_time(n_beats - 1) + 1.0:
                save_log(log_path, log_rows)
                print(f"終了しました。ログ: {log_path}", flush=True)
                message = "Finished"
                state = "done"

        if state in ("idle", "done"):
            # 被験者が見る画面：条件やファイル名は出さない
            lines = [("Eating Experiment", "big", FG)]
            if state == "done":
                lines += [(message, "mid", ACCENT)]
            else:
                lines += [("Chew while the ball moves down.", "mid", FG),
                          ("Press SPACE to start", "mid", ACCENT)]
            draw_text_screen(screen, lines)

        pygame.display.flip()
        clock.tick_busy_loop(500 if state == "run" else 60)


if __name__ == "__main__":
    main()
