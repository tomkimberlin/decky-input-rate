# Input Rate for Decky

Steam Input defaults to 500 Hz, or one poll every 2 ms. Setting your controller to 8,000 Hz doesn’t change Steam’s polling rate.

I built Input Rate so I could change Steam’s polling rate from Quick Access and keep my custom layouts and gyro controls. The built-in test shows how many stick updates get through to Steam’s virtual gamepad.

[Download the plugin ZIP](https://github.com/tomkimberlin/decky-input-rate/releases/latest/download/decky-input-rate.zip) · [Releases and checksums](https://github.com/tomkimberlin/decky-input-rate/releases/latest)

<img src="docs/input-rate.png" width="348" alt="Input Rate in Quick Access with 8,000 Hz selected and the gamepad test available">

## Install

1. Enable developer mode in Decky settings. Choose Install Plugin from ZIP and select `decky-input-rate.zip` without extracting it.
2. Open Quick Access → Decky → Input Rate. Choose 500, 1,000, 2,000, 4,000 or 8,000 Hz. After an update, reopen Input Rate from the plugin list.

“Saved” means Steam confirmed the setting. Input Rate reapplies it to all Steam Input controllers on load. Choose 500 Hz to restore the default.

## Test in a game

Use one controller with a Steam Input gamepad layout. Find a safe spot in the game, then select Test gamepad output. Quick Access closes and the game receives input again. Circle either stick for three seconds.

After a second of movement, the live counter refreshes every quarter second. Reopen Input Rate to see how many changes Steam’s virtual gamepad reported in the busiest second. The result stays available for five minutes.

Try the same motion at two rates in the same game. With a simulated 8,000 Hz controller, I measured 500 stick changes in the busiest second at Steam’s default rate and 7,603 at 8,000 Hz.

Slow movements, dead zones and repeated stick positions can lower the count. Mouse bindings and native Steam Input actions can bypass the virtual gamepad.

The test only reads stick changes while it runs. It doesn’t measure USB polling, input latency or how often the game reads input. Input Rate leaves mouse and keyboard polling unchanged.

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
