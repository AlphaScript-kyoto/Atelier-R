# Atelier R スタジオに「2人モード（couple）」を追加する

## 背景

- 対象コードはこのフォルダの `app.py` と `static/index.html` / `static/app.js`（Atelier R スタジオ）。
- スタジオが使う ComfyUI には、カスタムノードパック **Saya Couple**（`ComfyUI\custom_nodes\saya-comfy-couple-plus`）が導入済みで、ノードクラス `SayaMultiCouple` と `SayaSplitMask` が登録済みであることを確認済み。**ComfyUI 側と Saya パック側は変更しないこと。**
- 目的: 2人のキャラクターを1枚の絵に入れるとき、髪色・衣装・小物などの属性が混ざる問題を防ぐため、場面（MAIN）・共同動作（ACTION）・キャラ1（P1）・キャラ2（P2）のプロンプトを分けて与え、画面左右で分離制御する生成モードを追加する。
- 検証済みの動作仕様（手元の ComfyUI ワークフローで生成成功済み）:
  - チェックポイント + LoRA チェーン（通常どおり全域適用）→ CLIP skip -2
  - MAIN / ACTION / P1 / P2 / NEGATIVE をそれぞれ CLIPTextEncode
  - SayaSplitMask（direction "vertical", split 50, blur 0, swap false、latent は生成に使う EmptyLatentImage）に mask_1 / mask_2 を作らせる
  - SayaMultiCouple（model_1, clip, mask_1, mask_2, pos_1, neg_1, pos_2, neg_2, strength_1=1.0, strength_2=1.0, main, action, solo=false, ownership="static_split"）の出力 0=MODEL / 2=positive / 3=negative を KSampler に渡す
  - サンプラーは SDXL 既定どおり 28 steps / cfg 5.5 / euler_ancestral / normal

## 作業前のバックアップ（必須）

編集前にコピーを作ること:

- `app.py` → `app.py.bak-couple-20261202`
- `static/index.html` → `static/index.html.bak-couple-20261202`
- `static/app.js` → `static/app.js.bak-couple-20261202`

## 変更内容 1: app.py（API / グラフ生成）

1. `build_graph` のモードに `"couple"` を追加し、新関数 `build_couple(spec, prefix)` に振り分ける（`build_create` の構成に倣う）。
2. `generation_inputs` で、couple モードのときだけ追加フィールドを読み取り spec に入れる:
   - `prompt_p1`（必須・空なら ValueError で分かりやすい日本語メッセージ）
   - `prompt_p2`（必須・同上）
   - `prompt_action`（任意、既定 ""）
   - `split`（整数 10〜90、既定 50、範囲外は既定に丸めるかエラー）
   - `swap`（真偽、既定 false）
   - 既存の `prompt` は MAIN（場面・背景。人物の描写は入れない前提）として扱い、従来どおり必須。
   - couple モードは **SDXL ベースのチェックポイント専用**とする。base が sdxl 以外なら ValueError で「2人モードはSDXL専用です」等の明確なメッセージを返す。
3. `build_couple` のグラフ構成:
   - チェックポイントと LoRA チェーンは既存の `model_nodes()` をそのまま使う（LoRA は従来どおり全域適用。このモードでは LoRA の割り当ても従来の body 仕様どおり）。
   - CLIP エンコードは `prompt_clip(graph)` の CLIP を使う。
   - latent・サイズ・シード・保存（SaveImage 等）・拡大縮小の流れは `build_create` と同一にし、生成結果が通常生成と同じ出力フロー（ギャラリー表示、エージェント側のジョブ照会）に乗るようにする。
   - ノード ID は `build_create` のグラフと衝突しない範囲を使うこと（40番台を想定。着手前に build_create の使用 ID を確認すること）。
   - MAIN / ACTION / P1 / P2 / NEGATIVE の CLIPTextEncode を追加。NEGATIVE は create モードと同じ拡張済みネガティブを neg_1 / neg_2 の両方に使う。
   - SayaSplitMask: direction "vertical"、split = spec の split、blur 0.0、swap = spec の swap、latent = サンプラーに渡すのと同じ latent ノード。
   - SayaMultiCouple: model_1 = model_nodes の model_ref、clip = prompt_clip(graph)、mask_1 / mask_2 = SayaSplitMask の出力 0 / 1、pos_1 = P1、neg_1 = NEGATIVE、pos_2 = P2、neg_2 = NEGATIVE、strength_1 = 1.0、strength_2 = 1.0、main = MAIN、action = ACTION（prompt_action が空のときは action 入力自体を付けない）、solo = false、ownership = "static_split"。
   - KSampler は model / positive / negative を SayaMultiCouple の出力 0 / 2 / 3 から取る。steps / cfg / sampler_name / scheduler は create モードの SDXL 経路と同一（既定 28 / 5.5 / euler_ancestral / normal、spec の上書きがある場合の扱いも add_sampler と同一）。`add_sampler` に参照差し替えの引数を足す方法でも、build_couple 内で同等に組み立てる方法でもよいが、**create / vary / expand / video の既存動作は一切変えないこと**。
   - VAEDecode 以降は build_create と同じ。

## 変更内容 2: 画面（static/index.html / static/app.js）— 最小限

- 既存のモード切替の近くに「2人モード」のトグルを追加する。
- ON のときだけ「共同動作（任意）」「キャラ1（左）」「キャラ2（右）」の入力欄を表示し、既存のプロンプト欄は場面（MAIN）として使う旨の短い注記を添える。
- 生成リクエストは mode: "couple" と prompt / prompt_action / prompt_p1 / prompt_p2 を送る（チェックポイント・LoRA・サイズ・シード等の既存フィールドは従来どおり）。
- OFF のときの画面とリクエストは従来と完全に同一に保つ。既存 UI の見た目や文言は他に変更しない。

## 制約

- ComfyUI 本体、Saya パック、他のカスタムノードには触らない。
- エージェント認証（Bearer トークン等）の仕組みは変えない。
- ファイル内の既存のコード様式（日本語コメント含む）に合わせる。
- 編集後、`app.py` を ComfyUI の venv の Python（`C:\Users\akimi\Desktop\programming\create_picture\ComfyUI\.venv\Scripts\python.exe`）で `py_compile` し、エラーがないことを確認する。`app.js` を変更した場合は可能な範囲で構文チェックを行う。
- **スタジオサーバーと ComfyUI の再起動はしないこと**（再起動と実生成テストはオリヴィアが行う）。

## 結果報告（必須）

作業が終わったら `C:\Users\akimi\Desktop\programming\AI-sync\atelier-couple-mode-2026-12-02-result.md` に以下を書くこと:

- 変更したファイルと関数の一覧
- 追加したリクエストフィールドと検証ルール
- 画面側の変更点
- py_compile 等のチェック結果
- 指示と異なる判断をした箇所があれば、その内容と理由
