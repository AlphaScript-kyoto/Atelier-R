Set-Location 'C:\Users\akimi\Desktop\programming\create_picture\studio'
& 'C:\Users\akimi\AppData\Local\cursor-agent\agent.cmd' --trust -p 'Read STUDIO_FIX_INSTRUCTION.md in the current directory and follow it exactly. Only edit static/app.js as instructed. Write the summary to studio-fix-result.md.' *> studio-fix-run.log
"DONE exit=$LASTEXITCODE" | Out-File -Append studio-fix-run.log
