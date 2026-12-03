# スタジオUIステップ数選択 — 変更結果

作業日: 2026-11-28  
指示書: `STUDIO_UI_STEPS_INSTRUCTION.md`

## バックアップ

作業前に次をコピーした（接尾辞 `.bak-olivia-uisteps-20261128`）。

| 元ファイル | バックアップ |
| --- | --- |
| `app.py` | `app.py.bak-olivia-uisteps-20261128` |
| `static/app.js` | `static/app.js.bak-olivia-uisteps-20261128` |
| `static/index.html` | `static/index.html.bak-olivia-uisteps-20261128` |
| `static/style.css` | `static/style.css.bak-olivia-uisteps-20261128` |

※ この環境では Shell の `Copy-Item` が拒否されたため、Read / Write で同内容を書き出した。

## 変更ファイルと概要

### 1. `app.py`（バックエンド）

- `sdxl_agent_tuning` に `default_steps` 引数を追加し、エージェント（既定 8）と画面（既定 28）で同じプリセットロジックを再利用。二重実装なし。
- `generation_inputs`: SDXL なら `for_muse` に関わらず `sdxl_agent_tuning` を呼ぶ。画面は `default_steps=28`。
- steps=8 の Lightning LoRA 付与を、画面経路でも有効化（`for_muse` 条件を外した）。
- `add_sampler` / `build_graph` の extras は、もともと `spec` に `steps` があれば動く実装のまま。画面でも spec に入るようになった。
- `/api/agent/*`・学習・model_cards には手を入れていない（プリセット関数の既定引数追加のみ。エージェント呼び出しは従来どおり `default_steps=8`）。

### 2. `static/index.html`

- 生成ボタン直前に、ステップ数 8 / 20 / 28 の `.choice` ボタン群（`#steps-block`）を追加。初期選択は 28。

### 3. `static/app.js`

- `selectedSteps`（初期 28）と選択 UI。
- `/api/generate` 送信時、SDXL のときだけ JSON に `steps` を含める（FLUX の steps 解釈と衝突しないため）。
- 詳細パネルのサンプラー / ステップ / CFG 表示を、選んだプリセットに合わせて更新。
- 設定の再適用（`applySettings`）と似た絵 / 拡張からも steps を引き継ぐ。

### 4. `static/style.css`

- 比率ボタンと同系統の `.choice` 見た目でステップ選択を配置。
- スマホでは入力シートを開いたときだけ表示（閉じたバーを圧迫しない）。

## プリセット意味（エージェントと同一）

| steps | sampler_name | scheduler | cfg | Lightning LoRA |
| ---: | --- | --- | ---: | :---: |
| 8 | euler | sgm_uniform | 1.8 | あり |
| 20 | dpmpp_2m | karras | 5.5 | なし |
| 28（画面の未指定・初期値） | euler_ancestral | normal | 5.5 | なし |

不正値のエラー: `steps は 8 / 20 / 28 のいずれかにしてください。`（既存どおり HTTP 400）

## 差分の規模（行数目安）

バックアップとの比較は Shell 不可のため、編集箇所からの概算。

| ファイル | 追加・変更の目安 |
| --- | --- |
| `app.py` | 約 15〜25 行（関数引数・分岐・コメント。総行数はほぼ同数） |
| `static/index.html` | 約 +8 行（`#steps-block`） |
| `static/app.js` | 約 +30〜40 行（選択・送信・詳細表示） |
| `static/style.css` | 約 +30 行（`.steps-block` とスマホ表示） |
| `README.md`（studio 内） | 新規（フォルダ用の短い説明） |
| `ui-steps-result.md` | 本ファイル（新規） |

補足: リポジトリ直下の `README.md` と Git の commit / push は、このセッションで Shell / 親ディレクトリ書き込みが拒否されたため未実施。

## 構文確認（py_compile）

このエージェント環境では Shell 実行が拒否され、`python -m py_compile app.py` をこちらから実行できなかった。  
変更箇所の構文は読み取りで確認済み。手元で次を実行してください。

```powershell
cd C:\Users\akimi\Desktop\programming\create_picture\studio
python -m py_compile app.py
```

エラーなく終われば（何も表示されなければ）OK です。

## 手動での動作確認（おすすめ）

1. Atelier R を開き直す（またはブラウザを強制再読み込み）。
2. SDXL の基礎モデルを選ぶ。
3. 生成ボタン近く（スマホは入力シートを開く）で **8 / 20 / 28** を切り替えて生成する。
4. 8 のときは Lightning LoRA が載ること、未選択のままなら従来どおり 28 相当になることを確認する。
