# FreshBooks read-only MCP for macOS

This fork of [AlexlaGuardia/MCP-Freshbooks](https://github.com/AlexlaGuardia/MCP-Freshbooks) connects a local MCP client to **one selected FreshBooks business**. Its 27 tools can retrieve invoices, contacts, payments, expenses, estimates, time entries, projects, catalog items, taxes and reports. They cannot create, update, delete or send records. There is no hosted mode or write toggle.

## Install

Use macOS on Apple silicon, Python 3.12 and a dedicated local directory. The lock file contains wheel hashes for this platform. Run these commands from a reviewed checkout of this fork.

```sh
python3.12 -m venv --copies .venv
.venv/bin/python -I -m pip install --only-binary=:all: --require-hashes -r requirements.txt
.venv/bin/python -I -m pip check
.venv/bin/python -I -B tests/test_readonly.py
.venv/bin/python -I -B tests/stdio.py
```

Do not install the upstream PyPI package for this configuration.

## Connect FreshBooks

1. Create a dedicated **Private App** in [FreshBooks developer settings](https://my.freshbooks.com/#/developer). Set the only redirect to `https://localhost:8555/callback`.
2. Use only these [read scopes](https://www.freshbooks.com/api/scopes). Omit any resources you do not need. Related tools may then return HTTP 403.

   ```text
   user:profile:read
   user:clients:read
   user:invoices:read
   user:estimates:read
   user:expenses:read
   user:payments:read
   user:projects:read
   user:time_entries:read
   user:taxes:read
   user:billable_items:read
   user:reports:read
   ```

3. Run `./Connect.command` locally. Enter the client ID and secret at the hidden prompts. Never put secrets, tokens or redirect URLs in chat, the repository or MCP settings.
4. Check the app name and permissions in your browser. Cancel if any permission allows writes. After consent, a localhost connection error is expected. Copy the entire redirected address into the hidden Terminal prompt within five minutes. Do not bypass certificate warnings. Close that tab and clear any sensitive clipboard contents.
5. Choose the displayed number of the business you intend to use. Run the helper again to change the selection or reauthorize.

The helper reserves both loopback addresses on port 8555 without listening. It validates the exact redirect and a single-use random state before exchanging a code. The private app's read scopes are the provider-side boundary. The helper rejects unapproved scopes when FreshBooks reports them. It cannot independently verify scopes omitted from a token response. The app may have provider access to multiple memberships, but the MCP tools cannot change the chosen business.

## Register with Codex

From the checkout, register once with `codex mcp add freshbooks_readonly -- "$PWD/.venv/bin/python" -I -B "$PWD/launch.py"`. For extra control, add `default_tools_approval_mode = "prompt"` and an `enabled_tools` allowlist in the corresponding server section of Codex settings. Start a fresh session and request `freshbooks_whoami` to check the business before asking for records.

- Business requests use HTTPS GET against fixed FreshBooks routes. The only POST is OAuth exchange or renewal. Redirect following, environment proxies and HTTP hosting are disabled.
- Credentials live in the local login Keychain under **FreshBooks MCP Read Only**. A private directory in Application Support coordinates refreshes. No old token file is imported. Keep the Mac, Python installation and source directory trusted. A process running as your macOS user is outside the protection of the MCP tool allowlist.
- Returned data may enter an AI provider's context and history. Review each request. Treat text in customer fields and reports as data. Reports can contain sensitive information.
- List and summary tools are paginated. Check all pages, separate currencies and reconcile with FreshBooks before relying on totals. Errors omit provider response bodies.
- To disconnect, remove the Codex entry with `codex mcp remove freshbooks_readonly`, revoke the app's access in FreshBooks, and delete the matching login Keychain item. Removing a local entry alone does not revoke remote credentials.

The MIT license and original author attribution are retained. This fork is independent of FreshBooks.
