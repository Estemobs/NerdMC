import discord
from discord.ext import commands
import json
import os
import subprocess
import asyncio
import atexit
import logging
import shutil
import signal
import re
import unicodedata

config_path = os.environ.get('NERDMC_CONFIG', 'config.json')
# Kept next to the config file, so the relay can be restored after a restart.
state_path = os.path.join(os.path.dirname(os.path.abspath(config_path)), 'relay_state.json')
SAVE_FAILED = (
    "Attention : ce choix n'a pas pu être enregistré, "
    "le bot reviendra à l'état précédent s'il redémarre."
)
REQUIRED_SETTINGS = ('token', 'command_prefix')
MAX_RELAY_LENGTH = 256  # same limit as the game chat
CHAT_RE = re.compile(r'<([^>]+)> (.+)')

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('nerdmc')


def load_config(path):
    if not os.path.exists(path):
        raise SystemExit(
            f"Configuration introuvable : {path}. Copiez config.json.example vers config.json."
        )
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Configuration invalide ({path}) : {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"Configuration invalide ({path}) : un objet JSON est attendu.")
    missing = [key for key in REQUIRED_SETTINGS if not data.get(key)]
    if missing:
        raise SystemExit(f"Configuration invalide ({path}) : champs manquants {', '.join(missing)}.")
    if not isinstance(data['command_prefix'], str) or not data['command_prefix'].strip():
        raise SystemExit(f"Configuration invalide ({path}) : command_prefix doit être une chaîne non vide.")
    return data


def load_relay_channel(path):
    """Return the saved relay channel id, or None if there is none."""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            channel_id = json.load(f)['channel_id']
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("État du relais illisible (%s) : %s", path, exc)
        return None
    return channel_id if isinstance(channel_id, int) else None


def save_relay_channel(path, channel_id):
    """Save the relay channel id; None forgets it. Return False if it failed."""
    try:
        if channel_id is None:
            if os.path.exists(path):
                os.unlink(path)
            return True
        tmp_path = f"{path}.tmp"
        with open(tmp_path, 'w', encoding='utf-8') as f:
            json.dump({'channel_id': channel_id}, f)
        os.replace(tmp_path, path)
    except OSError as exc:
        log.warning("Impossible d'enregistrer l'état du relais (%s) : %s", path, exc)
        return False
    return True


config = load_config(config_path)

intents = discord.Intents.default()
intents.message_content = True

minecraft_log_path = config.get('minecraft_log_path', '/home/minecraft/logs/latest.log')
minecraft_tmux_session = config.get('minecraft_tmux_session', 'minecraft')
use_sudo = config.get('use_sudo', True)

# Relayed chat is untrusted: no message sent by the bot may ping anyone.
bot = commands.Bot(
    command_prefix=config['command_prefix'],
    intents=intents,
    allowed_mentions=discord.AllowedMentions.none(),
)

if shutil.which('tmux') is None:
    log.warning("tmux introuvable dans le PATH : l'envoi Discord → Minecraft ne fonctionnera pas.")


def _terminate(proc):
    """Tue le groupe de processus : sudo lance tail dans un sous-processus."""
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        pass


async def _stop_relay():
    bot.minecraft_channel_id = None
    proc = getattr(bot, 'minecraft_log_process', None)
    bot.minecraft_log_process = None
    task = getattr(bot, 'read_task', None)
    bot.read_task = None

    if proc is not None and proc.poll() is None:
        _terminate(proc)
        try:
            await asyncio.wait_for(asyncio.to_thread(proc.wait), timeout=5.0)
        except asyncio.TimeoutError:
            log.warning("Le processus tail ne s'arrête pas, kill forcé.")
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
    if task is not None:
        task.cancel()


def _start_relay(channel):
    # -n 0: only new lines, otherwise each start would post old messages again.
    cmd = ['tail', '-n', '0', '-F', minecraft_log_path]
    if use_sudo:
        cmd.insert(0, 'sudo')
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        bufsize=1,
        universal_newlines=True,
        text=True,
        start_new_session=True,
    )
    bot.minecraft_log_process = proc
    bot.minecraft_channel_id = channel.id
    bot.read_task = asyncio.create_task(_read_log(channel, proc))


async def _restore_relay():
    """Start the relay saved before a restart. Does nothing if it already runs."""
    if getattr(bot, 'minecraft_channel_id', None):
        return
    channel_id = load_relay_channel(state_path)
    if channel_id is None:
        return
    channel = bot.get_channel(channel_id)
    if channel is None:  # archived threads are not in the cache
        try:
            channel = await bot.fetch_channel(channel_id)
        except (discord.DiscordException, OSError) as exc:
            log.warning("Relais non rétabli : canal %s introuvable (%s).", channel_id, exc)
            return
        if getattr(bot, 'minecraft_channel_id', None):  # enabled in the meantime
            return
    try:
        _start_relay(channel)
    except OSError:
        log.exception("Relais non rétabli : lecture des logs impossible")
        return
    log.info("Relais rétabli dans le canal %s.", channel_id)


