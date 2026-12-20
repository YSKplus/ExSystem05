# 聴取実験（Study 1）：listen.py

咀嚼音を 1 つずつランダムな順番で呈示し、音からイメージされる食感を VAS（視覚的アナログ尺度）で評価してもらうプログラムです。
聴覚刺激は `../stimuli/` を使います。動作環境と聴覚刺激については [ExSystem/README.md](../README.md) を参照してください。

## 使い方

```
python listen.py P01 --mode main                       # 本番（刺激は stimuli/ の全 wav）
python listen.py P01 --mode pilot                      # 予備実験
python listen.py P01 --mode main --practice 2 --retest 10 --fullscreen
python listen.py P01 --mode pilot --ids 1 6 11 16      # 刺激を ID で限定
python listen.py --mode main                           # 参加者 ID を入力するダイアログが開く
```

**`--mode` は必須**です。指定しないと実行できません。予備実験か本番かによって、ログの保存先が変わります。

| `--mode` | 実験 | ログの保存先 |
|---|---|---|
| `main` | 本番 | `Study1/logs/` |
| `pilot` | 予備実験 | `Study1/pilot/data/listen_logs/` |

| 引数 | 既定値 | 説明 |
|---|---|---|
| `participant` | （ダイアログ） | 参加者 ID。ログのファイル名と各行に記録される |
| `--mode` | （必須） | `pilot`（予備実験）か `main`（本番）。ログの保存先とファイル名が変わる |
| `--ids` | 全 wav | 呈示する刺激の ID |
| `--practice` | 0 | 練習試行の数。刺激からランダムに選び、本番の前に行う（ログの `phase` は `practice`） |
| `--retest` | 0 | 本番の後に再呈示する刺激の数。再検査信頼性の確認用（`phase` は `retest`） |
| `--seed` | 自動 | 呈示順を決める乱数の種。ログに記録されるので、同じ順番を再現できる |
| `--volume` | 1.0 | 再生音量（0.0〜1.0）。音量の正規化はしない |
| `--scale` | 自動 | 画面要素の倍率（既定では画面の大きさに合わせる） |
| `--log-dir` | `--mode` による | ログの出力先。指定すると `--mode` による保存先より優先する |
| `--fullscreen` | — | 全画面表示 |

| 操作 | 動作 |
|---|---|
| 「▶ 音を再生」ボタン | 音を再生する。何度でも聞き直せる（再生中に押すと最初から再生し直す） |
| VAS の線をクリック・ドラッグ | 回答する。赤い印が付き、何度でも付け直せる |
| 「次へ」ボタン | 回答を保存して次の音へ進む。**音を 1 回以上再生し、すべての項目に回答するまで押せない** |
| ESC・ウィンドウを閉じる | 確認のうえ終了する（それまでの回答は保存済み） |

## 試行の流れ

```
教示画面 →（練習 → 「練習は終わりです」画面）→ 本番（全刺激をランダム順）→ 再呈示（一部の刺激をランダム順）→ 終了画面
```

- 本番では全刺激を 1 回ずつ、参加者ごとに異なるランダムな順番で呈示する。
- 再呈示する刺激も、本番の刺激からランダムに選ぶ。
- 画面右上には進み具合（例 12 / 40）を表示する。刺激名は表示しない。

## 評価項目

`listen.py` の先頭にある `ITEMS` で定義しています。項目やアンカー語を変えるときはここを編集します。

| 列名（ログ） | 表示名 | 英語表記 | 左端（0） | 右端（100） |
|---|---|---|---|---|
| `hardness` | 硬さ | Hardness | まったく硬くない | 非常に硬い |
| `sakusaku` | サクサク感 | Crispness | まったく感じない | 非常に強く感じる |
| `karikari` | カリカリ感 | Crunchiness | まったく感じない | 非常に強く感じる |
| `hagotae` | 歯応え | Bite resistance | まったくない | 非常に強い |
| `elasticity` | 弾力 | Elasticity | まったくない | 非常に強い |
| `roughness` | 粗さ | Roughness | まったく粗くない | 非常に粗い |
| `juiciness` | みずみずしさ | Juiciness | まったくない | 非常に強い |
| `moistness` | しっとり感 | Moistness | まったく感じない | 非常に強く感じる |

- 画面では、項目名（日本語）の右に英語表記を小さく併記する。
- VAS には目盛りや数値を表示せず、最初は印も付いていない（初期位置による誘導を避けるため）。
- 値は線の左端を 0、右端を 100 とした位置（小数 2 桁）で記録する。

## 画面

| 教示画面 | 回答前 |
|---|---|
| ![教示画面](../screenshots/Study1/1_instruction.png) | ![回答前](../screenshots/Study1/2_trial_before.png) |
| **回答後** | **終了画面** |
| ![回答後](../screenshots/Study1/3_trial_answered.png) | ![終了画面](../screenshots/Study1/4_finished.png) |

## 再生音

- `../stimuli/` の wav は録音・編集（切り出し・無音削除）を済ませたものなので、**サンプルをそれ以上加工せずにそのまま再生する**。切り出し・フェード・音量の正規化・リサンプリングはしない。喫食実験（`../Study2/chew.py`）の `load_wav()` も同じなので、両実験で同じ音を同じ音量で呈示できる。
- 44.1 kHz・16 bit・ステレオの wav が必要（それ以外はエラーで終了する）。

## ログ

`listen_<mode>_<参加者ID>_YYYYMMDD_HHMMSS.csv`（UTF-8 BOM 付き）。保存先は `--mode` で決まる（本番は `logs/`、予備実験は `pilot/data/listen_logs/`）。**1 試行ごとに追記する**ので、途中で終了してもそれまでの回答は残ります。

| 列 | 内容 |
|---|---|
| `mode` | `pilot`（予備実験）／`main`（本番） |
| `participant` | 参加者 ID |
| `session` | 開始日時（ファイル名と同じ） |
| `seed` | 呈示順の乱数の種 |
| `volume` | 再生音量 |
| `trial_no` | 通しの試行番号（練習を含む） |
| `phase` | `practice`（練習）／`main`（本番）／`retest`（再呈示） |
| `stim_id`, `stim_name`, `file` | 刺激の ID、刺激名（`../stimuli/stimulus_list.csv` の `刺激名` 列）、ファイル名 |
| `play_count` | その試行で音を再生した回数 |
| `hardness` 〜 `moistness` | 各評価項目の VAS 値（0〜100）。列の順は上の評価項目の表と同じ |
| `rt_s` | 試行の開始から「次へ」を押すまでの時間 [s] |
| `rt_from_first_play_s` | 最初の再生から「次へ」を押すまでの時間 [s] |
| `timestamp` | 回答を保存した日時 |
