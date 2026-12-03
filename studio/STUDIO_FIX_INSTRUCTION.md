# Task: three surgical changes to the Atelier R studio front-end

Edit ONLY the file `static/app.js` in this folder (the studio folder is the working directory).
Do not modify any other file. Do not reformat the file. Keep every other behavior identical.

## Change 1 — never display the raw output path
In `loadOptions()`, find:
```js
  if (data.output_dir) {
    outputFolder = data.output_dir;
    outputDir.textContent = data.output_dir;
  }
```
Replace the third line so the element shows a generic label instead of the real path:
```js
    outputDir.textContent = "outputフォルダ";
```
The `outputFolder = data.output_dir;` line MUST stay unchanged (the open-folder button uses that variable).

## Change 2 — initial checkpoint
Find:
```js
      if (item.name === "Holy Mix") option.selected = true;
```
Change the name to `"AnimeMix v8"` so the studio initially selects the AnimeMix v8 checkpoint.

## Change 3 — initial LoRA and strength
Find:
```js
  if (!selectedLoras.length && data.loras.some((item) => item.id === "olivia.safetensors")) {
    selectedLoras = [{ id: "olivia.safetensors", strength: 1 }];
  }
```
Change both occurrences of the id to `"olivia_v2_character_e07.safetensors"` and the strength to `0.8`:
```js
  if (!selectedLoras.length && data.loras.some((item) => item.id === "olivia_v2_character_e07.safetensors")) {
    selectedLoras = [{ id: "olivia_v2_character_e07.safetensors", strength: 0.8 }];
  }
```
Do NOT change the default strength used when a user manually adds a LoRA elsewhere in the file (that is out of scope).

## Report
Write a short summary of exactly what you changed (with line numbers) to `studio-fix-result.md` in this folder.