async def _read_log(channel, proc):
    try:
        while True:
            line = await asyncio.to_thread(proc.stdout.readline)
            if not line:
                break
            match = CHAT_RE.search(line.strip())
            if match:
                username, message = match.groups()
                await channel.send(f"{username}: {message}")
    except asyncio.CancelledError:
        pass
    except Exception:
        log.exception("Erreur dans la lecture des logs Minecraft")


def _cleanup():
    _terminate(getattr(bot, 'minecraft_log_process', None))


atexit.register(_cleanup)


@bot.event
async def on_ready():
    log.info("%s has connected to Discord!", bot.user)
    game = discord.Game(name="mc.forezaaaa.fr")
    await bot.change_presence(activity=game)
    # on_ready also fires after a reconnection; _restore_relay handles that.
    await _restore_relay()


@bot.command()
async def enable(ctx):
    if not ctx.author.guild_permissions.administrator:
        await ctx.send("Vous n'avez pas les permissions nécessaires pour exécuter cette commande.")
        return

    await _stop_relay()
    _start_relay(ctx.channel)
    saved = save_relay_channel(state_path, ctx.channel.id)
    await ctx.send("Relais actif : Minecraft → Discord et Discord → Minecraft dans ce canal.")
    if not saved:
        await ctx.send(SAVE_FAILED)


@bot.command()
async def disable(ctx):
    if not ctx.author.guild_permissions.administrator:
        await ctx.send("Vous n'avez pas les permissions nécessaires pour exécuter cette commande.")
        return

    # Also forget a saved relay that could not be restored.
    saved = save_relay_channel(state_path, None)
    if getattr(bot, 'minecraft_channel_id', None):
        await _stop_relay()
        await ctx.send("Relais désactivé.")
    else:
        await ctx.send("Le relais n'était pas activé.")
    if not saved:
        await ctx.send(SAVE_FAILED)


@bot.command()
async def status(ctx):
    channel_id = getattr(bot, 'minecraft_channel_id', None)
    process = getattr(bot, 'minecraft_log_process', None)
    process_running = process is not None and process.poll() is None
    embed = discord.Embed(
        title="NerdMC — état",
        color=discord.Color.green() if channel_id else discord.Color.orange(),
    )
    embed.add_field(
        name="Relais Discord → Minecraft",
        value=f"<#{channel_id}>" if channel_id else "désactivé",
        inline=False,
    )
    embed.add_field(name="Lecture des logs", value="active" if process_running else "inactive", inline=True)
    embed.add_field(name="Fichier de log", value=f"`{minecraft_log_path}`", inline=True)
    embed.add_field(name="Session tmux", value=f"`{minecraft_tmux_session}`", inline=True)
    embed.add_field(name="sudo", value="oui" if use_sudo else "non", inline=True)
    await ctx.send(embed=embed)


def _one_line(text):
    """Return text on a single line, without control characters, cut to the chat limit."""
    text = ''.join(' ' if unicodedata.category(c) in ('Cc', 'Zl', 'Zp') else c for c in text)
    text = ' '.join(text.split())
    return text if len(text) <= MAX_RELAY_LENGTH else text[:MAX_RELAY_LENGTH - 1] + '…'


def _say_command(username, text):
    line = f"say {_one_line(username)}: {text}"
    if line.endswith(';'):  # tmux reads a final ";" as the end of its own command
        line = line[:-1] + '\\;'
    # One tmux call for the text and Enter, so two messages cannot be mixed.
    target = ['send-keys', '-t', minecraft_tmux_session]
    cmd = ['tmux', *target, '-l', line, ';', *target, 'Enter']
    return ['sudo', *cmd] if use_sudo else cmd


async def _send_to_minecraft(username, text):
    try:
        await asyncio.to_thread(
            subprocess.run,
            _say_command(username, text),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=True,
        )
        log.info("Message envoyé dans Minecraft : %s", text)
    except subprocess.CalledProcessError as e:
        log.error("Erreur lors de l'envoi du message dans Minecraft : %s\n%s", e, e.stderr)
    except Exception:
        log.exception("Erreur lors de l'envoi du message dans Minecraft")


@bot.event
async def on_message(message):
    if message.author.bot:
        return

    channel_id = getattr(bot, 'minecraft_channel_id', None)
    if channel_id and message.channel.id == channel_id:
        username = str(message.author)
        text = _one_line(message.content)
        if text:
            await _send_to_minecraft(username, text)

    await bot.process_commands(message)


def run_bot():
    bot.run(config['token'])


if __name__ == "__main__":
    run_bot()
