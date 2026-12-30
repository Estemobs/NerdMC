import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

# main.py charge la config à l'import : on pointe vers l'exemple fourni.
os.environ.setdefault('NERDMC_CONFIG', 'config.json.example')

import main  # noqa: E402


class LoadConfigTest(unittest.TestCase):
    def _write(self, payload):
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        f.write(payload)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_example_config_is_valid(self):
        data = main.load_config('config.json.example')
        self.assertIn('token', data)
        self.assertIn('command_prefix', data)

    def test_missing_file_exits(self):
        with self.assertRaises(SystemExit):
            main.load_config('/nonexistent/config.json')

    def test_missing_token_exits(self):
        path = self._write(json.dumps({'command_prefix': '!'}))
        with self.assertRaises(SystemExit):
            main.load_config(path)

    def test_invalid_json_exits(self):
        path = self._write('{not json')
        with self.assertRaises(SystemExit):
            main.load_config(path)


class ChatRegexTest(unittest.TestCase):
    def test_matches_chat_line(self):
        match = main.CHAT_RE.search('[12:00:00] [Server thread/INFO]: <Steve> hello')
        self.assertEqual(match.groups(), ('Steve', 'hello'))

    def test_ignores_system_line(self):
        self.assertIsNone(main.CHAT_RE.search('[12:00:00] [Server thread/INFO]: Steve joined the game'))


class MentionsTest(unittest.TestCase):
    def test_bot_never_pings_anyone(self):
        # An empty "parse" list tells Discord to ignore every mention in the text.
        self.assertEqual(main.bot.allowed_mentions.to_dict(), {'parse': []})


class DiscordToMinecraftTest(unittest.IsolatedAsyncioTestCase):
    def test_text_is_kept_on_one_short_line(self):
        self.assertEqual(main._one_line('hi\r\nstop\u2028op me\x1b[A\tend\n'), 'hi stop op me [A end')
        self.assertEqual(main._one_line('\n \n'), '')
        self.assertEqual(len(main._one_line('a' * 2000)), main.MAX_RELAY_LENGTH)

    async def _relay(self, content):
        message = mock.Mock(content=content, channel=mock.Mock(id=42))
        message.author.bot = False
        message.author.__str__ = lambda _: 'steve'
        with (
            mock.patch.object(main.bot, 'minecraft_channel_id', 42, create=True),
            mock.patch.object(main.bot, 'process_commands', mock.AsyncMock()) as commands,
            mock.patch.object(main.subprocess, 'run') as run,
        ):
            await main.on_message(message)
        commands.assert_awaited_once()
        return [call.args[0] for call in run.call_args_list]

    async def test_multi_line_message_is_one_say(self):
        (cmd,) = await self._relay('hello\nstop')
        self.assertEqual([arg for arg in cmd if 'hello' in arg], ['say steve: hello stop'])
        self.assertEqual(cmd[cmd.index('say steve: hello stop') - 1], '-l')

    async def test_message_without_text_is_not_sent(self):
        self.assertEqual(await self._relay(''), [])

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is required')
    def test_console_receives_each_message_as_one_line(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        out = os.path.join(folder, 'console')
        session = f'nerdmc-test-{os.getpid()}'
        subprocess.run(['tmux', 'new-session', '-d', '-s', session, f'cat > {out}'], check=True)
        self.addCleanup(subprocess.run, ['tmux', 'kill-session', '-t', session])
        with (
            mock.patch.object(main, 'minecraft_tmux_session', session),
            mock.patch.object(main, 'use_sudo', False),
        ):
            for text in ('a\nstop', 'Enter;', 'x ; y \\;', "it's $HOME"):
                subprocess.run(main._say_command('steve', main._one_line(text)), check=True)
        time.sleep(0.5)
        with open(out, encoding='utf-8') as f:
            self.assertEqual(f.read().splitlines(), [
                'say steve: a stop', 'say steve: Enter;', 'say steve: x ; y \\;', "say steve: it's $HOME"])


class RelayStateTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.path = os.path.join(folder, 'relay_state.json')

    def test_round_trip_then_forget(self):
        self.assertIsNone(main.load_relay_channel(self.path))
        main.save_relay_channel(self.path, 42)
        self.assertEqual(main.load_relay_channel(self.path), 42)
        main.save_relay_channel(self.path, None)
        self.assertIsNone(main.load_relay_channel(self.path))
        main.save_relay_channel(self.path, None)

    def test_damaged_state_is_ignored(self):
        for payload in ('{not json', '[]', '{}', '{"channel_id": "42"}'):
            with self.subTest(payload=payload):
                with open(self.path, 'w', encoding='utf-8') as f:
                    f.write(payload)
                self.assertIsNone(main.load_relay_channel(self.path))


@unittest.skipUnless(shutil.which('tail'), 'tail is required')
class RestoreRelayTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.log_path = os.path.join(folder, 'latest.log')
        with open(self.log_path, 'w', encoding='utf-8') as f:
            f.write('[12:00:00] [Server thread/INFO]: <Steve> old\n')
        self.channel = mock.Mock(id=42, send=mock.AsyncMock())
        for patch in (
            mock.patch.object(main, 'state_path', os.path.join(folder, 'relay_state.json')),
            mock.patch.object(main, 'minecraft_log_path', self.log_path),
            mock.patch.object(main, 'use_sudo', False),
            mock.patch.object(main.bot, 'get_channel', lambda i: self.channel if i == 42 else None),
            mock.patch.object(main.bot, 'fetch_channel', self._fetch_channel),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.addAsyncCleanup(main._stop_relay)

    async def _fetch_channel(self, channel_id):
        if channel_id == 43:
            return mock.Mock(id=43, send=mock.AsyncMock())
        raise main.discord.DiscordException('unknown channel')

    async def test_archived_thread_is_fetched(self):
        main.save_relay_channel(main.state_path, 43)
        await main._restore_relay()
        self.assertEqual(main.bot.minecraft_channel_id, 43)

    async def test_disable_reports_a_failed_save(self):
        ctx = mock.Mock(send=mock.AsyncMock())
        os.mkdir(main.state_path)  # a folder cannot be removed with unlink
        await main.disable.callback(ctx)
        ctx.send.assert_awaited_with(main.SAVE_FAILED)

    async def test_saved_relay_only_sends_new_messages(self):
        main.save_relay_channel(main.state_path, 42)
        await main._restore_relay()
        process = main.bot.minecraft_log_process
        await main._restore_relay()  # a reconnection must not start a second tail
        self.assertIs(main.bot.minecraft_log_process, process)

        for _ in range(50):
            with open(self.log_path, 'a', encoding='utf-8') as f:
                f.write('[12:00:01] [Server thread/INFO]: <Steve> new\n')
            await asyncio.sleep(0.1)
            if self.channel.send.await_count:
                break
        self.assertEqual(self.channel.send.await_args_list[0].args, ('Steve: new',))

    async def test_nothing_starts_without_a_usable_state(self):
        await main._restore_relay()
        self.assertIsNone(getattr(main.bot, 'minecraft_channel_id', None))
        main.save_relay_channel(main.state_path, 7)
        await main._restore_relay()
        self.assertIsNone(getattr(main.bot, 'minecraft_channel_id', None))
        # Kept: the server may only be unavailable for now.
        self.assertEqual(main.load_relay_channel(main.state_path), 7)


if __name__ == '__main__':
    unittest.main()
