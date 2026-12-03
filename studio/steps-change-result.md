# SDXL steps 選択（エージェントAPI）変更結果

作業日: 2026-11-28  
対象: `app.py` のみ（`static/` と flux / flux2 分岐は未変更）

## バックアップ

- `app.py` → `app.py.bak-olivia-steps-20261128`（作業前コピー。`sdxl_agent_tuning` / `SDXL_AGENT_*` は含まれないことを確認済み）

## 変更した関数・定数と行番号

| 箇所 | 行番号 | 内容 |
|------|--------|------|
| 定数 `SDXL_AGENT_STEPS` / `SDXL_LIGHTNING_LORA` / `SDXL_AGENT_SAMPLER` | 1399–1405 | 許可 steps・Lightning LoRA 名・ステップ別サンプラー設定 |
| 新規 `sdxl_agent_tuning` | 1936–1948 | リクエスト JSON の `steps` を解釈（未指定=8、不正値は ValueError） |
| `generation_inputs` | 1974–2011 | `for_muse=True` かつ base=sdxl のときだけ tuning 適用。steps=8 なら Lightning LoRA を先頭に追加 |
| `add_sampler`（SDXL 分岐） | 2254–2283 | spec に `steps` があるときだけ 8/20/28 の設定を使う。無いときは従来どおり 28 / cfg 5.5 / euler_ancestral / normal |
| `build_graph` | 2480–2511 | `for_muse` を `generation_inputs` へ渡し、SDXL で spec に steps があるとき extras に含める |
| `begin_generation` | 3453 | `build_graph(..., for_muse=for_muse)` を渡す |

## steps の解釈を置いた場所

- **解釈・検証**: `sdxl_agent_tuning`（`generation_inputs` から、`for_muse and checkpoint_base == "sdxl"` のときだけ呼ぶ）
- **サンプラー反映**: `add_sampler` の SDXL 分岐（`spec` に `"steps"` キーがあるときだけ差し替え）
- **Lightning LoRA**: `generation_inputs` 内で `fitted` の先頭に `(sdxl_lightning_8step_lora.safetensors, 1.0)` を追加（チェックポイント直後・リクエスト LoRA より前）
- **レスポンス extras**: `build_graph` で `base == "sdxl"` かつ `"steps" in spec` のとき `extras["steps"]` をセット（flux / flux2 と同じパターン）

### ステップ別設定

| steps | sampler_name | scheduler | cfg | Lightning LoRA |
|------:|--------------|-----------|----:|:--------------:|
| 8（既定） | euler | sgm_uniform | 1.8 | あり |
| 20 | dpmpp_2m | karras | 5.5 | なし |
| 28 | euler_ancestral | normal | 5.5 | なし |

不正値のエラーメッセージ: `steps は 8 / 20 / 28 のいずれかにしてください。`（`begin_generation` が既存どおり 400 に変換）

## 画面側（/api/generate）の挙動を変えていないことの確認

1. `/api/generate` は `begin_generation(body, for_muse=False)` のまま。
2. `for_muse=False` のとき `generation_inputs` は SDXL に対して `sdxl_agent_tuning` を呼ばないため、spec に `steps` / `cfg` / `sampler_name` / `scheduler` が入らない。
3. `add_sampler` は `"steps" in spec` のときだけ差し替えるので、画面経路では従来の固定値（28 / 5.5 / euler_ancestral / normal）のまま。
4. 画面リクエストに `steps` フィールドが付いていても、上記のとおり無視される。
5. `static/` 配下と flux / flux2 の分岐コードには手を入れていない。

## コンパイル確認

このエージェント環境では Shell 実行が拒否され、`python -m py_compile app.py` をこちらから実行できなかった。  
変更箇所の構文は読み取りで確認済み。完了条件のため、手元で次を実行してください:

```powershell
cd C:\Users\akimi\Desktop\programming\create_picture\studio
python -m py_compile app.py
```

エラーなく終われば（何も表示されなければ）OK です。
