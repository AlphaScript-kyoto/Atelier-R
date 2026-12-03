# Atelier R（studio）

手元の画像生成画面（Atelier R）のサーバーとフロントです。プロジェクト全体の説明はひとつ上の `README.md` を見てください。

## 概要

ブラウザから文章を書いて画像を作ります。裏側では ComfyUI が描画します。このフォルダの `app.py` が画面用サーバーです。

## 使い方

プロジェクトのルートで次を実行します。

```powershell
.\start_comfyui.bat
```

ブラウザで `http://127.0.0.1:8189` が開きます。

## ステップ数（SDXL）

生成ボタンの近くで **8 / 20 / 28** を選べます（初期値は 28）。  
Muse（`/api/agent/generate`）と同じプリセットです。

| ステップ | サンプラー | スケジューラ | CFG | 補足 |
| --- | --- | --- | --- | --- |
| 8 | euler | sgm_uniform | 1.8 | Lightning LoRA を自動で使う |
| 20 | dpmpp_2m | karras | 5.5 |  |
| 28 | euler_ancestral | normal | 5.5 | これまでの標準 |

## 主なファイル

| ファイル | 役割 |
| --- | --- |
| `app.py` | 画面サーバー。`/api/generate` と Muse 用 `/api/agent/*` |
| `train_api.py` / `train_sdxl.py` | LoRA 学習 |
| `static/index.html` | 画面の骨組み |
| `static/app.js` | 画面の動き |
| `static/style.css` | 見た目 |
| `extra_words.txt` | 追加ワード一覧 |
| `STUDIO_UI_STEPS_INSTRUCTION.md` | UI ステップ選択の指示書 |
| `ui-steps-result.md` | 上記指示の実装結果報告 |
