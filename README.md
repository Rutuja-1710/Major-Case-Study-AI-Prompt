# AI-Based Daily Task & Priority Management Assistant (Case Study 3)

## Run it (all free)
```
pip install -r requirements.txt
streamlit run app.py                      # dashboard; works immediately with the offline engine
```
### Use a real AI (pick one)
* **Ollama (recommended, local, no limits):** install from ollama.com, then `ollama pull llama3.2` (or `qwen2.5:7b`). Choose "Ollama" in the sidebar.
* **Gemini (free tier):** get a key in Google AI Studio; set `GEMINI_API_KEY` or paste it in the sidebar. Copy the exact model ID from AI Studio into the Model box if the default is rejected.
* **Groq (free tier):** key from console.groq.com; set `GROQ_API_KEY`.
If the AI fails or the quota runs out, the app falls back to the offline rules automatically.

## Produce your own AI results for the report
```
python -m scripts.run_tests                                  # offline baseline (already done)
python -m scripts.run_prompt_versions --engine ollama        # V1, V2, V3 on all scenarios; writes results/prompt_versions_ollama.md
python report/build_report.py                                # rebuilds the PDF; add your V1/V2/V3 table from the .md file
```
## Automation
```
python -m scripts.automation --once                          # process inbox/, status updates, reminders
python -m scripts.automation --watch --interval 60           # keep running
```
Drop a .txt/.eml file into `inbox/` to record tasks; name a file `update_*.txt` for status updates ("Priya finished the user guide").
Optional reminders by e-mail/Telegram: set SMTP_HOST, SMTP_USER, SMTP_PASS, NOTIFY_EMAIL_TO / TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID; edit data/team.csv.

## Folder guide
app.py (dashboard) · assistant/ (engine, prompts, DB) · scripts/ (tests, automation) · data/ (sample inputs, answer keys, tasks_dataset.csv, tasks.db)
results/ (test results, automation log, stored_task_records.csv) · docs/ (workflow diagram, screenshots, demo_script.md) · report/ (PDF)
