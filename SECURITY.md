# Security Policy

## Supported versions

Only the [latest release](https://github.com/Nothyper33/Project-Storm-Shield/releases/latest) receives security fixes. Please update before reporting a problem.

## Reporting a vulnerability

**Please do not open a public issue for a security problem.**

Report it privately: open the repository’s **Security** tab and choose **Report a vulnerability**.

Please include:

- the app version, and whether you ran the `.exe` or the source
- your Windows version
- what happens, and how to reproduce it
- what someone could do with it

**Never include your Discord webhook URL**, your `config.json`, or screenshots showing personal information. Check logs and error messages for the webhook URL before sharing them.

This is a fan project maintained in spare time. I aim to reply within 7 days, and will tell you whether I can reproduce the problem and what happens next. Please give me a reasonable chance to release a fix before you publish details. I’m happy to credit you if you like. There is no paid bug bounty.

## What is in scope

- Leaking the webhook URL or other settings
- Screenshots or clips being captured, saved or posted when they should not be
- Problems in the updater or in downloading files that could let someone run or replace code
- Vulnerable dependencies that affect this app

Problems in Fortnite, Discord, GitHub or Tesseract themselves should be reported to their owners.

## How the app handles your data

- It reads your screen. It does not log in to Epic or read or change the game.
- It posts text, screenshots and clips to the Discord webhook you set. **Anything visible on screen may be included.**
- It contacts GitHub to download a missing Tesseract language file, and the updater contacts GitHub to get new releases.
- Your webhook URL is stored **unencrypted** in `config.json` next to the app. Do not share or commit that file.

## Staying safe

- Download only from this repository.
- If your webhook URL leaks, delete the webhook in Discord and create a new one.
