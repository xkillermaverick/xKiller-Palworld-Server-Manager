# Nexus Mods

What the app does with [Nexus Mods](https://www.nexusmods.com/palworld), what it is allowed to do, and the mail that has to be sent before people can sign in there from inside the app.

## How it works today

1. The app searches Nexus Mods with the open part of its interface. That needs no account and no key.
2. "Get it on the website" opens the page of the file in your browser. You sign in there and download, as you always do.
3. The app watches your downloads folder for that one file. When it is complete, the app asks Nexus Mods by its fingerprint which mod and version it is, has it looked at by the virus scanner if that is on, and puts it in the right folder. The download itself stays where it is.
4. Once a day it asks for newer versions of what is installed, in one question for all of them.

Mods marked as adult content are left out.

## The rules

[Their rules for apps](https://help.nexusmods.com/article/114-api-acceptable-use-policy) say, in short: a key of your own is for testing and personal use only, an app for everybody has to be registered, no mass collecting, no passing on of files, no going around the limits for free accounts, and no keys kept on somebody else's server. The app keeps to them: each question comes from something you did or from the daily look, it says its name and version every time, and files only ever come from Nexus Mods to the person who asked.

## What registration would add

- Signing in with the browser, without copying a key.
- Premium accounts download with one click inside the app.
- Free accounts press "Mod Manager Download" on the page of a mod, and the link opens the app.

These are not built yet, because they cannot be tried without the name that Nexus Mods gives a registered app.

## The mail

Nexus Mods asks for a name, a short description, a logo and a build to test. Send this from the address of your Nexus Mods account to support@nexusmods.com, and add the logo as a file. They may say no: they ask for open source, and our license keeps businesses out, so the mail says it openly.

> Subject: Registering an app: xKiller Palworld Server Manager
>
> Hello,
>
> I would like to register my app, so that people can sign in with their Nexus Mods account.
>
> Name: xKiller Palworld Server Manager
>
> What it is: a free desktop app for Windows, Linux and Mac that installs and looks after a Palworld dedicated server. It has a page where server owners find mods, see which ones work on a server and what they need, and it puts a downloaded mod in the right folder. It can also take a mod out again and go back to the version from before.
>
> What it uses today: searching with the open v2 interface, always with the headers Application-Name and Application-Version. Downloads happen on your website in the person's own browser. The app only recognizes the finished file by its MD5 and installs it.
>
> What I ask for: a name for the single sign-on, and permission to handle nxm:// links for Palworld. Each person's key would stay in the password store of their own computer. It would never be sent to me or to any server of mine. Free accounts would go through "Mod Manager Download" on your website, as your rules ask. Adult content is left out, nothing is collected in bulk, and no files are passed on.
>
> The code is public: https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager
> It is under the PolyForm Noncommercial license. Everybody may read, change and share it for free, but a business may not use it without asking. I know that this is not open source in the strict sense, so please tell me if it is a problem.
>
> A build to test: https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/releases/latest
>
> Thank you,
> xKillerMaverick
