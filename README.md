# Input Rate for Decky

Change Steam Input’s polling rate from **Quick Access** on SteamOS. Choose 500, 1,000, 2,000, 4,000 or 8,000 Hz for all controllers using Steam Input.

**[Download the plugin ZIP](https://github.com/tomkimberlin/decky-input-rate/releases/latest/download/decky-input-rate.zip)** · [Releases and checksums](https://github.com/tomkimberlin/decky-input-rate/releases/latest)

<img src="https://raw.githubusercontent.com/tomkimberlin/decky-input-rate/main/assets/input-rate.png" width="348" alt="Input Rate in Decky with 8,000 Hz selected and a requested interval of 125 µs">

## Install

1. In Decky settings, enable developer mode and choose **Install Plugin from ZIP**.
2. Select `decky-input-rate.zip` without extracting it.
3. Open **Quick Access → Decky → Input Rate** and pick a rate. Choose **500 Hz** to restore the default.

**Saved** means Steam confirmed the requested interval. The plugin reapplies it when it loads. USB polling stays unchanged, and games may read input less often.

<details>
<summary>Already using the standalone startup helper?</summary>

Disable the [standalone helper](https://gist.github.com/tomkimberlin/f93f56ff83ce287506a16747bc65ec6d) before using the plugin.

```sh
systemctl --user disable --now steam-input-polling.service
```

</details>

<details>
<summary>Build from source</summary>

With Node 24, pnpm 11 and Python 3.9+ installed, run the following.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm test
pnpm build
pnpm run package
```

[Third-party components](THIRD_PARTY.md)

</details>
