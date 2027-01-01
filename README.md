# NerdMC

NerdMC is a Discord bot. It relays the game messages live to a chosen Discord channel.

```mermaid
flowchart LR
    M["Minecraft server<br>(tmux session)"] -- "latest.log" --> B["NerdMC"]
    B -- "chat messages" --> D["Discord channel"]
    D -- "messages" --> B
    B -- "say command through tmux" --> M
```

## Main features

- Sends the Minecraft chat live to a Discord channel
- Turns the relay on or off
- Formats messages to make them easier to read
- **`!status` command**: shows the current state of the bot (Minecraft channel, log reading, process, configuration)
- Handles errors and resources cleanly
- Checks the configuration at startup

## Installation

### Clone the repository

```
git clone https://github.com/estemobs/NerdMC.git
```

### Install the dependencies

```
pip install -r requirements.txt
```

### Configuration

Copy the example file and fill in your details:

```bash
cp config.json.example config.json
```

Settings available in `config.json`:

| Field | Description | Required |
|-------|-------------|----------|
| `token` | Token of your Discord bot | Yes |
| `command_prefix` | Command prefix (e.g. `!`) | Yes |
| `minecraft_log_path` | Path to the Minecraft `latest.log` file | No (default: `/home/minecraft/logs/latest.log`) |
| `minecraft_tmux_session` | Name of the Minecraft server's tmux session | No (default: `minecraft`) |
| `use_sudo` | `true` if the bot needs sudo for tail/tmux | No (default: `true`) |

> **Note**: the bot checks the configuration at startup and exits with a clear error message if a required field is missing or if the JSON is invalid.

## Usage

Start the Discord bot:
```
python main.py
```

### Discord commands

The bot answers these commands in the channels where it can read and send messages:

- `!enable`: turns on the relay between Minecraft and Discord in the current channel
- `!disable`: turns off the relay between Minecraft and Discord
- `!status`: shows the current state of the bot (in any channel where the bot can send messages)

The relay channel is saved in `relay_state.json`, next to `config.json`: the relay resumes by itself after a bot restart, until `!disable`.

> **Note**: `!enable` and `!disable` require the administrator permission on the Discord server.

## Notes

- Make sure that `tmux` is installed and that your Minecraft server runs in a named tmux session (`minecraft` by default).
- If `use_sudo` is `true`, the bot must be able to run `sudo tail` and `sudo tmux` without a password. Add a sudoers rule if needed.
- Check that your Discord bot account has the permissions it needs in the channels.
- The bot needs read access to the Minecraft log file (`latest.log`).

## Troubleshooting

### The bot does not start

- Check that `config.json` exists and contains valid JSON
- Make sure that the required fields `token` and `command_prefix` are present and not empty
- Read the error messages shown at startup for details

### No Minecraft message appears in Discord

- Use `!status` to check the state of the bot
- Make sure that the relay is on (`!enable` in the channel you want)
- Check that the Minecraft log file exists at the configured path
- Check that the bot is allowed to read the log file
- Check that the log reading process is active (shown in `!status`)

### Discord messages do not appear in Minecraft

- Use `!status` to check that the Minecraft channel is set
- Make sure that the Minecraft server runs in a tmux session with the configured name
- Check that the bot is allowed to run the tmux commands (with sudo if needed)
- Read the bot logs for errors raised while sending messages

## Project status

**Project finished**. Every feature described above is delivered (versions in [CHANGELOG.md](CHANGELOG.md)) and covered by unit tests (`python -m unittest -v`); the CI runs the linter (`ruff check .`), the tests and the compile check. Dependency updates are automated by Renovate.

> Recommended last step before production: check the relay in real conditions, on a Minecraft server (`tmux` + `sudo`) and a test Discord server.

## Contributing

You can contribute to this bot with pull requests or by joining the discussions on GitHub.

To send a pull request:
1. Fork the repository
2. Create a branch for your feature (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push the branch (`git push origin feature/amazing-feature`)
5. Open a pull request

## License

This project is under the MIT license, see the [LICENSE](LICENSE) file for details.
