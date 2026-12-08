# FluentU Bot

Desktop app (tkinter UI) that does FluentU quizzes automatically. Same packaging as pastastrainer / memorybot.

## Use
1. Install (see below), open **FluentU Bot**.
2. **1. Open Chrome**, log in to FluentU (login is kept between runs), open a video page.
3. **2. Start**. The bot clicks *Quiz* itself and keeps going.

## How it answers
- Learn screens: reads word + definition, stores them in the knowledge base (`fluentu-kb.json`), clicks Continue.
- Pick the translation: hint -> word from the knowledge base, else memory from earlier rounds.
- Click-in-order: uses `data-place` on the word buttons.
- Unknown question: clicks *Don't know*, reads the green (correct) answer, remembers it. Next round it answers right.
  Or tick "Onbekende vraag: vraag mij" and the bot asks you.
- Typed questions: best effort. Unknown screens are saved to the **Debugmap** (html + png).
- Rounds: 0 = repeat until the screen stops changing, or set a number.

## Install
- Windows: `install.bat` (needs Python with tkinter), or build `FluentUBot-Setup.exe` with `python build.py` (needs Inno Setup).
- macOS: `./install.sh`, or `python3 build.py` for a .dmg.
- Linux: `./install.sh`.
- Uninstall: `install.bat -Uninstall` / `./install.sh --uninstall`.

Needs `icon.png` next to the scripts (included).

## Updates
`updater.py` checks GitHub releases of `c4vi4z/fluentubot` (rename `REPO` in `updater.py` if you use another repo). Release assets: `code.zip` (app.py, bot.py, updater.py, meta.json), `FluentUBot-Setup.exe`, `FluentUBot-<arch>.dmg`.

## Notes
- Chrome for Testing is downloaded once (version in `bot.py`, `VERSION`).
- Logs: `fluentubot.log` in the data folder (button *Logmap*).
- FluentU's terms probably forbid automation. Use at your own risk.
