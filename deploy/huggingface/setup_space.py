"""One-time setup of the Hugging Face Space and the GitHub deploy settings.

Run it from the repo root:

    uv run --with huggingface_hub==2.7.0 python deploy/huggingface/setup_space.py

What it does:
1. Asks for a Hugging Face *write* token, the Neon connection string and the
   Upstash Redis URL. They are read with getpass, so they are not echoed or
   saved to disk, and this script never prints them.
2. Generates TOTP_ENCRYPTION_KEY and JWT_SECRET in memory.
3. Creates the public Docker Space (or reuses it) and stores 4 secrets and
   6 variables in its settings.
4. Sets the GitHub variable HF_SPACE and, with `gh`, the GitHub secret HF_TOKEN
   (you paste a fine-grained token scoped to this one Space).

Why two tokens: the write token can create Spaces in your whole account, so it
is used here once and then deleted. GitHub Actions gets a fine-grained token
that can only write to this Space, so a leaked CI token can't touch anything else.
"""

from __future__ import annotations

import argparse
import secrets
import shutil
import subprocess  # nosec B404 - only runs the GitHub CLI with fixed arguments
import sys
from getpass import getpass
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from huggingface_hub import HfApi
from huggingface_hub.errors import HfHubHTTPError

VARIABLES = {
    "APP_ENV": "production",
    # Hugging Face puts one proxy in front of the app; see app/security/client_ip.py.
    "TRUSTED_PROXY_HOPS": "1",
    # The Space page shows the app in an iframe, so Swagger may be framed by it.
    "DOCS_FRAME_ANCESTORS": "https://huggingface.co",
    "WEB_CONCURRENCY": "1",
    "DB_POOL_SIZE": "5",
    "DB_MAX_OVERFLOW": "5",
}


def ask_secret(prompt: str) -> str:
    value = getpass(f"{prompt} (hidden, paste then press Enter): ").strip()
    if not value:
        sys.exit("Nothing entered, stopping. Nothing was changed.")
    return value


def check_database_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"postgres", "postgresql"} or not parts.hostname:
        sys.exit("That doesn't look like a PostgreSQL connection string (postgresql://...).")
    # Neon's pooled endpoint uses PgBouncer in transaction mode, which breaks
    # the row locks a transfer holds for its whole transaction.
    if "-pooler" in parts.hostname:
        sys.exit("That is Neon's pooled string. In Neon's Connect dialog turn pooling off.")


def check_redis_url(url: str) -> None:
    if urlsplit(url).scheme != "rediss":
        sys.exit("Use the TLS URL from Upstash: it starts with rediss:// (two s).")


def yes(prompt: str) -> bool:
    return input(f"{prompt} [y/N] ").strip().lower() in {"y", "yes"}


def gh(*args: str) -> None:
    # Inherits the terminal, so `gh secret set` prompts the user directly.
    subprocess.run(["gh", *args], check=True)  # noqa: S603, S607 # nosec B603 B607


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", default="securewallet", help="Space name")
    args = parser.parse_args()

    if shutil.which("gh") is None:
        sys.exit("The GitHub CLI (gh) is needed: https://cli.github.com")

    print("1/4  Hugging Face: Settings > Access Tokens > Create new token > Write.")
    api = HfApi(token=ask_secret("Hugging Face write token"))
    try:
        username = api.whoami()["name"]
    except HfHubHTTPError:
        sys.exit("Hugging Face rejected that token. Nothing was changed.")
    repo_id = f"{username}/{args.name}"
    print(f"     Signed in as {username}. The Space will be {repo_id} (public).")

    print("2/4  Neon: Connect > pooling OFF > copy the connection string.")
    database_url = ask_secret("Neon connection string")
    check_database_url(database_url)
    print("     Upstash: your database > Connect > copy the rediss:// URL.")
    redis_url = ask_secret("Upstash Redis URL")
    check_redis_url(redis_url)

    exists = api.repo_exists(repo_id, repo_type="space")
    new_keys = True
    if exists:
        # New keys would log everyone out and make stored 2FA secrets unreadable.
        new_keys = yes(f"{repo_id} already exists. Replace its JWT and TOTP keys?")
    else:
        api.create_repo(repo_id, repo_type="space", space_sdk="docker", private=False)
        print(f"     Created https://huggingface.co/spaces/{repo_id}")

    print("3/4  Saving the Space's secrets and variables...")
    space_secrets = {"DATABASE_URL": database_url, "REDIS_URL": redis_url}
    if new_keys:
        space_secrets["TOTP_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
        space_secrets["JWT_SECRET"] = secrets.token_urlsafe(48)
    for key, value in space_secrets.items():
        api.add_space_secret(repo_id, key=key, value=value)
        print(f"     secret   {key}")
    for key, value in VARIABLES.items():
        api.add_space_variable(repo_id, key=key, value=value)
        print(f"     variable {key}={value}")

    print("4/4  GitHub settings for the deploy job...")
    gh("variable", "set", "HF_SPACE", "--body", f"spaces/{repo_id}")
    print("     variable HF_SPACE set.")
    print(
        "     Now make the deploy token: Hugging Face > Settings > Access Tokens >\n"
        "     Create new token > Fine-grained. Under 'Repositories permissions' pick\n"
        f"     {repo_id} and tick 'Write access to contents/settings'. Create it,\n"
        "     copy it, and paste it at gh's prompt below."
    )
    gh("secret", "set", "HF_TOKEN")

    print(
        "\nDone. You can now delete the write token from step 1 on Hugging Face.\n"
        "The next push to main (or re-running the last CI run) deploys the app to\n"
        f"https://{username.lower()}-{args.name}.hf.space"
    )


if __name__ == "__main__":
    main()
