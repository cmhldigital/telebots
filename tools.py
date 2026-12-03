"""Utilities for the store setup and campaign reporting."""
import argparse
import csv
import re
from contextlib import closing
from pathlib import Path

import qrcode

from campaign import Register, Settings, read_branches
from card import render


def generate_qr(args):
    username = args.username.removeprefix("@")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,28}[Bb][Oo][Tt]", username):
        raise SystemExit("Enter the actual BotFather username, including the Bot ending.")
    branches = read_branches(args.branches)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    with (output / "branch-links.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("Branch code", "Branch name", "Telegram link", "QR image"))
        for branch, details in branches.items():
            url = f"https://t.me/{username}?start={branch}"
            filename = f"{branch}.png"
            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=24, border=4)
            qr.add_data(url)
            qr.make(fit=True)
            qr.make_image(fill_color="black", back_color="white").save(output / filename)
            writer.writerow((branch, details["name"], url, filename))
    print(f"Generated {len(branches)} branch QR codes in {output}.")


def export_report(args):
    settings = Settings.load()
    mode = "demo" if settings.demo else "live"
    if not settings.db.exists():
        raise SystemExit("Campaign database does not exist.")
    register = Register(settings.db)
    with closing(register.connect()) as db:
        wishes = db.execute("""
            SELECT id AS wish_id, branch, language, created_at AS created_utc,
                   redeemed_at AS redeemed_utc
            FROM wishes WHERE mode = ? ORDER BY created_at, id
        """, (mode,))
        with Path(args.output).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([column[0] for column in wishes.description])
            writer.writerows(wishes)
        entries = db.execute("""
            SELECT local_date, branch, starts FROM booth_starts
            WHERE mode = ? ORDER BY local_date, branch
        """, (mode,))
        starts_file = Path(args.output).with_name(Path(args.output).stem + "-starts.csv")
        with starts_file.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([column[0] for column in entries.description])
            writer.writerows(entries)
    print(f"Wrote Wish IDs to {args.output} and booth Start counts to {starts_file}.")


def samples(args):
    path = Path(args.output)
    path.mkdir(parents=True, exist_ok=True)
    examples = {
        "en": ("Lily", "This Christmas, I wish to bake cookies and share them with my family."),
        "my": ("မိုး", "ဒီခရစ္စမတ်မှာ မိသားစုနဲ့အတူ ကွတ်ကီးဖုတ်ပြီး ပျော်ပျော်ပါးပါး စားချင်ပါတယ်။"),
    }
    for language, (name, wish) in examples.items():
        data = render(name, wish, "CW-2026-0123ABCD", language, demo=True)
        (path / f"wish-card-{language}.png").write_bytes(data.getvalue())


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)
    qr = commands.add_parser("qr")
    qr.add_argument("username")
    qr.add_argument("--branches", default="branches.json")
    qr.add_argument("--output", default="qr")
    qr.set_defaults(run=generate_qr)
    report = commands.add_parser("report")
    report.add_argument("--output", default="wishes.csv")
    report.set_defaults(run=export_report)
    demo = commands.add_parser("samples")
    demo.add_argument("--output", default="samples")
    demo.set_defaults(run=samples)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
