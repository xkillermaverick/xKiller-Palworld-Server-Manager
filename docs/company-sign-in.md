# Signing in with the accounts of your company

The control panel can use the sign-in your company already has: Google Workspace, Microsoft Entra, Okta, Keycloak, Authentik and everything else with OpenID Connect. Passwords of the company never come near this app.

In the app: **Remote control**, **Your website**, **People**, **Company sign-in**.

## What to do

1. Press **Copy return address**. It looks like `https://panel.example.com/control/company/back`. Most companies only accept an address with a name and https.
2. Make a new app in the settings of your company, of the kind "web", and paste the return address there.
3. Copy the three things you get into this app: **Address**, **Client ID** and **Client secret**.
4. Press **Test**.

| Company | Address |
|---|---|
| Google | `https://accounts.google.com` |
| Microsoft Entra | `https://login.microsoftonline.com/` and your tenant's ID, then `/v2.0` |
| Okta | `https://` and your name there, then `.okta.com` |
| Keycloak | `https://` and your server, then `/realms/` and the name of the realm |

Microsoft's address for every tenant at once (`common`) does not work, because then nobody knows whose account it is.

## Who gets in

- Whoever has an account here connects it under their own name in the control panel. From then on one click is enough.
- **New people** gives somebody from the company an account with the role you choose. It is never the founder. Nobody new comes in as long as it says **No access**.
- With **Email addresses ending in**, only these new people get one. Google needs this, because everybody can have an account there.
- An account with the same name is never taken over. Its owner connects the two.
- When you suspend somebody here, the company cannot let them in again.
- Whoever leaves the company cannot sign in any more, but stays signed in until the time under **Signing in** is over. Remove the account here to end it at once.

When the site needs two-step sign-in, the company's sign-in counts for it. The password alone does not.
