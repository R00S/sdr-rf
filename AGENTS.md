# Agent Handover Document

> **FIRST: read the branch timeline file before doing anything.**
> Every branch has one at `docs/<branch-name>-<A.B.C.x>.md`
> (e.g. `docs/main-1.0.0.x.md`).
> Find it: `BRANCH=$(git branch --show-current | sed 's|.*/||'); VERSION=$(jq -r '.version' custom_components/sdr_rf/manifest.json | cut -d. -f1-3); echo "docs/${BRANCH}-${VERSION}.x.md"`

This document gives AI agents and new contributors the context to work on this
repository without rediscovering it: what it is, how it is wired, what has
already been decided and why, and which rules must not be broken.

## Repository Overview

**SDR RF** makes an RTL-SDR dongle a **receiver** in Home Assistant's
`radio_frequency` building block (Home Assistant 2026.5+).

The building block is a split: one integration owns the 433 MHz hardware, and
device integrations send and receive through it. Transmitters are common;
receivers are rare - ESPHome and Broadlink provide some, and nothing provides
an SDR. This integration closes that gap by demodulating OOK itself and
publishing measured pulse timings.
