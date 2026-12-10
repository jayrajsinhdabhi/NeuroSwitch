# Development Board Wiring - ADS1299EEGFE-PDK + ESP32-S3

Pin map for the attempted development-board bring-up using the **TI ADS1299EEGFE-PDK** front-end board (with MMB0 removed) wired directly to an **ESP32-S3-DevKitC-1 N8R8** over SPI (Mode 1, MSB first, `JP18 2-3` default).

> **Power note:** Remove the MMB0 motherboard first. Supply `5V` to `JP2 pin 2` and `3.3V` to `JP24 pin 2` with shared ground.

## System Wiring Diagram

```mermaid
flowchart LR
    subgraph Electrodes["Scalp Electrodes (3-Electrode Setup)"]
        E1["Forehead 1 (Active)"]
        E2["Forehead 2 (Bias / GND)"]
        E3["Ear (Reference)"]
    end

    subgraph ADS["TI ADS1299EEGFE-PDK (MMB0 Removed)"]
        J6["J6 pin 36 (CH1P, neg via SRB1)"]
        JP25_B["JP25 pin 2 (BIAS_ELEC)"]
        JP25_R["JP25 pin 6 (REF_ELEC, JP8 1-2)"]
        PWR["JP2.2 (5V) / JP24.2 (DVDD 3.3V) / J3.4 (GND)"]
        SPI_A["J3.11 DIN | J3.3 CLK | J3.13 DOUT"]
        CTRL_A["J3.7 CS | J3.15 DRDYB | J3.8 RESETB | J3.1 START"]
    end

    subgraph ESP["ESP32-S3-DevKitC-1 N8R8"]
        PWR_E["5V / 3V3 / GND"]
        SPI_E["GPIO11 MOSI | GPIO12 SCK | GPIO13 MISO"]
        CTRL_E["GPIO10 CS | GPIO9 DRDY | GPIO14 RST | GPIO18 START"]
        LED_E["GPIO4 Green LED (220Ω) | GPIO5 Red LED (220Ω)"]
    end

    E1 --> J6
    E2 --> JP25_B
    E3 --> JP25_R
    PWR_E <--> PWR
    SPI_A <--> SPI_E
    CTRL_A <--> CTRL_E
```

## Pin Map

### 1. Power & Ground
| ESP32-S3 | ADS1299EEGFE-PDK | Notes |
|---|---|---|
| `3V3` | `JP24 pin 2` | `DVDD 3.3V` |
| `5V` | `JP2 pin 2` | Analog supply |
| `GND` | `J3.4 GND` | Shared ground |

### 2. Electrodes (3 Total)
| Electrode | ADS1299EEGFE-PDK | Notes |
|---|---|---|
| Forehead 1 Red Dot (active) | `J6 pin 36 (CH1P)` | Negative via `SRB1` |
| Forehead 2 Red Dot (bias / driven GND) | `JP25 pin 2 (BIAS_ELEC)` | Common-mode 60 Hz rejection |
| Ear Red Dot (reference) | `JP25 pin 6 (REF_ELEC)` | `JP8` bridged `1-2` |

### 3. SPI Bus (`J3` → ESP32-S3)
| ADS1299EEGFE-PDK | ESP32-S3 | Signal |
|---|---|---|
| `J3.11 DIN` | `GPIO11` | `MOSI` |
| `J3.3 CLK` | `GPIO12` | `SCK` |
| `J3.13 DOUT` | `GPIO13` | `MISO` |

### 4. Control Pins (`J3` → ESP32-S3)
| ADS1299EEGFE-PDK | ESP32-S3 | Signal |
|---|---|---|
| `J3.7 CS` | `GPIO10` | Chip Select |
| `J3.15 DRDYB` | `GPIO9` | Data Ready |
| `J3.8 RESETB` | `GPIO14` | Reset |
| `J3.1 START` | `GPIO18` | Start Conversion |

### 5. Status LEDs
| ESP32-S3 | Circuit | Indicator |
|---|---|---|
| `GPIO4` | `220 Ω → Green LED → GND` | Relaxed / Alpha detected |
| `GPIO5` | `220 Ω → Red LED → GND` | Alert / Beta or low-alpha |
