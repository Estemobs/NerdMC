# Contributing

Thank you for wanting to contribute to NerdMC!

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Copy `config.json.example` to `config.json` and fill in your details (Discord token, Minecraft connection). `config.json` is ignored by git.

## Running

```bash
python main.py
```

Requirement: `tmux` installed on the system.

## Checks before a PR

```bash
ruff check .
python -m unittest -v
python -m compileall -q .
```

## License

This project is under the MIT license.
