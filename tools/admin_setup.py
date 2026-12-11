"""Turn on the portal's admin controls. Run it on the computer that runs the bot:

    python -m tools.admin_setup

0. If no viewer (read-only) login exists yet, asks for its password first.
1. Asks for an admin username and password (typing is hidden).
2. Creates an authenticator secret and shows it (and a QR code if the optional
   `qrcode` package is installed) to add to Google/Microsoft Authenticator.
3. Asks for the 6-digit code from the app, to prove it was added correctly.
4. Saves PORTAL_ADMIN_USER / PORTAL_ADMIN_PASSWORD / PORTAL_ADMIN_TOTP in .env.
Restart the portal afterwards.
"""
from __future__ import annotations

import getpass
import os
import sys

from bot import totp
from tools.telegram_setup import upsert_env

MIN_PASSWORD = 12


def read_env(path):
    out = {}
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.rstrip("\n").split("=", 1)
                out[k.strip()] = v
    return out


def main(env_path=".env"):
    env = read_env(env_path)
    viewer = env.get("PORTAL_USER") or "viewer"
    if not env.get("PORTAL_PASSWORD"):
        print(f"First, a password for the read-only login '{viewer}' (just looks, never changes).")
        vpw = getpass.getpass(f"Viewer password (at least 8 characters, hidden): ")
        if len(vpw) < 8:
            sys.exit("Too short. Use at least 8 characters.")
        upsert_env(env_path, {"PORTAL_USER": viewer, "PORTAL_PASSWORD": vpw})
        print("Viewer login saved.\n")
    user = input("Admin username [owner]: ").strip() or "owner"
    if user == viewer:
        sys.exit(f"Pick a different name from the viewer login ({viewer}).")
    pw = getpass.getpass(f"Admin password (at least {MIN_PASSWORD} characters, hidden): ")
    if len(pw) < MIN_PASSWORD:
        sys.exit("Too short. Use at least 12 characters.")
    if getpass.getpass("Type it again: ") != pw:
        sys.exit("The two passwords didn't match.")

    secret = totp.new_secret()
    uri = totp.provisioning_uri(secret, user)
    print("\nOpen your authenticator app -> Add account -> 'Enter a setup key':")
    print(f"  Account: Trading Bot ({user})")
    print(f"  Key:     {' '.join(secret[i:i + 4] for i in range(0, len(secret), 4))}")
    print("  Type:    Time based")
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(uri)
        print("\n...or scan this QR code:")
        qr.print_ascii(invert=True)
    except ImportError:
        pass

    for _ in range(3):
        code = input("\nEnter the 6-digit code the app now shows: ").strip()
        if totp.verify(secret, code) is not None:
            break
        print("That code didn't match. Check the key and try again.")
    else:
        sys.exit("Not saved. Run this again.")

    upsert_env(env_path, {"PORTAL_ADMIN_USER": user, "PORTAL_ADMIN_PASSWORD": pw,
                          "PORTAL_ADMIN_TOTP": secret})
    print(f"\nAdmin is set up and saved in {env_path}. Restart the portal, then sign in "
          f"as '{user}'. Keep the authenticator on your phone: without it admin "
          "actions are impossible (run this again to replace it).")


if __name__ == "__main__":
    main()
