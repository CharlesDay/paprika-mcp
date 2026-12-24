"""Run interactively in your own terminal. Passwords are never saved."""
import getpass
import subprocess
import sys

from paprika import Paprika, PaprikaError, save_token


def dialog(prompt: str, hidden: bool = False) -> str:
    script = ('text returned of (display dialog "' + prompt + '" '
              'with title "Paprika Cloud Sync" default answer "" '
              + ('with hidden answer ' if hidden else '')
              + 'buttons {"Cancel", "Sign in"} default button "Sign in")')
    result = subprocess.run(["/usr/bin/osascript", "-e", script],
                            capture_output=True, text=True)
    if result.returncode:
        raise PaprikaError("Sign-in cancelled or the local dialog could not open.")
    return result.stdout.removesuffix("\n")


def main():
    api = Paprika()
    try:
        if "--check" in sys.argv:
            api.get("status")
            print("Paprika connection verified (read-only).")
            return
        if "--dialog" in sys.argv:
            email = dialog("Paprika Cloud Sync email:").strip()
            password = dialog("Paprika password (used only to sign in; not saved):", hidden=True)
        else:
            if not sys.stdin.isatty():
                raise PaprikaError("Run login.py in an interactive terminal; do not send passwords through chat.")
            email = input("Paprika Cloud Sync email: ").strip()
            password = getpass.getpass("Paprika password (hidden): ")
        token = api.login(email, password)
        del password
        api.token = token
        api.get("status")
        save_token(token)
        print("Connected. Token saved privately in .local/token.json; password was not saved.")
    except (PaprikaError, EOFError, KeyboardInterrupt) as error:
        print(str(error) or "Sign-in cancelled.", file=sys.stderr)
        sys.exit(1)
    finally:
        api.close()


if __name__ == "__main__":
    main()
