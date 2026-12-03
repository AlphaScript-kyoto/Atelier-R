# Studio Fix Result

Edited only `static/app.js`. Three surgical changes:

1. **Line 900** — `outputDir.textContent` now shows `"outputフォルダ"` instead of the raw `data.output_dir` path. `outputFolder = data.output_dir` (line 899) is unchanged.

2. **Line 922** — Initial checkpoint selection changed from `"Holy Mix"` to `"AnimeMix v8"`.

3. **Lines 931–932** — Initial LoRA default changed from `olivia.safetensors` (strength `1`) to `olivia_v2_character_e07.safetensors` (strength `0.8`). Manual LoRA-add strength elsewhere was not touched.
