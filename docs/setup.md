# Setup help

Run `sitetailor doctor` first. It lists what is missing and the command that fixes it.

## Windows (PowerShell)

```powershell
git clone https://github.com/Yagnik-Trivedi/SiteTailor.git sitetailor
cd sitetailor
py -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
npm ci --prefix tools/node
sitetailor studio
```

- **"running scripts is disabled on this system"**: run `Set-ExecutionPolicy -Scope Process RemoteSigned`, then activate again. It lasts until you close the window.
- **Python 3.14: "langgraph depends on xxhash ... no matching distributions"**: use Python 3.12 or 3.13, or install a matching `xxhash` wheel first.

## Mac and Linux

```bash
git clone https://github.com/Yagnik-Trivedi/SiteTailor.git sitetailor
cd sitetailor
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
npm ci --prefix tools/node
sitetailor studio
```

## Common problems

| You see | Do this |
|---|---|
| `sitetailor: command not found` | Activate the environment again (the `activate` line above) |
| "No browser" in `doctor` | `playwright install chromium`; on Linux add `--with-deps` |
| "The site could not be built" | Usually the connection dropped while packages were downloading. Check it and press Try again |
| "The studio could not open on port 8765" | It may be open already. Otherwise: `sitetailor studio --port 8766` |
| The first site is slow | The first run downloads the website packages |
| Every answer takes minutes | The model runs on the processor. `ollama ps` shows whether it uses the graphics card. On a laptop, plug in the charger and restart Ollama |

## Settings

Set these in your terminal. No `.env` file is read; [.env.example](../.env.example) lists them all.

- `SITETAILOR_MODEL`: one Ollama model for everything, for example `qwen3.5:4b`
- `SITETAILOR_WORKSPACES`: where sites in progress are kept (default: `workspaces`)

Still stuck? Open an issue with what you did, what you saw, and the output of `sitetailor doctor`.
