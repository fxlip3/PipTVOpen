# Security

## Reporting a problem

Please do not open a public issue for a security problem. Use the repository's **Security** tab →
**Report a vulnerability** (GitHub's private reporting). Say what you found, how to reproduce it and what
version you used. You will get an answer there.

## What PipTV is designed to do (not a vulnerability)

- **The TV password.** PipTV makes a random password once and puts it inside the TV app it installs; every
  request of the app carries it (first in the address: `/k/<password>/...`). Without it only "is this a PipTV?"
  is answered. The home network is plain HTTP, so a device that can read the traffic of the network could
  still learn it: it keeps out other devices of the house, not someone who already controls the network.
  Turning PipTV off closes everything.
- **Only the home network.** The server answers private addresses only and refuses requests made through a
  name (anti DNS rebinding). Nothing is opened on the router and nothing goes to the internet, except the
  title names sent to TMDB when you choose to use it.
- **Changes need the window.** Changing the library, the settings or the TV is only possible from the PipTV
  window on the computer itself (a random secret per session).

## Supported versions

Only the latest version gets fixes.
