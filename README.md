# Input Rate for Decky

Even with an **8,000 Hz controller**, Steam Input’s virtual gamepad defaulted to **500 Hz** on our SteamOS setup. That’s one update every 2 ms. A fast controller can report several stick positions in that time.

Input Rate puts Steam’s `controller_rate` console setting in **Quick Access**. Keep your Steam Input layouts and gyro bindings, choose **500, 1,000, 2,000, 4,000 or 8,000 Hz**, then see whether more stick changes get through.

**[Download the plugin ZIP](https://github.com/tomkimberlin/decky-input-rate/releases/latest/download/decky-input-rate.zip)** · [Releases and checksums](https://github.com/tomkimberlin/decky-input-rate/releases/latest)

<img src="docs/input-rate.png" width="348" alt="Input Rate in Quick Access with 8,000 Hz selected and the gamepad test available">

## Install

1. Enable developer mode in Decky settings. Choose **Install Plugin from ZIP** and select `decky-input-rate.zip` without extracting it.
2. Open **Quick Access → Decky → Input Rate** and choose a rate. After an update, reopen Input Rate from the plugin list.

**Saved** means Steam confirmed the interval and the plugin will reapply it on load. The setting applies to all Steam Input controllers. Choose **500 Hz** to restore the default.

## Test in a game

In a test with the same simulated 8,000 Hz controller, Steam’s virtual gamepad reported **500 stick changes** in its best second at 500 Hz and **7,603** at 8,000 Hz.

Use one controller with a Steam Input gamepad layout. In a safe spot, select **Test gamepad output**. Quick Access closes so the game receives input. Circle one stick continuously for three seconds.

The notification refreshes four times a second after the first full second of movement. Reopen the panel for the best one-second count. It stays available for five minutes.

Compare 500 Hz and 8,000 Hz with the same motion in the same game. Unchanged stick values, dead zones and slow motion can lower the count. Mouse bindings and native Steam Input actions can bypass the virtual gamepad.

The test reads stick updates only while running. It cannot measure USB polling, game engine reads or input latency. Physical mouse and keyboard polling stays unchanged.

<details>
<summary>Using the standalone startup helper?</summary>

Disable the [helper](https://gist.github.com/tomkimberlin/f93f56ff83ce287506a16747bc65ec6d) before using the plugin.

```sh
systemctl --user disable --now steam-input-polling.service
```

</details>

<details>
<summary>Build from source</summary>

Use Node 24, pnpm 11 and Python 3.9+ on Linux or macOS.

```sh
pnpm install --frozen-lockfile --ignore-scripts
pnpm run package
```

The package command runs tests, builds the UI and produces the installable ZIP.

</details>

[MIT license](LICENSE) · [Third-party notices](THIRD_PARTY.md)
