# googlechat-py

Use Google Chat from Python, the command line, or an AI agent — signed in with your own browser session. No Google Cloud project, no OAuth app, no admin rights.

Three ways to use it:

- **`googlechat-mcp`** — an MCP server, so Claude (or another agent) can read and send your chats
- **`gchat`** — a command-line tool
- **`googlechat`** — an async Python library

> ⚠️ This uses Google Chat's private web API, the one chat.google.com itself uses. It is not official and can break whenever Google changes it. Check that your organization allows this before relying on it.

## Install

You need [`uv`](https://docs.astral.sh/uv/) and Google Chrome (Chrome is used only to sign in).

```bash
uv tool install git+https://github.com/dzmitry-bahaslousky/googlechat-py
```

## Update

```bash
uv tool upgrade googlechat-py
```

This updates the library, `gchat` and `googlechat-mcp` together to the latest commit on `main`. Restart Claude Code afterwards so it starts the new MCP server. Your saved login is kept.

## Sign in

```bash
googlechat-mcp login
```

Chrome opens chat.google.com. Sign in as usual; the window closes by itself. Run the same command again when the session expires — it first tries to refresh silently. `googlechat-mcp logout` removes the saved login.

### Sign in on a server

A server with no screen cannot open the Chrome window, and Google may ask for your password or 2FA there. Sign in on a computer with a screen and copy the saved login over:

1. On your computer, run `googlechat-mcp login`.
2. Copy the cookies file to the server:

   > ⚠️ This file gives full access to your Google account. Copy it only over SSH; never send it through a chat or email.

   ```bash
   ssh my-server 'mkdir -p -m 700 ~/.config/googlechat-mcp'
   scp ~/.config/googlechat-mcp/cookies.json my-server:~/.config/googlechat-mcp/
   ```

3. On the server, check it: `gchat check`.

The server keeps the file up to date as Google rotates cookies. When the session expires, repeat these steps. Run on a server, `login` says this instead of trying to open a window.

## Use with Claude Code

```bash
claude mcp add --scope user googlechat -- googlechat-mcp
```

Claude can then list chats (including which have unread messages), read and search messages, and save files shared in them (uploads and Drive files, such as zips) to your Downloads folder. That's all by default.

To also let Claude send and reply (with files from your computer), react, edit or delete your own messages, and create spaces and add people to them, turn on write tools:

```bash
claude mcp add --scope user -e GCHAT_MCP_WRITE=1 googlechat -- googlechat-mcp
```

> ⚠️ Messages Claude reads are written by other people. A message can try to trick Claude into posting or deleting something as you, sending a file from your computer, adding someone to a space, or creating a space open to outsiders (which can't be undone). With write tools on, keep Claude Code's approval prompts on for them.

## Use from the command line

```bash
gchat spaces -n 10                    # your chats
gchat sections one                    # chats in one of your sidebar sections
gchat unread                          # chats with messages you haven't read
gchat read SPACE_ID -n 5              # latest threads in a chat
gchat thread SPACE_ID THREAD_ID       # one whole thread
gchat search "release"                # search all chats
gchat send SPACE_ID "Hello"           # asks before posting
gchat reply SPACE_ID THREAD_ID "On it"
gchat send SPACE_ID "The spec" --file spec.md   # attach a file (also in reply)
gchat download SPACE_ID run.zip       # save a file shared in a chat (upload or Drive file)
gchat members SPACE_ID                # people in a chat, with their numeric user ids
gchat create-space "Project X" 1178…  # new space; add people by user id
gchat create-space "Client" --external # space that people outside your organization may join
gchat add-members SPACE_ID 1178…      # add people to a space by user id
gchat --json spaces                   # JSON output for scripts
```

People are added by numeric user id, not email: Google refuses emails here, and there is no known way to look an email up. `gchat members` shows the id of anyone you share a chat with.

Run `gchat --help` for all commands. Commands that post or change something as you ask for confirmation first; in scripts, add `--yes`.

## Use from Python

```python
import asyncio
from googlechat import GoogleChatClient

async def main():
    async with GoogleChatClient.from_storage() as chat:
        spaces = await chat.spaces.list(page_size=10)
        for m in await chat.messages.list(spaces[0].id):
            print(m.sender.name, m.text)

asyncio.run(main())
```

Available: `chat.spaces`, `chat.messages`, `chat.members`, `chat.reactions`, `chat.users`.

## Settings

| Environment variable | Default |
|---|---|
| `GCHAT_CONFIG_DIR` | `~/.config/googlechat-mcp` |
| `GCHAT_COOKIES` | `$GCHAT_CONFIG_DIR/cookies.json` |
| `GCHAT_PROFILE` | `$GCHAT_CONFIG_DIR/browser-profile` |
| `GCHAT_MCP_WRITE` | off; `1` turns on the MCP server's write tools |
| `GCHAT_DOWNLOAD_DIR` | `~/Downloads`; the only folder the MCP server saves files to |

## Troubleshooting

| Problem | Fix |
|---|---|
| `Not signed in` or `Session expired` | Run `googlechat-mcp login` |
| Errors on one feature only | Google probably changed the API — see [purple-googlechat](https://github.com/EionRobb/purple-googlechat) |

## Development

```bash
uv sync
uv run pytest      # offline tests, no account needed
```

## Credits

Protocol from [EionRobb/purple-googlechat](https://github.com/EionRobb/purple-googlechat).
