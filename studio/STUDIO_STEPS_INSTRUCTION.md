# 指示: エージェントAPI（/api/agent/generate）のSDXL生成にステップ選択を追加する

対象ファイル: このフォルダの `app.py`

## 作業前に
- `app.py` を `app.py.bak-olivia-steps-20261128` という名前でコピー保存すること。

## 変更内容
エージェントAPI（begin_generation の for_muse=True 経路）からの SDXL（base="sdxl"）生成に限り、リクエストJSONの任意フィールド `steps` で生成ステップを選べるようにする。

1. 受け付ける値は 8 / 20 / 28 のみ。未指定なら 8（新しい標準）。
2. それ以外の値が来たら ValueError を送出して弾く（begin_generation が 400 に変換する既存の仕組みに乗せる）。エラーメッセージは「steps は 8 / 20 / 28 のいずれかにしてください。」。
3. ステップごとのサンプラー設定（add_sampler の SDXL 分岐。現在は steps 28 / cfg 5.5 / euler_ancestral / scheduler normal で固定されている）:
   - 8: sampler_name="euler", scheduler="sgm_uniform", cfg=1.8。加えて Lightning LoRA を使う（次項）。
   - 20: sampler_name="dpmpp_2m", scheduler="karras", cfg=5.5。
   - 28: 現行どおり euler_ancestral / normal / cfg 5.5。
4. steps=8 のときだけ、モデルチェーンに `sdxl_lightning_8step_lora.safetensors`（strength 1.0）の LoraLoader を追加する。位置はチェックポイントの直後、リクエストで指定された LoRA より前（チェーンの先頭）。このファイルは ComfyUI の models/loras に配置済みである。
5. レスポンスの extras に、SDXL（エージェント経路）の場合も実際に使った steps を含める（既存の flux / flux2 の扱いに倣う）。

## 実装上の注意
- build_graph / generation_inputs / add_sampler のどこで分岐させるかは、既存の構造に一番自然な形でよい。
- ただし **/api/generate（画面側、for_muse=False）の SDXL 生成の挙動は一切変えない**こと。画面側では steps フィールドが来ても従来どおり 28 固定として扱う。
- flux / flux2 の分岐には触らない。UI（static/ 配下）には触らない。変更は app.py のみ。

## 完了条件
- `python -m py_compile app.py` が通ること。
- 結果を `steps-change-result.md`（このフォルダ内）に書くこと: 変更した関数名と行番号、steps の解釈をどこに置いたか、画面側の挙動を変えていないことをどう確認したか。
